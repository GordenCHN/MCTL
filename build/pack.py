"""打包 MCTL 安装包：把内置 Python 运行时 + 应用 + 模型 + 推理引擎
按「逐文件 gzip / 原样存储」写入 installer.exe 尾部，生成单文件安装程序。

用法：python build/pack.py [--out dist/MCTL-Setup-1.0.0.exe]
"""
import argparse
import gzip
import hashlib
import json
import os
import shutil
import struct
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY_DIR = os.path.dirname(os.path.abspath(sys.executable))  # ...\Python312
BIN = os.path.join(ROOT, "build", "out")
STORE_EXT = {".gguf", ".png", ".jpg", ".jpeg", ".zip", ".jar", ".7z", ".gz", ".ico"}

# 运行时裁剪：这些是 WebEngine（未使用）与构建期文件，不进安装包
PYSIDE_SKIP_PARTS = (
    "/resources/", "/translations/", "/qml/", "/plugins/webview/",
    "/include/", "/typesystems/", "/glue/", "/scripts/", "/doc/",
)


def want_pyside(rel: str) -> bool:
    if rel.endswith(".pyi"):
        return False
    name = os.path.basename(rel)
    if name.startswith("Qt6WebEngine") or name.startswith("QtWebEngine"):
        return False
    low = "/" + rel.replace("\\", "/")
    if any(p in low for p in PYSIDE_SKIP_PARTS):
        return False
    return True


def walk(dest_prefix: str, src_dir: str, *, skip_pycache=False, pyside=False):
    out = []
    for base, dirs, files in os.walk(src_dir):
        dirs[:] = [d for d in dirs if d != "__pycache__" or not skip_pycache]
        for fn in files:
            p = os.path.join(base, fn)
            rel = os.path.relpath(p, src_dir).replace("\\", "/")
            if skip_pycache and "__pycache__" in rel:
                continue
            if pyside and not want_pyside(rel):
                continue
            out.append((dest_prefix + "/" + rel, p))
    return out


def build_items(portable: bool = False, with_model: bool = True):
    items = []   # (dest, abs_src)

    # 1) Python 运行时
    for fn in ("python.exe", "pythonw.exe", "python3.dll", "python312.dll",
               "vcruntime140.dll", "vcruntime140_1.dll", "LICENSE.txt"):
        src = os.path.join(PY_DIR, fn)
        if os.path.exists(src):
            items.append(("python/" + fn, src))
    items += walk("python/DLLs", os.path.join(PY_DIR, "DLLs"))

    lib = os.path.join(PY_DIR, "Lib")
    skip_lib = {"site-packages", "test", "idlelib", "tkinter", "turtledemo",
                "lib2to3", "ensurepip", "distutils", "pydoc_data"}
    for name in sorted(os.listdir(lib)):
        p = os.path.join(lib, name)
        if name in skip_lib:
            continue
        if os.path.isdir(p):
            items += walk("python/Lib/" + name, p, skip_pycache=True)
        elif name.endswith((".py", ".pyd", ".dll")):
            items.append(("python/Lib/" + name, p))

    # 2) 站点包（只带运行需要的）
    sp = os.path.join(lib, "site-packages")
    for name in ("PySide6", "shiboken6", "requests", "urllib3", "certifi",
                 "idna", "charset_normalizer", "PIL", "Pillow.libs"):
        p = os.path.join(sp, name)
        if not os.path.isdir(p):
            continue
        items += walk("python/Lib/site-packages/" + name, p,
                      skip_pycache=False, pyside=(name == "PySide6"))

    # 3) 应用与资源
    items += walk("app", os.path.join(ROOT, "app"), skip_pycache=True)
    for fn in ("main.py", "requirements.txt", "PLAN.md", "README.md"):
        p = os.path.join(ROOT, fn)
        if os.path.exists(p):
            items.append((fn, p))

    # 4) 模型与推理引擎（仓库/CI 里可能没有，缺失时跳过；with_model=False 生成“不含模型”的轻量包）
    models_dir = os.path.join(ROOT, "models")
    if with_model and os.path.isdir(models_dir):
        for fn in os.listdir(models_dir):
            if fn.lower().endswith(".gguf"):
                items.append(("models/" + fn, os.path.join(models_dir, fn)))
    runtime_dir = os.path.join(ROOT, "runtime")
    if os.path.isdir(runtime_dir):
        items += walk("runtime", runtime_dir)

    # 5) 可执行文件
    items.append(("MCTL.exe", os.path.join(BIN, "MCTL.exe")))
    if not portable:
        items.append(("uninstall.exe", os.path.join(BIN, "uninstall.exe")))

    # 6) 默认配置 / 空缓存 / 空自定义术语表（不打包用户个人数据）
    items += generated(portable, with_model)

    # 去重 + 只保留存在的文件
    seen = {}
    for dest, src in items:
        if dest in seen:
            raise SystemExit(f"安装包内路径重复：{dest}")
        if not os.path.isfile(src):
            raise SystemExit(f"缺少文件：{src}")
        seen[dest] = src
    return sorted(seen.items(), key=lambda x: x[0].lower())


