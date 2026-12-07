"""翻译调度：批量请求 + 编号解析 + 缺行补译 + 缓存 + 术语保护"""
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from .cache import TranslationCache
from .glossary import Glossary

# 逐行匹配「序号. 译文」，用 match() 逐行解析（模型可能把 ⟪NL⟫ 输出成真实换行）
NUM_LINE = re.compile(r"^\s*(\d{1,4})\s*[\.、,．)\]】>]\s*(.*)$")
NL_TOKEN = "⟪NL⟫"
# Minecraft 颜色/格式码（§a §l …），模型经常会把它吃掉或半翻译，必须先占位保护
FMT_CODE = re.compile(r"§[0-9a-fk-orx]")
# printf / 花括号格式符：%s、%1$s、%d、%%、{0}、{name}
FMT_SPEC = re.compile(r"%%|%(?:\d+\$)?[-+ 0#]*\d*(?:\.\d+)?[sdifuxXeEgG]|\{[\w.]+\}")
CJK = re.compile(r"[\u4e00-\u9fff]")

MC_CONTEXT = "你是 Minecraft 模组本地化译者，熟悉游戏里的物品、方块、生物、附魔与提示文本。"


def parse_numbered(resp: str, n: int) -> dict:
    """把「1. 译文」形式的回复解析成 {序号: 译文}。
    没有序号的行并入上一条（多行条目的换行被模型展开时不会丢内容）。"""
    got: dict[int, list[str]] = {}
    cur = None
    for raw in resp.splitlines():
        m = NUM_LINE.match(raw)
        if m:
            idx = int(m.group(1))
            if 1 <= idx <= n:
                cur = idx
                got.setdefault(idx, []).append(m.group(2).strip())
            else:
                cur = None
            continue
        s = raw.strip()
        if s and cur is not None:
            got[cur].append(s)
    return {i: "\n".join(got[i]).strip() for i in got if got[i]}


