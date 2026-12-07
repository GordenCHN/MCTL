"""资源包解析与汉化输出：补全 zh_cn 语言文件，不覆盖已有条目
支持新版 json (1.13+) 与旧版 .lang (≤1.12.2)
"""
import json
import os
import re
import zipfile

from .formats import (read_json_from_zip, parse_lang, serialize_lang,
                      make_pack_mcmeta, unique_path, write_zip_entry)

EN_JSON = re.compile(r"^assets/([^/]+)/lang/en_us\.json$", re.IGNORECASE)
ZH_JSON = re.compile(r"^assets/([^/]+)/lang/zh_cn\.json$", re.IGNORECASE)
EN_LANG = re.compile(r"^assets/([^/]+)/lang/en[_]us\.lang$", re.IGNORECASE)
ZH_LANG = re.compile(r"^assets/([^/]+)/lang/zh[_]cn\.lang$", re.IGNORECASE)


def extract_resourcepack(zip_path: str) -> tuple[dict, dict]:
    """返回 ({ns: {"json": {...}, "lang": {...}}}, {ns: {"json": 已有中文, "lang": 已有中文}})"""
    en = {}
    zh = {}

    def bucket(store, ns):
        return store.setdefault(ns, {"json": {}, "lang": {}})

    with zipfile.ZipFile(zip_path) as zf:
        for name in zf.namelist():
            m = EN_JSON.match(name)
            if m:
                data = read_json_from_zip(zf, name)
                if isinstance(data, dict):
                    b = bucket(en, m.group(1))
                    for k, v in data.items():
                        if isinstance(v, str) and v.strip():
                            b["json"][k] = v
                continue
            m = EN_LANG.match(name)
            if m:
                try:
                    text = zf.read(name).decode("utf-8-sig", errors="replace")
                except Exception:
                    continue
                entries, _ = parse_lang(text)
                b = bucket(en, m.group(1))
                for k, v, _c in entries:
                    if k and v and v.strip():
                        b["lang"][k] = v
                continue
            m = ZH_JSON.match(name)
            if m:
                data = read_json_from_zip(zf, name)
                if isinstance(data, dict):
                    bucket(zh, m.group(1))["json"].update(
                        {k: v for k, v in data.items() if isinstance(v, str)})
                continue
            m = ZH_LANG.match(name)
            if m:
                try:
                    text = zf.read(name).decode("utf-8-sig", errors="replace")
                except Exception:
                    continue
                entries, _ = parse_lang(text)
                b = bucket(zh, m.group(1))
                for k, v, _c in entries:
                    if k and v:
                        b["lang"][k] = v
    return en, zh


def _write_ns(zf: zipfile.ZipFile, ns: str, pair: dict, fmt: str):
    data = pair.get("json") or {}
    lang = pair.get("lang") or {}
    if fmt == "json":
        out = data or lang
        if out:
            zf.writestr(f"assets/{ns}/lang/zh_cn.json",
                        json.dumps(out, ensure_ascii=False, indent=2, sort_keys=True))
    elif fmt == "lang":
        out = lang or data
        if out:
            zf.writestr(f"assets/{ns}/lang/zh_cn.lang",
                        serialize_lang(sorted(out.items())))
    else:  # mixed
        if data:
            zf.writestr(f"assets/{ns}/lang/zh_cn.json",
                        json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True))
        if lang:
            zf.writestr(f"assets/{ns}/lang/zh_cn.lang",
                        serialize_lang(sorted(lang.items())))


def build_merged_resourcepack(src_zip: str, zh_merged: dict, out_path: str,
                              lang_format: str = "auto") -> str:
    """保留原包所有文件，更新其中的 zh_cn 语言文件；无 pack.mcmeta 则补一个"""
    out_path = unique_path(out_path)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    has_legacy = any(v.get("lang") for v in zh_merged.values())
    has_modern = any(v.get("json") for v in zh_merged.values())
    if lang_format == "json":
        fmt, pf = "json", 34
    elif lang_format == "lang":
        fmt, pf = "lang", 3
    else:
        fmt = "mixed" if (has_legacy and has_modern) else ("lang" if has_legacy else "json")
        pf = 3 if fmt in ("lang", "mixed") else 34

    with zipfile.ZipFile(src_zip) as zin, \
            zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED,
                            compresslevel=1) as zout:
        has_meta = False
        written_ns = set()
        for info in zin.infolist():
            name = info.filename
            m_json = ZH_JSON.match(name)
            m_lang = ZH_LANG.match(name)
            if m_json or m_lang:
                ns = (m_json or m_lang).group(1)
                if ns in zh_merged and ns not in written_ns:
                    _write_ns(zout, ns, zh_merged[ns], fmt)
                    written_ns.add(ns)
                    continue
            if name.lower() == "pack.mcmeta":
                has_meta = True
            write_zip_entry(zout, info, zin.read(info.filename))
        # 源包中没有对应语言条目文件但本次有新命名空间（如旧包只有 json、我们补 lang）
        for ns in zh_merged:
            if ns not in written_ns:
                _write_ns(zout, ns, zh_merged[ns], fmt)
        if not has_meta:
            zout.writestr("pack.mcmeta", make_pack_mcmeta(pack_format=pf))
    return out_path
