"""任务管线：解析 -> 去重翻译 -> 分发 -> 产物输出
语言文件支持双格式：新版 en_us.json (1.13+) 与旧版 en_us.lang (≤1.12.2)
"""
import collections
import os
import time
import threading

from .translator import TranslateWorker
from .parsers import mod_lang, resourcepack, shader_lang


class Task:
    def __init__(self, path: str, kind: str):
        self.path = path
        self.kind = kind          # mod / shader / resourcepack / instance / modpack_cf / modpack_mr
        self.status = "待翻译"     # 待翻译 / 解析中 / 翻译中 / 完成 / 失败 / 跳过 / 已展开
        self.progress = 0.0
        self.message = ""
        self.eta = ""               # 预计剩余时间（翻译中实时更新）
        self.output = ""
        self.entries = 0
        self.payload_scan = None
        self.from_pack = None       # 来源整合包任务（展开的子任务）
        self.langs = None           # mod: {ns: {"json","lang"}}
        self.zh = None              # mod: 已有中文
        self.rp_en = None           # resourcepack
        self.rp_zh = None

    @property
    def name(self) -> str:
        return os.path.basename(self.path.rstrip("\\/"))


def _pair() -> dict:
    return {"json": {}, "lang": {}}


def _pair_count(pair: dict) -> int:
    return len(pair.get("json") or {}) + len(pair.get("lang") or {})


def _fmt_eta(sec: float) -> str:
    sec = max(0, int(sec))
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h}小时{m:02d}分"
    if m:
        return f"{m}分{s:02d}秒"
    return f"{s}秒"


