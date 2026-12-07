"""生成“开源源码包”：只打包会进 Git 仓库的文件（遵守 .gitignore 的规则）。

用法：python tools/make_source_zip.py
输出：dist/MCTL-1.0.0-source.zip
"""
import os
import sys
import time
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

IGNORE_DIRS = {"models", "runtime", "dist", "data", "output", ".build", ".git",
               "__pycache__", ".screenshots", ".venv", "venv", "logs"}
IGNORE_FILES = {"config.json"}
IGNORE_EXT = {".gguf", ".pfx", ".cer", ".pvk", ".p12", ".zip", ".msix", ".log"}
IGNORE_PATHS = {"build/out"}


def collect():
    files = []
    for base, dirs, names in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in IGNORE_DIRS]
        for n in names:
            p = os.path.join(base, n)
            rel = os.path.relpath(p, ROOT).replace("\\", "/")
            if n in IGNORE_FILES or os.path.splitext(n)[1].lower() in IGNORE_EXT:
                continue
            if any(rel == x or rel.startswith(x + "/") for x in IGNORE_PATHS):
                continue
            files.append((rel, p))
    return sorted(files)


def main():
    files = collect()
    total = sum(os.path.getsize(p) for _, p in files)
    out = os.path.join(ROOT, "dist", "MCTL-1.0.0-source.zip")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    t0 = time.time()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for rel, p in files:
            z.write(p, "MCTL/" + rel)
    size = os.path.getsize(out)
    print("文件数: %d, 原始 %.2f MB" % (len(files), total / 1048576))
    print("输出: %s (%.2f MB, %.1fs)" % (out, size / 1048576, time.time() - t0))
    print("\n包含:")
    for rel, _ in files:
        print("  " + rel)


if __name__ == "__main__":
    main()