class TranslateWorker:
    """可在 QThread 中运行的纯逻辑翻译器"""

    def __init__(self, engine: "Engine", config: dict,
                 cache: TranslationCache, glossary: Glossary):
        self.engine = engine
        self.config = config
        self.cache = cache
        self.glossary = glossary
        self._cancel = threading.Event()
        # 运行统计（用于日志与排查：批量请求 / 缺行补译 / 可疑重译）
        self.stats = {"batch": 0, "single": 0, "miss": 0, "suspicious": 0,
                      "cache": 0, "skip": 0}

    def cancel(self):
        self._cancel.set()

    # ---------- 对外主入口 ----------
    def translate(self, texts: list[str], progress_cb=None) -> dict:
        """返回 {原文: 译文}。跳过空文本与已是中文的文本（译文置空字符串表示无需翻译）。"""
        target = self.config.get("target_lang", "简体中文")
        result: dict[str, str] = {}
        todo: list[str] = []
        self.stats = {"batch": 0, "single": 0, "miss": 0, "suspicious": 0,
                      "cache": 0, "skip": 0}

        seen: set[str] = set()
        for t in texts:
            t = t.strip()
            if t in seen:          # 同一原文只处理一次（结果按原文为键，天然可去重）
                continue
            seen.add(t)
            if not t or _mostly_chinese(t) or not _has_translatable(t):
                result[t] = t if t else ""
                self.stats["skip"] += 1
                continue
            cached = self.cache.get(t, target)
            if cached is not None:
                result[t] = cached
                self.stats["cache"] += 1
            else:
                todo.append(t)

        total = len(todo)
        done = 0
        lock = threading.Lock()

        def finish_one(src: str, dst: str):
            nonlocal done
            with lock:
                result[src] = _strip_artifacts(dst)
                self.cache.put(src, target, result[src])
                done += 1
                if progress_cb:
                    progress_cb(done, total)

        # 分批：同时受「条数」和「字符预算」限制，避免长条目把槽位上下文撑爆导致截断
        batch_size = max(1, self.config.get("batch_size", 24))
        char_budget = max(200, int(self.config.get("batch_chars", 1200)))
        batches: list[list[str]] = []
        cur: list[str] = []
        size = 0
        for t in todo:
            if cur and (len(cur) >= batch_size or size + len(t) > char_budget):
                batches.append(cur)
                cur, size = [], 0
            cur.append(t)
            size += len(t) + 6
        if cur:
            batches.append(cur)
        workers = max(1, min(self.config.get("workers", 8), len(batches) or 1))

        def run_batch(batch):
            if self._cancel.is_set():
                return
            got = self._translate_batch(batch, target)
            if got is not None and len(got) == len(batch):
                for src, dst in zip(batch, got):
                    finish_one(src, dst)
            else:
                # 请求失败 / 完全无法解析，逐条重试
                for src in batch:
                    if self._cancel.is_set():
                        return
                    finish_one(src, self._translate_single(src, target))

        with ThreadPoolExecutor(max_workers=workers) as pool:
            list(pool.map(run_batch, batches))
        return result

    # ---------- 请求实现 ----------
    def _batch_prompt(self, target: str, numbered: str) -> list:
        return [{"role": "user", "content": (
            f"{MC_CONTEXT}把下面编号的英文逐条翻译成{target}。\n"
            "要求：保持编号与顺序；完整保留 %s、%1$s、§a 等格式符；"
            "物品/方块名简短；动词按游戏语境翻译；"
            "只输出「序号. 译文」，不要解释，不要保留英文原文。\n" + numbered)}]

    def _single_prompt(self, target: str, text: str) -> list:
        return [{"role": "user", "content": (
            f"{MC_CONTEXT}把下面的英文完整翻译成{target}，用于游戏界面。"
            f"保留 %s 等格式符和原文的换行，只输出译文，不要解释，不要保留英文原文。\n{text}")}]

    def _protect(self, text: str) -> tuple[str, list]:
        """换行 + 术语 + §颜色码占位。printf/花括号格式符保持原样：
        实测裸 %s 的保留率比 token 化更高（5/5 vs 4/5），交给 _accept 做数量校验。"""
        out, pairs = self.glossary.protect(text.replace("\n", NL_TOKEN))
        codes = []

        def code_repl(m):
            tok = f"⟦F{len(codes) + 1}⟧"
            codes.append((tok, m.group(0)))
            return tok

        if "§" in out:
            out = FMT_CODE.sub(code_repl, out)
        return out, pairs + codes

    @staticmethod
    def _specs(text: str) -> list:
        return sorted(FMT_SPEC.findall(text or ""))

    @staticmethod
    def _repair_codes(src: str, dst: str) -> str:
        """模型常把 §a 之类颜色码吃掉：按源文本位置补回去（行首 / 换行后）。"""
        if "§" in dst:
            return dst
        m = re.match(r"^((?:§[0-9a-fk-orx])+)", src)
        if m:
            return m.group(1) + dst
        m = re.search(r"\n((?:§[0-9a-fk-orx])+)", src)
        if m and "\n" in dst:
            return dst.replace("\n", "\n" + m.group(1), 1)
        return dst

    @staticmethod
    def _accept(src: str, dst: str, raw: str, pairs: list) -> bool:
        """译文质检：空译文 / 无中文 / 格式符数量不符 / 英文残片 / 模型自造占位符 / 啰嗦。"""
        if not dst or not CJK.search(dst):
            return False
        if "⟦" in dst or "⟧" in dst:
            return False                      # 模型自己生成了括号占位符，说明没译完
        if src.count("\n") > dst.count("\n"):
            return False                      # 多行条目被合并，游戏内排版会乱
        if TranslateWorker._specs(src) != TranslateWorker._specs(dst):
            return False
        if len(dst) > max(60, len(src) * 3.2):
            return False
        return not _suspicious(src, dst)

    def _sampling(self, max_tokens: int) -> dict:
        s = dict(self.config)
        s["max_tokens"] = max_tokens
        return s

    def _translate_batch(self, texts: list[str], target: str) -> list[str] | None:
        self.stats["batch"] += 1
        terms = self.glossary.all_terms()      # 每批取一次（Glossary 内部已缓存）
        protected = []
        pairs_list = []
        for t in texts:
            p, pairs = self._protect(t)
            protected.append(p)
            pairs_list.append(pairs)
        numbered = "\n".join(f"{i + 1}. {p}" for i, p in enumerate(protected))
        try:
            resp = self.engine.chat(
                self._batch_prompt(target, numbered),
                self._sampling(len(numbered) // 2 + 512))
        except Exception:
            return None

        parsed = parse_numbered(resp, len(texts))
        if not parsed:
            self.stats["miss"] += len(texts)
            return None

        out = []
        for i, src in enumerate(texts):
            raw = parsed.get(i + 1)
            if raw is None:
                # 只补译缺失的那几条，不再整批重来
                self.stats["miss"] += 1
                out.append(self._translate_single(src, target, retry=1))
                continue
            txt = _clean_translation(raw)
            txt = txt.replace(NL_TOKEN, "\n")
            txt = self.glossary.restore(txt, pairs_list[i], terms)
            txt = self._repair_codes(src, txt)
            if not self._accept(src, txt, raw, pairs_list[i]):
                # 质检不过（格式符数量不符/英文残片/空译/啰嗦）→ 只重译这一条
                self.stats["suspicious"] += 1
                if TranslateWorker._specs(src) != TranslateWorker._specs(txt):
                    hint = "\n（必须完整保留 %s、%1$s、{0} 等格式符，数量与原文一致，不要遗漏）"
                elif src.count("\n") > txt.count("\n"):
                    hint = "\n（请保留原文的换行，分行输出，不要合并成一行）"
                else:
                    hint = "\n（请把英文完整翻译成简洁的中文，不要保留英文原文，也不要加括号标记）"
                txt = self._translate_single(src, target, retry=1, extra_hint=hint)
            out.append(txt)
        return out

    def _translate_single(self, text: str, target: str, retry: int = 2,
                          extra_hint: str = "") -> str:
        self.stats["single"] += 1
        protected, pairs = self._protect(text)
        terms = self.glossary.all_terms()
        last = text
        for _ in range(retry + 1):
            if self._cancel.is_set():
                return text
            try:
                resp = self.engine.chat(
                    self._single_prompt(target, protected + extra_hint),
                    self._sampling(max(160, len(text) * 4)))
                raw = resp.strip()
                txt = _clean_translation(raw)
                txt = txt.replace(NL_TOKEN, "\n")
                txt = self.glossary.restore(txt, pairs, terms)
                txt = self._repair_codes(text, txt)
                if self._accept(text, txt, raw, pairs):
                    return txt
                last = txt or text
            except Exception:
                time.sleep(0.6)
                last = text
        return last


def _clean_translation(s: str) -> str:
    s = s.strip()
    if len(s) >= 2 and s[0] in "\"'“”‘’「『" and s[-1] in "\"'“”‘’」』":
        s = s[1:-1].strip()
    return s


def _strip_artifacts(s: str) -> str:
    """兜底：去掉模型自造的 ⟦…⟧ 括号标记（保留里面的内容），避免游戏里显示乱码。"""
    if "⟦" not in s and "⟧" not in s:
        return s
    return s.replace("⟦", "").replace("⟧", "").strip()


def _has_translatable(s: str) -> bool:
    return any((c.isascii() and c.isalpha()) or "\u4e00" <= c <= "\u9fff" for c in s)


_FMT_RE = re.compile(r"%[\w$%]|%\d+\$s|\$\$?|\u00a7.")


def _suspicious(src: str, dst: str) -> bool:
    """译文里出现源文本没有的英文单词残片（如 Bath 被拆成 蝙蝠+h）则视为可疑"""
    dst2 = _FMT_RE.sub("", dst)
    src_tokens = {t.lower() for t in re.findall(r"[A-Za-z]+", src)}
    for tok in re.findall(r"[A-Za-z]+", dst2):
        if tok.lower() not in src_tokens and tok.lower() not in {"of", "the"}:
            return True
    return False


def _mostly_chinese(s: str) -> bool:
    han = sum(1 for c in s if "\u4e00" <= c <= "\u9fff")
    alpha = sum(1 for c in s if c.isascii() and c.isalpha())
    return han > 0 and han >= alpha
