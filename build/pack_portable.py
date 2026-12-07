"""打包 MCTL 便携版 ZIP：解压后双击 MCTL.exe 即可运行，无需安装。

用法：python build/pack_portable.py [--out dist/MCTL-1.0.0-portable.zip]
"""
import argparse
import os
import sys
import time
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from pack import ROOT, build_items   # noqa: E402

TOP = "MCTL"          # 压缩包内顶层目录，避免解压后文件散落


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-model", action="store_true",
                    help="生成不含模型的轻量包（首次启动自动下载，约 700 MB）")
    ap.add_argument("--out", default="")
    args = ap.parse_args()
    if not args.out:
        name = "MCTL-1.0.0-lite.zip" if args.no_model else "MCTL-1.0.0-portable.zip"
        args.out = os.path.join(ROOT, "dist", name)
    os.makedirs(os.path.dirname(args.out), exist_ok=True)

    items = build_items(portable=True, with_model=not args.no_model)
    total = sum(os.path.getsize(src) for _, src in items)
    print(f"待打包 {len(items)} 个文件，原始大小 {total / 1073741824:.2f} GB")

    t0 = time.time()
    with zipfile.ZipFile(args.out, "w", zipfile.ZIP_DEFLATED,
                         compresslevel=1, allowZip64=True) as z:
        for i, (dest, src) in enumerate(items, 1):
            arc = TOP + "/" + dest
            if dest.lower().endswith(".gguf"):
                # 模型本身压不动，直接存储，省时间
                z.write(src, arc, compress_type=zipfile.ZIP_STORED)
            else:
                z.write(src, arc, compress_type=zipfile.ZIP_DEFLATED,
                        compresslevel=1)
            if i % 300 == 0 or i == len(items):
                print(f"  [{i}/{len(items)}] {arc}")

    size = os.path.getsize(args.out)
    print(f"\n完成：{args.out}")
    print(f"  {total / 1073741824:.2f} GB → {size / 1073741824:.2f} GB"
          f"（压缩率 {size / total * 100:.0f}%），耗时 {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
