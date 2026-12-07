"""术语表：内置 MC 术语 + 用户自定义词条，占位符保护与强制回填"""
import json
import os
import re

HAN_GAP = re.compile(r"(?<=[\u4e00-\u9fff\u3001\u3002\uff0c\uff01\uff1f\uff1a\uff1b\uff08\uff09]) +(?=[\u4e00-\u9fff\u3001\u3002\uff0c\uff01\uff1f\uff1a\uff1b\uff08\uff09])")
ASCII_LETTER = re.compile(r"[A-Za-z]")

APP_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BUILTIN_FILE = os.path.join(APP_ROOT, "app", "assets", "glossary_mc.json")
USER_FILE = os.path.join(APP_ROOT, "data", "user_glossary.json")


def _letters(i: int) -> str:
    """0->AA, 25->ZZ, 26->AAA ...（纯字母，避免被模型误读为数字）"""
    s = ""
    i += 1
    while i > 0:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return "Q" + s


class Glossary:
    def __init__(self):
        self.builtin = {}
        self.user = {}
        if os.path.exists(BUILTIN_FILE):
            try:
                with open(BUILTIN_FILE, encoding="utf-8") as f:
                    self.builtin = json.load(f)
            except Exception:
                self.builtin = {}
        if os.path.exists(USER_FILE):
            try:
                with open(USER_FILE, encoding="utf-8") as f:
                    self.user = json.load(f)
            except Exception:
                self.user = {}
        self._merged = None
        self._pattern = None
        self._canon = {}
        self.enabled = True     # 设置页可关闭「使用术语表」

    def all_terms(self) -> dict:
        """合并术语表（带缓存，术语改动时失效）"""
        if self._merged is None:
            merged = dict(self.builtin)
            merged.update(self.user)
            self._merged = merged
        return self._merged

    def _invalidate(self):
        self._merged = None
        self._pattern = None
        self._canon = {}

    def set_user(self, term: str, translated: str):
        if term in self.builtin and self.builtin[term] == translated:
            self.user.pop(term, None)
        elif translated:
            self.user[term] = translated
        else:
            self.user.pop(term, None)
        self._invalidate()
        self.save_user()

    def set_user_many(self, items: dict) -> int:
        """批量写入自定义词条（只落盘一次，导入几百条时不会反复写文件）"""
        n = 0
        for term, translated in items.items():
            if not isinstance(term, str) or not isinstance(translated, str):
                continue
            term, translated = term.strip(), translated.strip()
            if not term or not translated:
                continue
            if term in self.builtin and self.builtin[term] == translated:
                self.user.pop(term, None)
            else:
                self.user[term] = translated
            n += 1
        if n:
            self._invalidate()
            self.save_user()
        return n

    def save_user(self):
        os.makedirs(os.path.dirname(USER_FILE), exist_ok=True)
        with open(USER_FILE, "w", encoding="utf-8") as f:
            json.dump(self.user, f, ensure_ascii=False, indent=2)

    # ---------- 翻译保护 ----------
    def _compile(self):
        """把全部术语编译成「一个」正则（最长优先 + 单词边界），只做一次。
        旧实现是 491 条术语 × 每条一个正则 × 每条文本，纯 CPU 就要 1.5ms/条。"""
        if self._pattern is not None:
            return self._pattern
        parts = []
        canon = {}
        for term in sorted(self.all_terms(), key=len, reverse=True):
            if not term or not term.strip():
                continue
            esc = re.escape(term)
            if re.fullmatch(r"[A-Za-z0-9 _&\-]+", term):
                parts.append(r"(?<![A-Za-z0-9])(?i:" + esc + r")(?![A-Za-z0-9])")
                canon[term.lower()] = term
            else:
                parts.append(r"(?<![A-Za-z0-9])" + esc + r"(?![A-Za-z0-9])")
                canon[term] = term
        self._canon = canon
        self._pattern = re.compile("|".join(parts)) if parts else None
        return self._pattern

    def _canonical(self, raw: str) -> str:
        return self._canon.get(raw.lower()) or self._canon.get(raw) or raw

    def protect(self, text: str) -> tuple[str, list]:
        """把命中的术语替换成纯字母占位符，返回 (文本, [(占位符, 术语)])。"""
        if not self.enabled:
            return text, []
        pat = self._compile()
        if pat is None or not text:
            return text, []
        tokens: dict[str, str] = {}
        pairs: list = []

        def repl(m):
            term = self._canonical(m.group(0))
            tok = tokens.get(term)
            if tok is None:
                tok = f"⟦Q{_letters(len(tokens))}⟧"
                tokens[term] = tok
                pairs.append((tok, term))
            return tok

        return pat.sub(repl, text), pairs

    def restore(self, text: str, pairs: list, term_map: dict) -> str:
        """还原占位符为译文术语，并兜底替换残留原文术语；压缩中文间多余空格"""
        if not text:
            return text
        if not self.enabled:
            return HAN_GAP.sub("", text)
        for token, term in pairs:
            if token in text:
                text = text.replace(token, term_map.get(term) or term)
        pat = self._compile()
        if pat is not None and ASCII_LETTER.search(text):
            def repl(m):
                raw = m.group(0)
                term = self._canonical(raw)
                return term_map.get(term) or raw
            text = pat.sub(repl, text)
        return HAN_GAP.sub("", text)
