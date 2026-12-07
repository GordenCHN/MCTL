"""整合包识别：实例文件夹 / CurseForge zip / Modrinth .mrpack"""
import json
import os
import shutil
import tempfile
import zipfile

from .formats import read_json_from_zip


class ModpackScan:
    """一次扫描的结果：待处理文件清单 + 提示信息"""

    def __init__(self, name: str):
        self.name = name
        self.mod_jars: list[str] = []       # 模组 jar
        self.resourcepacks: list[str] = []  # 资源包 zip
        self.shaderpacks: list[str] = []    # 光影包 zip
        self.notes: list[str] = []          # 无法处理/需要注意的信息
        self._tmpdir: str | None = None

    def cleanup(self):
        if self._tmpdir and os.path.isdir(self._tmpdir):
            shutil.rmtree(self._tmpdir, ignore_errors=True)
            self._tmpdir = None

    def _ensure_tmp(self) -> str:
        if not self._tmpdir:
            self._tmpdir = tempfile.mkdtemp(prefix="mctl_")
        return self._tmpdir

    def _extract_overrides(self, zf: zipfile.ZipFile, prefix: str):
        """提取 overrides 中捆绑的 mods / resourcepacks / shaderpacks"""
        tmp = self._ensure_tmp()
        found = 0
        for info in zf.infolist():
            n = info.filename.replace("\\", "/")
            if not n.startswith(prefix):
                continue
            rel = n[len(prefix):]
            for sub, sink in (("mods/", self.mod_jars),
                              ("resourcepacks/", self.resourcepacks),
                              ("shaderpacks/", self.shaderpacks)):
                if rel.startswith(sub) and not info.is_dir():
                    if rel.endswith((".jar", ".zip")) and not rel.endswith(".disabled"):
                        dest = os.path.join(tmp, rel.replace("/", os.sep))
                        os.makedirs(os.path.dirname(dest), exist_ok=True)
                        with zf.open(info) as src, open(dest, "wb") as out:
                            shutil.copyfileobj(src, out, 1 << 20)  # 流式拷贝，避免整包读进内存
                        sink.append(dest)
                        found += 1
                    break
        return found


def scan_instance(instance_dir: str) -> ModpackScan | None:
    """识别 .minecraft 实例文件夹（含 mods/ 或 versions/）"""
    mods = os.path.join(instance_dir, "mods")
    versions = os.path.join(instance_dir, "versions")
    if not (os.path.isdir(mods) or os.path.isdir(versions)):
        return None
    scan = ModpackScan(os.path.basename(instance_dir.rstrip("\\/")) or instance_dir)

    if os.path.isdir(mods):
        for f in sorted(os.listdir(mods)):
            p = os.path.join(mods, f)
            if f.lower().endswith(".jar") and not f.endswith(".disabled"):
                scan.mod_jars.append(p)

    for sub, sink in (("resourcepacks", scan.resourcepacks),
                      ("shaderpacks", scan.shaderpacks)):
        d = os.path.join(instance_dir, sub)
        if os.path.isdir(d):
            for f in sorted(os.listdir(d)):
                if f.lower().endswith(".zip") and not f.endswith(".disabled"):
                    sink.append(os.path.join(d, f))
    return scan


def scan_curseforge_zip(zip_path: str) -> ModpackScan | None:
    scan = None
    try:
        # 注意：overrides 提取必须在 with 块内完成，ZIP 关闭后再读会抛 ValueError
        with zipfile.ZipFile(zip_path) as zf:
            manifest = None
            for n in zf.namelist():
                base = n.rsplit("/", 1)[-1]
                if base == "manifest.json" and n.count("/") <= 1:
                    manifest = read_json_from_zip(zf, n)
                    break
            if not manifest:
                return None
            scan = ModpackScan(os.path.splitext(os.path.basename(zip_path))[0])
            n = scan._extract_overrides(zf, "overrides/")
        scan.notes.append(
            f"CurseForge 整合包共 {len(manifest.get('files', []))} 个外部模组文件，"
            "需要启动器先下载到实例 mods 目录；"
            f"本次处理包内 overrides 捆绑文件 {n} 个。")
        return scan
    except Exception:
        if scan is not None:
            scan.cleanup()
        return None


def scan_modrinth_mrpack(zip_path: str) -> ModpackScan | None:
    scan = None
    try:
        with zipfile.ZipFile(zip_path) as zf:
            index = None
            for n in zf.namelist():
                if n.lstrip("./") == "modrinth.index.json":
                    index = read_json_from_zip(zf, n)
                    break
            if not index:
                return None
            scan = ModpackScan(os.path.splitext(os.path.basename(zip_path))[0])
            n = scan._extract_overrides(zf, "overrides/")
        files = index.get("files", [])
        scan.notes.append(
            f"Modrinth 整合包共 {len(files)} 个外部下载文件，"
            "需要启动器先下载到实例 mods 目录；"
            f"本次处理包内 overrides 捆绑文件 {n} 个。")
        return scan
    except Exception:
        if scan is not None:
            scan.cleanup()
        return None


def classify_path(path: str) -> str:
    """返回类型: mod / shader / resourcepack / modpack_cf / modpack_mr / instance / unknown"""
    if os.path.isdir(path):
        if scan_instance(path):
            return "instance"
        return "unknown"
    lower = path.lower()
    if lower.endswith(".mrpack"):
        return "modpack_mr"
    if lower.endswith(".jar"):
        return "mod"
    if lower.endswith(".zip"):
        from .formats import classify_zip
        return classify_zip(path)
    return "unknown"
