"""模组 jar 语言文件提取与汉化资源包生成
支持新版 en_us.json (1.13+) 与旧版 en_us.lang (≤1.12.2)，产物格式自动匹配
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


def extract_mod_langs(jar_path: str) -> dict:
    """返回 {namespace: {"json": {k: v} | None, "lang": {k: v} | None}}"""
    result = {}
    with zipfile.ZipFile(jar_path) as zf:
        for name in zf.namelist():
            m = EN_JSON.match(name)
            if m:
                data = read_json_from_zip(zf, name)
                if isinstance(data, dict):
                    bucket = result.setdefault(m.group(1), {"json": {}, "lang": None})
                    for k, v in data.items():
                        if isinstance(v, str) and v.strip():
                            bucket["json"][k] = v
                continue
            m = EN_LANG.match(name)
            if m:
                try:
                    text = zf.read(name).decode("utf-8-sig", errors="replace")
                except Exception:
                    continue
                entries, _ = parse_lang(text)
                bucket = result.setdefault(m.group(1), {"json": None, "lang": {}})
                for k, v, _c in entries:
                    if k and v and v.strip():
                        bucket["lang"][k] = v
    return result


def extract_existing_zh(jar_path: str) -> dict:
    """返回 {namespace: {"json": {...}, "lang": {...}}} 已有中文"""
    result = {}
    with zipfile.ZipFile(jar_path) as zf:
        for name in zf.namelist():
            m = ZH_JSON.match(name)
            if m:
                data = read_json_from_zip(zf, name)
                if isinstance(data, dict):
                    result.setdefault(m.group(1), {"json": {}, "lang": {}})["json"].update(
                        {k: v for k, v in data.items() if isinstance(v, str) and v.strip()})
                continue
            m = ZH_LANG.match(name)
            if m:
                try:
                    text = zf.read(name).decode("utf-8-sig", errors="replace")
                except Exception:
                    continue
                entries, _ = parse_lang(text)
                bucket = result.setdefault(m.group(1), {"json": {}, "lang": {}})
                for k, v, _c in entries:
                    if k and v:
                        bucket["lang"][k] = v
    return result


def build_translated_jar(src_jar: str, ns_pairs: dict, out_path: str,
                         lang_format: str = "auto") -> str:
    """输出汉化后的模组 jar：保留原 jar 全部内容，写入/替换 zh_cn 语言文件
    ns_pairs: {namespace: {"json": {...}, "lang": {...}}}"""
    out_path = unique_path(out_path)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with zipfile.ZipFile(src_jar) as zin, \
            zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED,
                            compresslevel=1) as zout:
        for info in zin.infolist():
            name = info.filename
            m = ZH_JSON.match(name) or ZH_LANG.match(name)
            if m and m.group(1) in ns_pairs:
                continue  # 跳过旧中文文件，稍后统一写入
            if name.endswith("/"):
                zout.writestr(info.filename, b"")
            else:
                write_zip_entry(zout, info, zin.read(name))
        for ns, pair in ns_pairs.items():
            data = pair.get("json") or {}
            lang = pair.get("lang") or {}
            if lang_format == "json":
                if data or lang:
                    zout.writestr(f"assets/{ns}/lang/zh_cn.json",
                                  json.dumps(data or lang, ensure_ascii=False,
                                             indent=2, sort_keys=True))
            elif lang_format == "lang":
                if lang or data:
                    zout.writestr(f"assets/{ns}/lang/zh_cn.lang",
                                  serialize_lang(sorted(lang or data.items())))
            else:  # auto/mixed
                if data:
                    zout.writestr(f"assets/{ns}/lang/zh_cn.json",
                                  json.dumps(data, ensure_ascii=False,
                                             indent=2, sort_keys=True))
                if lang:
                    # 同时写小写与大写文件名（旧式模组如 cocricot 用 en_US.lang 命名）
                    zout.writestr(f"assets/{ns}/lang/zh_cn.lang",
                                  serialize_lang(sorted(lang.items())))
                    zout.writestr(f"assets/{ns}/lang/zh_CN.lang",
                                  serialize_lang(sorted(lang.items())))
    return out_path


def build_resource_pack(ns_translations: dict, out_path: str,
                        description: str = "MCTL 汉化资源包",
                        lang_format: str = "auto") -> str:
    """ns_translations: {namespace: {"json": {...}, "lang": {...}}}
    lang_format: auto（按各命名空间源格式，混合时双写）/ json / lang"""
    out_path = unique_path(out_path)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as zf:
        has_legacy = any(v.get("lang") for v in ns_translations.values())
        has_modern = any(v.get("json") for v in ns_translations.values())
        if lang_format == "json":
            fmt = "json"
        elif lang_format == "lang":
            fmt = "lang"
        else:
            fmt = "mixed" if (has_legacy and has_modern) else ("lang" if has_legacy else "json")

        if fmt in ("lang",):
            zf.writestr("pack.mcmeta", make_pack_mcmeta(description, pack_format=3))
        elif fmt == "mixed":
            zf.writestr("pack.mcmeta", make_pack_mcmeta(description, pack_format=3,
                                                        max_format=999))
        else:
            zf.writestr("pack.mcmeta", make_pack_mcmeta(description))

        for ns, pairs in ns_translations.items():
            data = pairs.get("json") or {}
            lang = pairs.get("lang") or {}
            if fmt == "json":
                out = data or lang  # 强制 json：旧版数据同键名迁移
                if out:
                    zf.writestr(f"assets/{ns}/lang/zh_cn.json",
                                json.dumps(out, ensure_ascii=False, indent=2, sort_keys=True))
            elif fmt == "lang":
                out = lang or data  # 强制 lang：新版数据同键名迁移
                if out:
                    zf.writestr(f"assets/{ns}/lang/zh_cn.lang",
                                serialize_lang(sorted(out.items())))
            else:  # mixed 双写
                if data:
                    zf.writestr(f"assets/{ns}/lang/zh_cn.json",
                                json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True))
                if lang:
                    zf.writestr(f"assets/{ns}/lang/zh_cn.lang",
                                serialize_lang(sorted(lang.items())))
    return out_path
