"""翻译缓存：sha1(原文+目标语言) -> 译文，支持断点续翻与人工修订"""
import hashlib
import json
import os
import threading

APP_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DATA_DIR = os.path.join(APP_ROOT, "data")
CACHE_FILE = os.path.join(DATA_DIR, "cache.json")


class TranslationCache:
    def __init__(self):
        os.makedirs(DATA_DIR, exist_ok=True)
        self._lock = threading.Lock()
        self._data = {}
        self._dirty = False
        if os.path.exists(CACHE_FILE):
            try:
                with open(CACHE_FILE, encoding="utf-8") as f:
                    self._data = json.load(f)
            except Exception:
                self._data = {}

    @staticmethod
    def key(text: str, target: str) -> str:
        # v2：术语保护算法升级后旧译文作废
        return hashlib.sha1(("v2\x00" + text + "\x00" + target).encode("utf-8")).hexdigest()

    def get(self, text: str, target: str) -> str | None:
        with self._lock:
            return self._data.get(self.key(text, target))

    def put(self, text: str, target: str, translated: str):
        with self._lock:
            self._data[self.key(text, target)] = translated
            self._dirty = True

    def save(self):
        with self._lock:
            if not self._dirty:
                return
            tmp = CACHE_FILE + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self._data, f, ensure_ascii=False, indent=1)
            os.replace(tmp, CACHE_FILE)
            self._dirty = False

    # ---------- 统计 / 清理 ----------
    def count(self) -> int:
        with self._lock:
            return len(self._data)

    def size(self) -> int:
        """缓存文件字节数（尚未落盘时按内存估算）"""
        try:
            return os.path.getsize(CACHE_FILE)
        except OSError:
            with self._lock:
                return len(self._data) * 80

    def clear(self):
        with self._lock:
            self._data.clear()
            self._dirty = True

    def __len__(self):
        return len(self._data)
