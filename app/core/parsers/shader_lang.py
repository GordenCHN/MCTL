"""光影包 .lang 解析与汉化输出（兼容 Iris 与 OptiFine）"""
import os
import re
import zipfile

from .formats import parse_lang, serialize_lang, unique_path, write_zip_entry

SHADER_EN = re.compile(r"^(?:.*[\\/])?shaders[\\/]lang[\\/](en_us|en_US)\.lang$", re.IGNORECASE)


def extract_shader_entries(zip_path: str) -> list:
    """返回所有 en_us/en_US.lang 合并后的条目 [(key, value)]（首个文件的顺序优先）"""
    seen = {}
    order = []
    with zipfile.ZipFile(zip_path) as zf:
        names = sorted(n for n in zf.namelist()
                       if re.match(r"^.*[\\/]lang[\\/]en[_]us\.lang$", n, re.IGNORECASE))
        for name in names:
            try:
                text = zf.read(name).decode("utf-8-sig", errors="replace")
            except Exception:
                continue
            entries, _ = parse_lang(text)
            for key, value, comment in entries:
                if key is None:
                    continue
                if key not in seen:
                    seen[key] = value
                    order.append(key)
    return [(k, seen[k]) for k in order]


def build_translated_shader(src_zip: str, translations: dict, out_path: str) -> str:
    """复制原 zip 结构，新增 zh_CN.lang / zh_cn.lang（保留未翻译英文值）"""
    out_path = unique_path(out_path)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with zipfile.ZipFile(src_zip) as zin, \
            zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED,
                            compresslevel=1) as zout:
        for info in zin.infolist():
            data = zin.read(info.filename)
            m = SHADER_EN.match(info.filename)
            if m:
                try:
                    text = data.decode("utf-8-sig", errors="replace")
                except Exception:
                    text = None
                if text is not None:
                    entries, _ = parse_lang(text)
                    for i, (key, value, comment) in enumerate(entries):
                        if key is None:
                            continue
                        zh = translations.get(value, "")
                        # 已译则用译文；纯中文/未命中保持原值
                        entries[i] = (key, zh or value, comment)
                    zh_text = serialize_lang(entries)
                    base = os.path.dirname(info.filename)
                    zout.writestr(f"{base}/zh_CN.lang", zh_text)
                    zout.writestr(f"{base}/zh_cn.lang", zh_text)
                    continue
            write_zip_entry(zout, info, data)
    return out_path
