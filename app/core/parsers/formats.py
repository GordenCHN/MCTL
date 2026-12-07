"""通用格式辅助：.lang 解析、JSON 读写、分类识别"""
import json
import os
import re
import zipfile

# 这些扩展名本身已是压缩格式，再 deflate 一遍几乎不省空间，却要花掉大量 CPU
PRECOMPRESSED_EXT = {
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ogg", ".oga", ".mp3", ".wav",
    ".zip", ".jar", ".nbt", ".mca", ".mp4", ".ttf", ".otf", ".woff", ".woff2",
}


def is_precompressed(name: str) -> bool:
    return os.path.splitext(name)[1].lower() in PRECOMPRESSED_EXT


def write_zip_entry(zout: zipfile.ZipFile, info: zipfile.ZipInfo, data: bytes):
    """原样搬运 zip 条目：已压缩的资源直接 STORED，其余用最快的 deflate 级别。"""
    if is_precompressed(info.filename):
        zout.writestr(info, data, compress_type=zipfile.ZIP_STORED)
    else:
        zout.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED,
                      compresslevel=1)


def read_json_from_zip(zf: zipfile.ZipFile, name: str) -> dict | None:
    try:
        raw = zf.read(name).decode("utf-8-sig", errors="replace")
        # 容忍 JSON 尾逗号等轻微问题
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            fixed = re.sub(r",\s*([}\]])", r"\1", raw)
            return json.loads(fixed)
    except Exception:
        return None


def parse_lang(text: str) -> tuple[list, str]:
    """解析 .lang 为 [(key, value, comment_or_None)]，保持顺序。
    返回 (条目, 文件头注释块)"""
    entries = []
    header = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            entries.append((None, None, line))
            continue
        if stripped.startswith("#"):
            if all(e[0] is None for e in entries):
                header.append(line)
            entries.append((None, None, line))
            continue
        m = re.match(r"^([^=:]+)[=:](.*)$", line)
        if m:
            entries.append((m.group(1).strip(), m.group(2).strip(), None))
        else:
            entries.append((None, None, line))
    return entries, "\n".join(header)


def serialize_lang(entries: list) -> str:
    lines = []
    for item in entries:
        if len(item) == 3:
            key, value, comment = item
        else:
            key, value = item
            comment = None
        if key is None:
            lines.append(comment if comment is not None else "")
        else:
            lines.append(f"{key}={value}")
    return "\n".join(lines) + "\n"


def make_pack_mcmeta(description: str = "MCTL 汉化资源包",
                     pack_format: int = 34, max_format: int = 999) -> str:
    return json.dumps({
        "pack": {
            "pack_format": pack_format,
            "supported_formats": {"min_inclusive": pack_format, "max_inclusive": max_format},
            "description": description,
        }
    }, ensure_ascii=False, indent=2)


def classify_zip(path: str) -> str:
    """识别 zip 类型: shader / resourcepack / modpack_cf / modpack_mr / unknown"""
    try:
        with zipfile.ZipFile(path) as zf:
            names = zf.namelist()
    except Exception:
        return "unknown"
    low = [n.lower() for n in names]
    if any("modrinth.index.json" == n.lstrip("./") for n in low) or any(
            n == "modrinth.index.json" for n in low):
        return "modpack_mr"
    if any(n.endswith("manifest.json") and n.count("/") <= 1 for n in low) and any(
            n.startswith("overrides") for n in low):
        return "modpack_cf"
    if any(re.match(r"^(shaders|.*[\\/]shaders)[\\/]lang[\\/](en_us|en_US)\.lang$", n)
           for n in names):
        return "shader"
    if any(re.match(r"^assets/[^/]+/lang/en_us\.json$", n) for n in low):
        return "resourcepack"
    if any(re.match(r"^assets/[^/]+/lang/en[_]us\.lang$", n) for n in low):
        return "resourcepack"
    if any("shaders" in n.lower() and n.endswith(".lang") for n in low):
        return "shader"
    if any("pack.mcmeta" == n.lstrip("./").lower() for n in low):
        return "resourcepack"
    return "unknown"


def unique_path(path: str) -> str:
    base, ext = os.path.splitext(path)
    i = 1
    while os.path.exists(path):
        path = f"{base}_{i}{ext}"
        i += 1
    return path