class Pipeline:
    def __init__(self, engine, config, cache, glossary):
        self.engine = engine
        self.config = config
        self.cache = cache
        self.glossary = glossary
        self.worker = TranslateWorker(engine, config, cache, glossary)
        self._cancel = threading.Event()
        self._translations: dict[str, str] = {}
        self.elapsed = 0.0          # 上次运行总用时（秒）

    def cancel(self):
        self._cancel.set()
        self.worker.cancel()

    # ---------- 合并单个命名空间的译文 ----------
    def _merge_ns(self, src: dict, exist: dict) -> dict:
        """src: {k: 原文}；exist: {k: 已有中文}。返回 {k: 译文或回退值}"""
        force = self.config.get("force_retranslate", False)
        zh = {}
        for k, v in src.items():
            # 译者按 strip 后的文本缓存（lang 文件里常有多余空格），这里两种键都查一次
            tr = self._translations.get(v)
            if tr is None:
                tr = self._translations.get(v.strip())
            ex = exist.get(k, "") or ""
            if tr:
                zh[k] = tr
            elif ex.strip() and not force:
                zh[k] = ex
            else:
                zh[k] = v  # 翻译失败回退英文，避免缺失键
        return zh

    # ---------- 主流程 ----------
    def run(self, tasks: list[Task], log, task_cb) -> list[str]:
        """log(str) 输出日志；task_cb(task) 任务状态刷新。返回输出文件列表。"""
        self._cancel.clear()
        t_run = time.perf_counter()
        outputs = []
        force = self.config.get("force_retranslate", False)

        def elapsed() -> float:
            return time.perf_counter() - t_run

        # 展开整合包/实例扫描结果
        expanded: list[Task] = []
        for t in tasks:
            if t.kind in ("instance", "modpack_cf", "modpack_mr"):
                scan = t.payload_scan
                for j in scan.mod_jars:
                    sub = Task(j, "mod")
                    sub.from_pack = t
                    expanded.append(sub)
                for z in scan.resourcepacks:
                    sub = Task(z, "resourcepack")
                    sub.from_pack = t
                    expanded.append(sub)
                for z in scan.shaderpacks:
                    sub = Task(z, "shader")
                    sub.from_pack = t
                    expanded.append(sub)
                for n in scan.notes:
                    log(f"[整合包] {n}")
                t.status = "已展开"
                t.message = "；".join(scan.notes) or "无捆绑文件"
                task_cb(t)
                scan.cleanup()
            else:
                expanded.append(t)

        mod_tasks = [t for t in expanded if t.kind == "mod"]
        rp_tasks = [t for t in expanded if t.kind == "resourcepack"]
        sh_tasks = [t for t in expanded if t.kind == "shader"]

        # ---------- 解析 ----------
        log("[解析] 开始读取语言文件...")
        mod_data: dict[str, dict] = {}      # ns -> {"json": {...}, "lang": {...}}
        mod_existing: dict[str, dict] = {}  # ns -> {"json": {...}, "lang": {...}}
        for t in mod_tasks:
            t.status = "解析中"
            task_cb(t)
            try:
                langs = mod_lang.extract_mod_langs(t.path)
                zh = mod_lang.extract_existing_zh(t.path)
                t.langs = langs
                t.zh = zh
                for ns, pair in langs.items():
                    bucket = mod_data.setdefault(ns, _pair())
                    for fmtk in ("json", "lang"):
                        bucket[fmtk].update(pair.get(fmtk) or {})
                for ns, pair in zh.items():
                    bucket = mod_existing.setdefault(ns, _pair())
                    for fmtk in ("json", "lang"):
                        bucket[fmtk].update(pair.get(fmtk) or {})
                n = sum(_pair_count(p) for p in langs.values())
                t.entries = n
                t.message = f"{len(langs)} 个命名空间 / {n} 条"
                if not langs:
                    t.status = "跳过"
                    t.message = "未找到语言文件"
                    task_cb(t)
                    log(f"[解析] {t.name}: 未找到语言文件")
                else:
                    fmts = "旧版 .lang" if all(not p.get("json") for p in langs.values()) else \
                           ("新版 .json" if all(not p.get("lang") for p in langs.values())
                            else "混合格式")
                    log(f"[解析] {t.name}: {len(langs)} 个命名空间 / {n} 条（{fmts}）")
            except Exception as e:
                t.status = "失败"
                t.message = str(e)
                task_cb(t)
                log(f"[解析] {t.name} 失败: {e}")

        rp_data: dict[str, dict] = {}
        rp_existing: dict[str, dict] = {}
        for t in rp_tasks:
            t.status = "解析中"
            task_cb(t)
            try:
                en, zh = resourcepack.extract_resourcepack(t.path)
                t.rp_en = en
                t.rp_zh = zh
                for ns, pair in en.items():
                    bucket = rp_data.setdefault(ns, _pair())
                    for fmtk in ("json", "lang"):
                        bucket[fmtk].update(pair.get(fmtk) or {})
                for ns, pair in zh.items():
                    bucket = rp_existing.setdefault(ns, _pair())
                    for fmtk in ("json", "lang"):
                        bucket[fmtk].update(pair.get(fmtk) or {})
                n = sum(_pair_count(p) for p in en.values())
                t.entries = n
                t.message = f"{n} 条"
                log(f"[解析] {t.name}: {n} 条")
            except Exception as e:
                t.status = "失败"
                t.message = str(e)
                task_cb(t)
                log(f"[解析] {t.name} 失败: {e}")

        sh_entries: dict[str, list] = {}   # task.path -> [(key, value)]
        for t in sh_tasks:
            t.status = "解析中"
            task_cb(t)
            try:
                entries = shader_lang.extract_shader_entries(t.path)
                sh_entries[t.path] = entries
                t.entries = len(entries)
                t.message = f"{len(entries)} 条"
                log(f"[解析] {t.name}: {len(entries)} 条")
            except Exception as e:
                t.status = "失败"
                t.message = str(e)
                task_cb(t)
                log(f"[解析] {t.name} 失败: {e}")

        # ---------- 汇总待翻译（去重） ----------
        pending: dict[str, list[str]] = {}  # 唯一原文 -> 位置键列表

        def add(key: str, value: str, has_zh: bool):
            if not value or not value.strip():
                return
            if has_zh and not force:
                return
            pending.setdefault(value, []).append(key)

        for store, existing_store, tag in ((mod_data, mod_existing, "mod"),
                                           (rp_data, rp_existing, "rp")):
            for ns, pair in store.items():
                exist_pair = existing_store.get(ns, _pair())
                for fmtk in ("json", "lang"):
                    entries = pair.get(fmtk) or {}
                    exist = exist_pair.get(fmtk) or {}
                    for k, v in entries.items():
                        # 任一格式已有中文即视为已有（输出时会继承）
                        exist_any = (exist.get(k)
                                     or (exist_pair.get("json") or {}).get(k)
                                     or (exist_pair.get("lang") or {}).get(k))
                        add(f"{tag}:{fmtk}:{ns}:{k}", v, bool((exist_any or "").strip()))

        # 光影值（含字面 \n 的整句原文）
        sh_src_map: dict[str, None] = {}
        for t in sh_tasks:
            for key, value in sh_entries.get(t.path, []):
                if not value or not value.strip():
                    continue
                if value not in sh_src_map:
                    sh_src_map[value] = None
                pending.setdefault(value, []).append(f"sh:{t.path}:{key}")

        all_texts = list(pending.keys())
        total = len(all_texts)
        log(f"[翻译] 待翻译唯一条目 {total} 条")

        if total and not self._cancel.is_set():
            for t in expanded:
                if t.status in ("待翻译", "解析中"):
                    t.status = "翻译中"
                    t.eta = ""
                    task_cb(t)
            # 整合包父任务本身不翻译，但界面只显示父任务，进度要跟着子任务走
            pack_parents = [t for t in tasks if t.status == "已展开"]

            start_t = time.time()
            last_logged = [0]
            last_ui = [0.0]
            # 用最近若干次进度采样估算速度：一开始的启动/预热开销不会把 ETA 拉得很大
            samples = collections.deque(maxlen=8)

            def on_progress(done, tot):
                now = time.time()
                samples.append((now, done))
                # UI 刷新限流：每条都发信号会让界面线程忙不过来（几万条时尤其明显）
                if done != tot and now - last_ui[0] < 0.12:
                    return
                last_ui[0] = now
                frac = done / max(tot, 1)

                eta = ""
                if done >= 2:
                    t0, d0 = samples[0]
                    dd = done - d0
                    if dd > 0 and now > t0:
                        remain = (now - t0) / dd * (tot - done)
                        eta = _fmt_eta(max(0.0, remain))

                msg = f"{done}/{tot}"
                for t in expanded:
                    if t.status == "翻译中":
                        t.progress = frac
                        t.eta = eta
                        t.message = msg
                        task_cb(t)
                for t in pack_parents:
                    t.progress = frac
                    t.eta = eta
                    t.message = msg
                    task_cb(t)
                # 里程碑日志：每 5% 或最后一条
                step = max(1, tot // 20)
                if done - last_logged[0] >= step or done == tot:
                    last_logged[0] = done
                    tail = f" · 剩余约 {eta}" if eta else ""
                    log(f"[进度] 已汉化 {done}/{tot} 条{tail}")

            result = self.worker.translate(all_texts, on_progress)
            for src, dst in result.items():
                self._translations[src] = dst
            for t in pack_parents:      # 子任务已全部翻完，父任务进度到 100%
                t.progress = 1.0
                t.eta = ""
                task_cb(t)
            st = self.worker.stats
            log(f"[统计] 翻译耗时 {time.time() - start_t:.1f} s · 缓存命中 {st['cache']} 条 · "
                f"批量请求 {st['batch']} 次 · 缺行补译 {st['miss']} 条 · "
                f"质检重译 {st['suspicious']} 条 · 单条请求 {st['single']} 次")
        else:
            for t in expanded:
                if t.status in ("待翻译", "解析中"):
                    t.status = "跳过"
                    task_cb(t)

        if self._cancel.is_set():
            for t in expanded:
                if t.status == "翻译中":
                    t.status = "失败"
                    t.message = "已取消"
                    t.eta = ""
                    task_cb(t)
            for t in tasks:
                if t.status == "已展开":
                    t.eta = ""
                    task_cb(t)
            self.cache.save()
            log(f"[取消] 已停止 · 总用时 {elapsed():.1f} s")
            return outputs

        # ---------- 生成产物 ----------
        out_dir = self.config.get("output_dir") or os.path.join(
            os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
            "output")
        os.makedirs(out_dir, exist_ok=True)
        ts = time.strftime("%Y%m%d_%H%M%S")
        lang_format = self.config.get("lang_format", "auto")

        def ns_out_pair(src_pair: dict, exist_pair: dict) -> dict:
            """按格式合并出输出槽位（继承已有中文，翻译失败的回退英文）"""
            out_pair = {"json": {}, "lang": {}}
            for fmtk in ("json", "lang"):
                src = src_pair.get(fmtk) or {}
                if not src:
                    continue
                exist = dict(exist_pair.get("json") or {})
                exist.update(exist_pair.get("lang") or {})
                out_pair[fmtk] = self._merge_ns(src, exist)
            return out_pair

        # 分组：整合包来源 -> 总资源包；独立模组 -> 汉化 jar；独立资源包 -> 同格式补全
        pack_groups: dict[Task, dict] = {}

        for t in mod_tasks:
            if t.status == "失败" or not t.langs:
                continue
            if t.from_pack is not None:
                pack_groups.setdefault(t.from_pack, {"mods": [], "rps": []})["mods"].append(t)
                continue
            # 独立模组 -> 汉化 jar（同格式）
            ns_pairs = {}
            for ns, pair in t.langs.items():
                exist_pair = (t.zh or {}).get(ns) or _pair()
                ns_pairs[ns] = ns_out_pair(pair, exist_pair)
            replace = self.config.get("replace_in_place", True)
            in_mods_dir = os.path.basename(os.path.dirname(t.path)).lower() == "mods"
            if replace and in_mods_dir:
                # 就地替换：原文件改名 .disabled，汉化 jar 使用原文件名
                disabled = t.path + ".disabled"
                n = 1
                while os.path.exists(disabled):
                    disabled = f"{t.path}.disabled{n}"
                    n += 1
                try:
                    os.rename(t.path, disabled)
                except OSError as e:
                    log(f"[替换] 原文件改名失败（游戏可能正在运行）: {e}")
                    replace = False
                if replace:
                    path = mod_lang.build_translated_jar(disabled, ns_pairs, t.path,
                                                         lang_format=lang_format)
                    outputs.append(path)
                    t.status = "完成"
                    t.output = path
                    t.message = "已替换原模组（原文件为 .disabled，可随时还原）"
                    task_cb(t)
                    log(f"[输出] 汉化模组 {t.name}: {path}")
                    log(f"[替换] 原模组已改名: {os.path.basename(disabled)}")
                    continue
            path = mod_lang.build_translated_jar(
                t.path, ns_pairs,
                os.path.join(out_dir, os.path.splitext(t.name)[0] + "_汉化.jar"),
                lang_format=lang_format)
            outputs.append(path)
            t.status = "完成"
            t.output = path
            task_cb(t)
            log(f"[输出] 汉化模组 {t.name}: {path}")

        for t in rp_tasks:
            if t.status == "失败" or not t.rp_en:
                continue
            if t.from_pack is not None:
                pack_groups.setdefault(t.from_pack, {"mods": [], "rps": []})["rps"].append(t)
                continue
            # 独立资源包 -> 同格式补全 zh_cn
            zh_all = {}
            for ns, pair in t.rp_en.items():
                exist_pair = (t.rp_zh or {}).get(ns) or _pair()
                zh_all[ns] = ns_out_pair(pair, exist_pair)
            out = os.path.join(out_dir, os.path.splitext(t.name)[0] + "_汉化.zip")
            path = resourcepack.build_merged_resourcepack(t.path, zh_all, out,
                                                          lang_format=lang_format)
            outputs.append(path)
            t.status = "完成"
            t.output = path
            task_cb(t)
            log(f"[输出] {t.name}: {path}")

        # 整合包 -> 每个整合包一个总资源包（模组+资源包+剧情文本一并覆盖）
        for parent, group in pack_groups.items():
            total: dict[str, dict] = {}
            base = os.path.splitext(parent.name)[0]
            for kind in ("mods", "rps"):
                for t in group[kind]:
                    src_store = t.langs if kind == "mods" else (t.rp_en or {})
                    zh_store = t.zh if kind == "mods" else (t.rp_zh or {})
                    for ns, pair in (src_store or {}).items():
                        exist_pair = (zh_store or {}).get(ns) or _pair()
                        slot = total.setdefault(ns, {"json": {}, "lang": {}})
                        out_pair = ns_out_pair(pair, exist_pair)
                        for fmtk in ("json", "lang"):
                            slot[fmtk].update(out_pair[fmtk])
            if not total:
                parent.status = "完成"
                parent.message = parent.message or "无可汉化内容"
                task_cb(parent)
                continue
            out = os.path.join(out_dir, f"{base}_汉化资源包_{ts}.zip")
            path = mod_lang.build_resource_pack(total, out,
                                                description=f"{base} 汉化资源包",
                                                lang_format=lang_format)
            outputs.append(path)
            parent.status = "完成"
            parent.output = path
            task_cb(parent)
            log(f"[输出] 整合包总资源包（{len(total)} 个命名空间）: {path}")
            for kind in ("mods", "rps"):
                for t in group[kind]:
                    t.status = "已并入"
                    t.message = "已并入整合包总资源包"
                    t.output = path
                    task_cb(t)

        # 光影 -> 同格式翻译包（光影必须独立于资源包加载）
        for t in sh_tasks:
            if t.status == "失败":
                continue
            trans = {}
            for value in sh_src_map:
                tr = self._translations.get(value)
                if tr:
                    trans[value] = tr
            prefix = f"{os.path.splitext(t.from_pack.name)[0]}_" if t.from_pack else ""
            out = os.path.join(out_dir, prefix + os.path.splitext(t.name)[0] + "_汉化.zip")
            path = shader_lang.build_translated_shader(t.path, trans, out)
            outputs.append(path)
            t.status = "完成"
            t.output = path
            task_cb(t)
            log(f"[输出] {t.name}: {path}")

        # 收尾：所有已完成任务进度归一到 100%，清掉残留的预计时间
        for t in list(tasks) + list(expanded):
            if t.status in ("完成", "已并入", "跳过"):
                t.progress = 1.0
            t.eta = ""
        for t in list(tasks) + list(expanded):
            task_cb(t)

        self.cache.save()
        self.elapsed = elapsed()
        log(f"[完成] 共输出 {len(outputs)} 个文件 · 总用时 {self.elapsed:.1f} s")
        return outputs
