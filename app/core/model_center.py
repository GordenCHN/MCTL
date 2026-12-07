"""模型下载中心：后台下载 + 状态广播（主页胶囊、设置页、下载对话框共用）。

用 daemon 线程而不是 QThread：下载卡在网络上时，程序退出不会被线程拖住，
也不会出现 "QThread: Destroyed while thread is still running"。
"""
import threading

from PySide6.QtCore import QObject, Signal

from .downloader import SOURCES, DownloadCancelled, ModelDownloader
from .engine import MODELS_DIR, find_model


class ModelCenter(QObject):
    state_changed = Signal(str, int, str)   # state, pct, detail
    finished = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._dl: ModelDownloader | None = None
        self._thread: threading.Thread | None = None
        self.state = "idle"      # idle / downloading / done / error
        self.pct = 0
        self.detail = ""

    # ------------------------------------------------------------ 查询
    def has_model(self) -> bool:
        return find_model() is not None

    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def state_text(self) -> str:
        if self.state == "downloading":
            return f"模型下载中 {self.pct}%"
        if self.state == "error":
            return "模型下载失败，点击重试"
        if self.state == "done":
            return "模型已就绪"
        return "缺少模型，点击下载"

    # ------------------------------------------------------------ 控制
    def start(self, sources=None):
        if self.is_running():
            return
        if self.has_model():
            self._set("done", 100, "")
            return
        self._dl = ModelDownloader(MODELS_DIR, sources=sources or list(SOURCES))
        self._set("downloading", 0, "")
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def cancel(self):
        if self._dl is not None:
            self._dl.cancel()
        self._set("idle", 0, "已取消")

    def wait(self, ms: int = 2000):
        if self._thread is not None:
            self._thread.join(ms / 1000)

    # ------------------------------------------------------------ 线程
    def _run(self):
        try:
            path = self._dl.download(
                progress=lambda d, t, s: self._on_prog(d, t, s))
            self._set("done", 100, "")
            self.finished.emit(path)
        except DownloadCancelled:
            self._set("idle", 0, "已取消")
        except Exception as e:
            self._set("error", self.pct, str(e))

    def _on_prog(self, done: int, total: int, speed: float):
        pct = int(done * 100 / total) if total else 0
        self._set("downloading", pct, f"{speed / 1048576:.1f} MB/s")

    def _set(self, state: str, pct: int, detail: str):
        self.state, self.pct, self.detail = state, pct, detail
        self.state_changed.emit(state, pct, detail)
