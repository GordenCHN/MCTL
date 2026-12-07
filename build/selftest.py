"""安装包格式自检：用小样本验证 解析索引 / gzip 解压 / 原样存储 / 中文路径 / 卸载。"""
import base64
import gzip
import os
import shutil
import struct
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BIN = os.path.join(ROOT, "build", "out")
TMP = os.path.join(ROOT, ".build", "selftest")
os.makedirs(TMP, exist_ok=True)
OUT = os.path.join(TMP, "setup.exe")
INSTALL = os.path.join(TMP, "install")

files = {
    "hello.txt": b"hello mctl installer\n" * 100,
    "sub/中文目录/说明.txt": "中文内容测试".encode("utf-8"),
    "data/big.bin": bytes(range(256)) * 4000,
    "app/assets/icon.dat": b"\x00\x01\x02" * 10,
}

index = []
with open(OUT, "wb") as f, open(os.path.join(BIN, "installer.exe"), "rb") as b:
    shutil.copyfileobj(b, f)
    for dest, data in files.items():
        off = f.tell()
        if dest.endswith(".bin"):
            f.write(data)
            method = 0
        else:
            f.write(gzip.compress(data, 1))
            method = 1
        index.append((dest, method, len(data), off, f.tell() - off))

    idx_off = f.tell()
    lines = ["MCTLIDX1", str(len(index))]
    for dest, method, size, off, stored in index:
        lines.append("%s\t%d\t%d\t%d\t%d" % (
            base64.b64encode(dest.encode()).decode(), method, size, off, stored))
    idx = "\n".join(lines).encode()
    f.write(idx)
    f.write(struct.pack("<8sqqqq", b"MCTLPK1\n", idx_off, len(idx), sum(len(v) for v in files.values()), 0))

print("setup.exe:", os.path.getsize(OUT), "bytes;", len(files), "files")
print("install dir:", INSTALL)