def generated(portable: bool = False, with_model: bool = True):
    tmp = os.path.join(ROOT, ".build", "_gen")
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp, exist_ok=True)
    out = []

    cfg = json.load(open(os.path.join(ROOT, "config.json"), encoding="utf-8"))
    cfg["output_dir"] = "output"
    cfg["win_geom"] = ""
    cfg["remember_window"] = True
    cfg["lang_format"] = "auto"
    p = os.path.join(tmp, "config.json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    out.append(("config.json", p))

    for name in ("cache.json", "user_glossary.json"):
        p = os.path.join(tmp, name)
        with open(p, "w", encoding="utf-8") as f:
            f.write("{}")
        out.append((f"data/{name}", p))

    readme = os.path.join(tmp, "使用说明.txt")
    with open(readme, "w", encoding="utf-8") as f:
        if portable:
            f.write(
                "MCTL 1.0 便携版 —— 本地离线 Minecraft 汉化工具\n"
                "===============================================\n\n"
                "启动：解压后双击文件夹里的 MCTL.exe。\n"
                "     启动时会先显示一个 MCTL 启动画面，加载完引擎后自动进入主页。\n\n"
                + ("" if with_model else
                   "本包**不含模型**（约 1.8 GB）：首次启动会在后台自动下载，\n"
                   "主页「推理引擎」会显示「模型下载中 xx%」，下载完成后自动启动引擎。\n"
                   "下载源默认走 hf-mirror 国内镜像，失败自动换 HuggingFace 官方。\n\n")
                + "【重要】建议先解除压缩包的锁定，再解压，可以省掉所有安全提示：\n"
                "  右键压缩包 → 属性 → 勾选「解除锁定」→ 确定 → 再解压。\n"
                "  已经解压了也没关系，任选一种：\n"
                "    · 双击文件夹里的「解除锁定.bat」\n"
                "    · 或开始菜单打开 PowerShell，执行：\n"
                "        Get-ChildItem '解压目录' -Recurse -File | Unblock-File\n\n"
                "如果仍然弹出「Windows 已保护你的电脑 / 无法验证发布者」：\n"
                "  这是 Windows 对“从网上下载的文件”的提示，不是报毒。\n"
                "  点「更多信息」→「仍要运行」（exe）或「运行」（cmd）即可，只需一次。\n"
                "  注意：.cmd / .bat 脚本无法做数字签名，没解除锁定时一定会显示“未知发布者”。\n\n"
                "注意：请解压到**可写目录**（例如 D:\\Games\\MCTL，或桌面文件夹），\n"
                "      不要放在 C:\\Program Files 这类需要管理员权限的位置，\n"
                "      否则配置、缓存和输出文件会写不进去。\n\n"
                "目录说明：\n"
                "  models\\   内置混元 Hy-MT3 模型（1.8GB，请勿删除）\n"
                "  runtime\\  llama.cpp 推理引擎（CUDA 13）\n"
                "  output\\   汉化产物默认输出位置\n"
                "  data\\     缓存与术语表\n"
                "  python\\   内置 Python 运行时（无需另外安装 Python）\n\n"
                "卸载：直接删除整个 MCTL 文件夹即可，不会残留注册表项。\n"
                "      如果想保留汉化成果，先把 output\\ 里的文件拷出来。\n\n"
                "首次启动会把约 2GB 模型加载到显存（1~3 秒），翻译全程离线。\n"
            )
        else:
            f.write(
                "MCTL 1.0 —— 本地离线 Minecraft 汉化工具\n"
                "=====================================\n\n"
                "启动：开始菜单或桌面上的「MCTL」快捷方式。\n"
                "卸载：控制面板 → 程序和功能 → MCTL，或运行安装目录下的 uninstall.exe。\n\n"
                "目录说明：\n"
                "  models\\   内置混元 Hy-MT3 模型（1.8GB，请勿删除）\n"
                "  runtime\\  llama.cpp 推理引擎（CUDA 13）\n"
                "  output\\   汉化产物默认输出位置\n"
                "  data\\     缓存与术语表\n"
                "  python\\   内置 Python 运行时（无需另外安装 Python）\n\n"
                "首次启动会加载约 2GB 模型到显存，约需 1~3 秒；翻译全程离线。\n"
                "如提示「Internet 安全设置阻止打开文件」，双击「解除锁定.bat」即可。\n"
            )
    out.append(("使用说明.txt", readme))

    # 一键解除 Internet 来源锁定（Zone.Identifier），解决“安全设置阻止打开文件”的提示
    bat = os.path.join(tmp, "解除锁定.bat")
    with open(bat, "w", encoding="utf-8", newline="\r\n") as f:
        f.write(
            "@echo off\r\n"
            "chcp 65001 >nul\r\n"
            "echo 正在解除本文件夹内所有文件的“网络来源”标记...\r\n"
            "powershell -NoProfile -ExecutionPolicy Bypass -Command \"Get-ChildItem -LiteralPath '%~dp0' -Recurse -File -Force | Unblock-File -ErrorAction SilentlyContinue\"\r\n"
            "echo.\r\n"
            "echo 完成。现在可以双击 MCTL.exe 正常启动了。\r\n"
            "pause\r\n"
        )
    out.append(("解除锁定.bat", bat))
    return out


def gzip_to(out_f, src):
    with open(src, "rb") as si:
        gz = gzip.GzipFile(fileobj=out_f, mode="wb", compresslevel=1, mtime=0)
        shutil.copyfileobj(si, gz, 1024 * 1024)
        gz.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(ROOT, "dist", "MCTL-Setup-1.0.0.exe"))
    args = ap.parse_args()

    base = os.path.join(BIN, "installer.exe")
    if not os.path.exists(base):
        raise SystemExit("先编译 build/out/installer.exe")
    os.makedirs(os.path.dirname(args.out), exist_ok=True)

    items = build_items()
    total_src = sum(os.path.getsize(src) for _, src in items)
    print(f"待打包 {len(items)} 个文件，原始大小 {total_src / 1073741824:.2f} GB")

    t0 = time.time()
    index = []
    total_plain = 0
    with open(args.out, "wb") as f, open(base, "rb") as b:
        shutil.copyfileobj(b, f, 1024 * 1024)
        for i, (dest, src) in enumerate(items, 1):
            off = f.tell()
            size = os.path.getsize(src)
            total_plain += size
            ext = os.path.splitext(dest)[1].lower()
            if ext in STORE_EXT or size < 512:
                with open(src, "rb") as si:
                    shutil.copyfileobj(si, f, 1024 * 1024)
                method = 0
            else:
                gzip_to(f, src)
                method = 1
            stored = f.tell() - off
            index.append((dest, method, size, off, stored))
            if i % 200 == 0 or i == len(items):
                print(f"  [{i}/{len(items)}] {dest}  ({stored / 1048576:.1f} MB)")

        idx_off = f.tell()
        lines = ["MCTLIDX1", str(len(index))]
        for dest, method, size, off, stored in index:
            b64 = __import__("base64").b64encode(dest.encode("utf-8")).decode("ascii")
            lines.append(f"{b64}\t{method}\t{size}\t{off}\t{stored}")
        idx_bytes = "\n".join(lines).encode("utf-8")
        f.write(idx_bytes)
        footer = struct.pack("<8sqqqq", b"MCTLPK1\n", idx_off, len(idx_bytes), total_plain, 0)
        f.write(footer)

    out_size = os.path.getsize(args.out)
    print(f"\n完成：{args.out}")
    print(f"  原始数据 {total_plain / 1073741824:.2f} GB → 安装包 {out_size / 1073741824:.2f} GB "
          f"（压缩率 {out_size / total_plain * 100:.0f}%），耗时 {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
