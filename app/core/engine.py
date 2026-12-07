"""llama-server 推理引擎管理：启动 / 健康检查 / 关闭 / 自动下载运行时"""
import os
import subprocess
import threading
import zipfile
import time
import requests
from PySide6.QtCore import QObject, Signal

APP_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RUNTIME_DIR = os.path.join(APP_ROOT, "runtime")
MODELS_DIR = os.path.join(APP_ROOT, "models")
SERVER_EXE = os.path.join(RUNTIME_DIR, "llama-server.exe")

RELEASE_TAG = "b13004"
ASSET_SERVER = f"llama-{RELEASE_TAG}-bin-win-cuda-13.5-x64.zip"
ASSET_CUDART = f"cudart-llama-bin-win-cuda-13.5-x64.zip"
MIRRORS = [
    "https://gh-proxy.com/https://github.com/ggml-org/llama.cpp/releases/download/{tag}/{asset}",
    "https://github.com/ggml-org/llama.cpp/releases/download/{tag}/{asset}",
]


def find_model() -> str | None:
    if os.path.isdir(MODELS_DIR):
        for name in sorted(os.listdir(MODELS_DIR)):
            if name.lower().endswith(".gguf"):
                return os.path.join(MODELS_DIR, name)
    return None


class Engine(QObject):
    state_changed = Signal(str)   # stopped / downloading / starting / ready / error
    log_line = Signal(str)
    download_progress = Signal(int, int)  # done, total

    def __init__(self, config):
        super().__init__()
        self.config = config
        self.proc: subprocess.Popen | None = None
        self._stop_flag = threading.Event()

    # ---------- 状态 ----------
    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.config.get('port', 17832)}"

    def exe_exists(self) -> bool:
        return os.path.exists(SERVER_EXE)

    def model_path(self) -> str | None:
        return find_model()

    def state(self) -> str:
        if self.proc and self.proc.poll() is None:
            return "ready" if self._healthy() else "starting"
        if self.proc is None and self._healthy():
            return "ready"  # 外部已运行的 llama-server
        return "stopped"

    # ---------- 运行时自动下载 ----------
    def ensure_runtime(self) -> bool:
        if self.exe_exists():
            return True
        self.state_changed.emit("downloading")
        tmp = os.path.join(RUNTIME_DIR, "_dl")
        os.makedirs(tmp, exist_ok=True)
        try:
            for asset in (ASSET_SERVER, ASSET_CUDART):
                dest = os.path.join(tmp, asset)
                self._download(asset, dest)
            with zipfile.ZipFile(os.path.join(tmp, ASSET_SERVER)) as z:
                z.extractall(RUNTIME_DIR)
            with zipfile.ZipFile(os.path.join(tmp, ASSET_CUDART)) as z:
                z.extractall(RUNTIME_DIR)
            return self.exe_exists()
        except Exception as e:
            self.log_line.emit(f"[runtime] 下载失败: {e}")
            return False
        finally:
            try:
                for f in os.listdir(tmp):
                    os.remove(os.path.join(tmp, f))
                os.rmdir(tmp)
            except OSError:
                pass

    def _download(self, asset: str, dest: str):
        errors = []
        for tpl in MIRRORS:
            url = tpl.format(tag=RELEASE_TAG, asset=asset)
            try:
                self.log_line.emit(f"[runtime] 下载 {asset} ...")
                with requests.get(url, stream=True, timeout=30) as r:
                    r.raise_for_status()
                    total = int(r.headers.get("content-length", 0))
                    done = 0
                    with open(dest, "wb") as f:
                        for chunk in r.iter_content(1 << 20):
                            f.write(chunk)
                            done += len(chunk)
                            if total:
                                self.download_progress.emit(done, total)
                return
            except Exception as e:
                errors.append(f"{url}: {e}")
        raise RuntimeError("全部下载源失败:\n" + "\n".join(errors))

    # ---------- 启动 / 停止 ----------
    def _build_args(self, model: str, kv: str) -> list:
        """启动参数。省内存三件套：
        - KV 缓存量化（q8_0）+ FlashAttention：KV 占用直接减半，质量几乎无损
        - -b/-ub 缩小逻辑/物理批：降低计算缓冲
        - --cache-ram 0：关掉服务端最多 8GB 的上下文缓存（长时间翻译不再越吃越多）
        """
        args = [
            SERVER_EXE,
            "-m", model,
            "--host", "127.0.0.1",
            "--port", str(self.config.get("port", 17832)),
            "-ngl", str(self.config.get("n_gpu_layers", 99)),
            "-c", str(self.config.get("context", 8192)),
            "-np", str(self.config.get("parallel", 4)),
            "-b", str(self.config.get("n_batch", 1024)),
            "-ub", str(self.config.get("n_ubatch", 256)),
            "--cache-ram", str(self.config.get("cache_ram", 0)),
            "--prio", "0",          # 降低推理线程优先级，保持系统流畅
            "--prio-batch", "0",
            "--no-webui",
        ]
        if kv and kv.lower() != "f16":
            # 量化 KV 必须配合 FlashAttention
            args += ["-fa", "on", "-ctk", kv, "-ctv", kv]
        else:
            args += ["-fa", "auto"]
        return args

    def _launch(self, model: str, kv: str) -> bool:
        args = self._build_args(model, kv)
        self._stop_flag.clear()
        try:
            flags = subprocess.CREATE_NO_WINDOW
            self.proc = subprocess.Popen(
                args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace",
                creationflags=flags, cwd=RUNTIME_DIR,
            )
        except Exception as e:
            self.log_line.emit(f"[engine] 启动失败: {e}")
            return False

        threading.Thread(target=self._pump_log, daemon=True).start()
        self._set_low_priority()

        deadline = time.time() + 300
        while time.time() < deadline:
            if self._stop_flag.is_set():
                return False
            if self.proc.poll() is not None:
                self.log_line.emit("[engine] llama-server 异常退出")
                return False
            if self._healthy():
                return True
            time.sleep(0.5)
        self.stop()
        return False

    def start(self) -> bool:
        if not self.exe_exists():
            if not self.ensure_runtime():
                self.state_changed.emit("error")
                return False
        model = self.model_path()
        if not model:
            self.log_line.emit("[engine] models/ 目录下未找到 GGUF 模型文件")
            self.state_changed.emit("error")
            return False

        self.state_changed.emit("starting")
        kv = str(self.config.get("kv_type", "q8_0")).lower()
        ok = self._launch(model, kv)
        # 极老的显卡不支持 FlashAttention / 量化 KV 时自动回退，避免直接起不来
        if not ok and not self._stop_flag.is_set() and kv != "f16":
            self.log_line.emit(f"[engine] KV 缓存 {kv} / FlashAttention 启动失败，回退 F16 重试…")
            ok = self._launch(model, "f16")
        if not ok:
            if not self._stop_flag.is_set():
                self.state_changed.emit("error")
            return False

        self.state_changed.emit("ready")
        self.log_line.emit("[engine] llama-server 就绪")

        try:
            ngl = int(self.config.get("n_gpu_layers", 99))
        except (TypeError, ValueError):
            ngl = 99
        if self.config.get("trim_ram", True) and ngl >= 90:
            if self.trim_working_set():
                self.log_line.emit("[engine] 已回收模型内存页（权重已在显存，不影响推理速度）")
        return True

    def trim_working_set(self) -> bool:
        """模型全量载入显存后，回收进程里 mmap 的模型文件页。
        这些页只是加载时读过一次，不再参与推理；回收后任务管理器占用从数 GB 降到几十 MB，
        需要时系统会自动从文件缓存重新换入。"""
        try:
            import ctypes
            PROCESS_SET_QUOTA = 0x0100
            PROCESS_QUERY_INFORMATION = 0x0400
            h = ctypes.windll.kernel32.OpenProcess(
                PROCESS_SET_QUOTA | PROCESS_QUERY_INFORMATION, False, self.proc.pid)
            if not h:
                return False
            ctypes.windll.kernel32.SetProcessWorkingSetSize(
                h, ctypes.c_size_t(-1), ctypes.c_size_t(-1))
            ctypes.windll.kernel32.CloseHandle(h)
            return True
        except Exception:
            return False

    def _set_low_priority(self):
        """llama-server 进程设为低于正常优先级，翻译时前台应用依然流畅（核显/低端机友好）"""
        try:
            import ctypes
            PROCESS_SET_INFORMATION = 0x0200
            h = ctypes.windll.kernel32.OpenProcess(
                PROCESS_SET_INFORMATION, False, self.proc.pid)
            if not h:
                raise OSError("OpenProcess 失败")
            BELOW_NORMAL_PRIORITY_CLASS = 0x4000
            ctypes.windll.kernel32.SetPriorityClass(h, BELOW_NORMAL_PRIORITY_CLASS)
            ctypes.windll.kernel32.CloseHandle(h)
            self.log_line.emit("[engine] llama-server 已设为低进程优先级")
        except Exception as e:
            self.log_line.emit(f"[engine] 设置进程优先级失败: {e}")

    def _pump_log(self):
        proc = self.proc
        try:
            for line in proc.stdout:
                if self._stop_flag.is_set():
                    break
                self.log_line.emit(line.rstrip())
        except (ValueError, OSError):
            pass

    def _healthy(self) -> bool:
        try:
            r = requests.get(self.base_url + "/health", timeout=2)
            return r.status_code == 200
        except Exception:
            return False

    def stop(self):
        self._stop_flag.set()
        if self.proc and self.proc.poll() is None:
            try:
                self.proc.terminate()
                self.proc.wait(timeout=5)
            except Exception:
                try:
                    self.proc.kill()
                except Exception:
                    pass
        self.proc = None
        self.state_changed.emit("stopped")

    # ---------- 翻译请求 ----------
    def chat(self, messages: list, sampling: dict, timeout: float = 300) -> str:
        payload = {
            "messages": messages,
            "temperature": sampling.get("temperature", 0.7),
            "top_p": sampling.get("top_p", 0.8),
            "top_k": sampling.get("top_k", 20),
            "repeat_penalty": sampling.get("repeat_penalty", 1.05),
            "max_tokens": sampling.get("max_tokens", 4096),
        }
        url = self.base_url + "/v1/chat/completions"
        # 每个线程复用自己的 keep-alive 连接（原来每次请求都重新建立 TCP 连接）
        for attempt in (0, 1):
            try:
                r = _http().post(url, json=payload, timeout=timeout)
                r.raise_for_status()
                return r.json()["choices"][0]["message"]["content"]
            except requests.exceptions.ConnectionError:
                _TLS.session = None      # 引擎重启后旧连接已失效，重建一次
                if attempt:
                    raise


_TLS = threading.local()


def _http() -> "requests.Session":
    """线程内的 HTTP 会话（连接池复用），避免每条批量请求都三次握手。"""
    s = getattr(_TLS, "session", None)
    if s is None:
        s = requests.Session()
        adapter = requests.adapters.HTTPAdapter(pool_connections=4, pool_maxsize=32)
        s.mount("http://", adapter)
        s.mount("https://", adapter)
        _TLS.session = s
    return s
