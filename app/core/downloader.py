"""模型下载器：多源（国内镜像 / 官方 / 自定义）+ 分段并发 + 断点续传 + SHA256 校验。

参考 PCL2 下载器的思路：每个文件准备多个候选源，逐个尝试；分段 Range 下载，
失败/超时自动换源，下完校验哈希。国内访问 HuggingFace 时首选 hf-mirror 镜像。
"""
import hashlib
import json
import os
import threading
import time

import requests

MODEL_FILE = "Hy-MT3-1.8B-Q8_0.gguf"
MODEL_SIZE = 1908528448
MODEL_SHA256 = "03e246991a57d31fe01ac203331e032eabd327ffd0098e570411b811f6119af8"

_HF_PATH = "tencent/Hy-MT3-1.8B-GGUF/resolve/main/" + MODEL_FILE

# 顺序即“自动”模式的优先级：国内镜像 → 官方
SOURCES = [
    ("国内镜像（hf-mirror）", "https://hf-mirror.com/" + _HF_PATH),
    ("HuggingFace 官方", "https://huggingface.co/" + _HF_PATH),
]

CHUNK = 256 * 1024
TIMEOUT = (10, 30)


class DownloadCancelled(Exception):
    pass


class DownloadError(Exception):
    pass


class ModelDownloader:
    def __init__(self, dest_dir: str, filename: str = MODEL_FILE,
                 size: int = MODEL_SIZE, sha256: str = MODEL_SHA256,
                 sources=None, segments: int = 4):
        self.dest_dir = dest_dir
        self.dest = os.path.join(dest_dir, filename)
        self.part = self.dest + ".part"          # 未下完先写 .part，避免被当成模型加载
        self.state_path = self.part + ".mctl.json"
        self.size = size
        self.sha256 = sha256
        self.sources = list(sources or SOURCES)
        self.segments = max(1, int(segments))

        self._lock = threading.Lock()
        self._cancel = threading.Event()
        self._done = 0
        self._ranges = []          # [[start, end, done], ...]
        self._current_source = ""

    # ------------------------------------------------------------ 控制
    def cancel(self):
        self._cancel.set()

    @property
    def cancelled(self) -> bool:
        return self._cancel.is_set()

    # ------------------------------------------------------------ 状态
    def _load_state(self):
        try:
            with open(self.state_path, encoding="utf-8") as f:
                st = json.load(f)
            if st.get("size") == self.size and st.get("sha256") == self.sha256:
                return st
        except Exception:
            pass
        return None

    def _save_state(self):
        with self._lock:
            data = {"size": self.size, "sha256": self.sha256,
                    "source": self._current_source,
                    "segments": [list(r) for r in self._ranges]}
        tmp = self.state_path + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f)
            os.replace(tmp, self.state_path)
        except Exception:
            pass

    def _build_ranges(self):
        per = self.size // self.segments
        self._ranges = []
        for i in range(self.segments):
            start = i * per
            end = (self.size - 1) if i == self.segments - 1 else (start + per - 1)
            self._ranges.append([start, end, 0])
        self._done = 0

    def _restore_partial(self):
        """已有 .part 文件/状态时续传，否则重建。"""
        state = self._load_state()
        if (state and os.path.isfile(self.part)
                and os.path.getsize(self.part) == self.size):
            self._ranges = [list(r) for r in state["segments"]]
            self._done = sum(r[2] for r in self._ranges)
            return
        os.makedirs(self.dest_dir, exist_ok=True)
        with open(self.part, "wb") as f:
            f.truncate(self.size)   # 预分配，避免多线程写入时反复扩容
        self._build_ranges()
        self._save_state()

    # ------------------------------------------------------------ 探测
    @staticmethod
    def _probe(url: str) -> int:
        """返回文件大小；不支持 Range 时仍返回大小（后续单段下载）。"""
        try:
            r = requests.get(url, headers={"Range": "bytes=0-0"},
                             stream=True, timeout=TIMEOUT, allow_redirects=True)
            try:
                if r.status_code in (200, 206):
                    cr = r.headers.get("Content-Range", "")
                    if "/" in cr:
                        return int(cr.rsplit("/", 1)[1])
                    cl = r.headers.get("Content-Length")
                    if cl:
                        return int(cl)
            finally:
                r.close()
        except Exception:
            pass
        return 0

    # ------------------------------------------------------------ 单段下载
    def _worker(self, idx: int, url: str, errors: list, name: str = ""):
        start, end, done = self._ranges[idx]
        pos = start + done
        if pos > end:
            return
        headers = {"Range": "bytes=%d-%d" % (pos, end)}
        try:
            with requests.get(url, headers=headers, stream=True,
                              timeout=TIMEOUT, allow_redirects=True) as r:
                if r.status_code == 416:
                    self._ranges[idx][2] = end - start + 1
                    return
                if r.status_code not in (200, 206):
                    raise DownloadError("HTTP %d" % r.status_code)
                if r.status_code == 200:
                    # 服务器忽略 Range：只有从 0 开始的整段能用
                    if idx != 0 or start != 0:
                        raise DownloadError("该源不支持断点续传")
                    pos = 0
                with open(self.part, "r+b") as f:
                    f.seek(pos)
                    for chunk in r.iter_content(CHUNK):
                        if self._cancel.is_set():
                            raise DownloadCancelled()
                        if not chunk:
                            continue
                        if pos + len(chunk) > end + 1:
                            chunk = chunk[:end + 1 - pos]
                        f.write(chunk)
                        n = len(chunk)
                        pos += n
                        with self._lock:
                            self._done += n
                            self._ranges[idx][2] += n
                        if pos > end:
                            break
        except DownloadCancelled:
            return          # 取消由主流程统一检查，这里安静退出，避免线程打印堆栈
        except Exception as e:
            errors.append("%s: %s" % (name or url, e))

    # ------------------------------------------------------------ 主流程
    def download(self, progress=None, log=None) -> str:
        """下载并校验，返回模型路径。progress(done, total, speed_bps)。"""
        os.makedirs(self.dest_dir, exist_ok=True)
        last_err = ""
        for name, url in self.sources:
            if self._cancel.is_set():
                raise DownloadCancelled()
            if log:
                log("[下载] 源：%s" % name)
            self._current_source = name
            try:
                self._restore_partial()
                self._download_from(url, progress, log)
                if self._cancel.is_set():
                    raise DownloadCancelled()
                self._verify(progress, log)
                try:
                    os.remove(self.state_path)
                except OSError:
                    pass
                return self.dest
            except DownloadCancelled:
                self._save_state()
                raise
            except Exception as e:
                last_err = "%s：%s" % (name, e)
                if log:
                    log("[下载] %s 失败，尝试下一个源" % last_err)
                self._save_state()
        raise DownloadError("所有下载源都失败：%s" % last_err)

    def _download_from(self, url: str, progress, log):
        self._cancel.clear()
        name = self._current_source
        errors = []
        threads = []
        for i in range(self.segments):
            start, end, done = self._ranges[i]
            if start + done > end:
                continue
            t = threading.Thread(target=self._worker, args=(i, url, errors, name), daemon=True)
            t.start()
            threads.append(t)

        last_t = time.time()
        last_done = self._done
        while any(t.is_alive() for t in threads):
            time.sleep(0.4)
            now = time.time()
            done = self._done
            dt = now - last_t
            speed = (done - last_done) / dt if dt > 0 else 0.0
            last_t, last_done = now, done
            if progress:
                progress(done, self.size, speed)
            self._save_state()
        for t in threads:
            t.join()
        if self._cancel.is_set():
            raise DownloadCancelled()
        if errors:
            raise DownloadError(errors[0])

    def _verify(self, progress, log):
        if self._cancel.is_set():
            raise DownloadCancelled()
        if os.path.getsize(self.part) != self.size:
            raise DownloadError("文件大小不符")
        if progress:
            progress(self.size, self.size, 0.0)
        if log:
            log("[下载] 校验 SHA256…")
        h = hashlib.sha256()
        with open(self.part, "rb") as f:
            while True:
                if self._cancel.is_set():
                    raise DownloadCancelled()
                b = f.read(4 * 1024 * 1024)
                if not b:
                    break
                h.update(b)
        if h.hexdigest() != self.sha256:
            # 镜像内容不对，删掉重来，避免一直复用坏数据
            try:
                os.remove(self.part)
            except OSError:
                pass
            raise DownloadError("SHA256 校验失败，已删除损坏文件")
        os.replace(self.part, self.dest)   # 校验通过才变成正式模型文件
