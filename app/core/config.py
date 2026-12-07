"""应用配置：config.json 读写"""
import json
import os

APP_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CONFIG_FILE = os.path.join(APP_ROOT, "config.json")

DEFAULTS = {
    "port": 17832,
    "n_gpu_layers": 99,
    "context": 12288,
    "parallel": 8,
    "workers": 12,
    "batch_size": 24,
    "batch_chars": 1200,    # 每批字符预算：防止长条目把槽位上下文撑爆
    # ---- 内存/显存优化 ----
    "kv_type": "q8_0",      # KV 缓存精度：q8_0 省一半，f16 最高精度
    "n_batch": 1024,        # llama.cpp -b（逻辑批）
    "n_ubatch": 256,        # llama.cpp -ub（物理批，决定计算缓冲大小）
    "cache_ram": 0,         # 服务端上下文缓存上限 MiB（0 = 关闭，默认曾为 8192）
    "trim_ram": True,       # 启动后回收 mmap 的模型内存页
    "target_lang": "简体中文",
    "temperature": 0.3,
    "top_p": 0.8,
    "top_k": 20,
    "repeat_penalty": 1.05,
    "force_retranslate": False,
    "lang_format": "auto",
    "replace_in_place": False,
    "use_glossary": True,       # 是否启用术语表保护/回填
    "open_output_after": False, # 翻译完成后自动打开输出目录
    "remember_window": True,    # 记住窗口大小与位置
    "win_geom": "",             # "x,y,w,h"
    "theme_color": "蔚蓝",
    "bg_image": "",
    "bg_dim": 30,
    "bg_decorations": True,
    "anim_page": True,
    "anim_cards": True,
    "window_radius": 6,
    "output_dir": os.path.join(APP_ROOT, "output"),
}


class Config(dict):
    def __init__(self):
        super().__init__(DEFAULTS)
        self.load()

    def load(self):
        if not os.path.exists(CONFIG_FILE):
            return
        try:
            with open(CONFIG_FILE, encoding="utf-8") as f:
                data = json.load(f)
            self.update({k: v for k, v in data.items() if k in DEFAULTS})
        except Exception:
            return
        # 旧版本（没有 kv_type）升级为省内存默认值，只迁移一次
        if "kv_type" not in data:
            if data.get("context") == 16384:
                self["context"] = 8192
            if data.get("parallel") == 8:
                self["parallel"] = 4
            if data.get("replace_in_place") is True:
                self["replace_in_place"] = False
        # 旧版本（没有 batch_chars）升级翻译策略：降温 + 字符预算分批
        if "batch_chars" not in data:
            if float(data.get("temperature", 0.7)) == 0.7:
                self["temperature"] = 0.3
        # 参数合法性兜底
        self["context"] = max(2048, min(65536, int(self.get("context", 12288))))
        self["parallel"] = max(1, min(16, int(self.get("parallel", 8))))
        self["bg_dim"] = max(0, min(80, int(self.get("bg_dim", 30))))
        if str(self.get("kv_type", "q8_0")).lower() not in ("q8_0", "f16"):
            self["kv_type"] = "q8_0"

    def save(self):
        try:
            tmp = CONFIG_FILE + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self, f, ensure_ascii=False, indent=2)
            os.replace(tmp, CONFIG_FILE)   # 原子替换，避免断电/崩溃写坏配置
        except Exception:
            pass
