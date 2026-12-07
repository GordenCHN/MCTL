"""设置页 —— 分段标签 + 分组卡片，改动即时生效。"""
import os
import subprocess

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QCheckBox, QColorDialog, QComboBox, QFileDialog,
                               QFrame, QHBoxLayout, QLabel, QScrollArea,
                               QSlider, QSpinBox, QStackedWidget, QVBoxLayout,
                               QWidget)

from .. import theme
from ..widgets import (Card, PageHeader, PrimaryButton, SecondaryButton,
                       SegmentedTabs, SettingRow, StatusChip, Swatch, ask,
                       make_label)
from ...core.cache import CACHE_FILE
from ...core.config import CONFIG_FILE
from ...core.engine import SERVER_EXE, find_model

APP_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))

SECTIONS = ["推理引擎", "翻译", "个性化", "输出", "数据"]

# 一键性能预设（重启引擎后生效）
PRESETS = {
    "省内存": {"context": 8192, "parallel": 4, "batch_size": 16},
    "均衡": {"context": 12288, "parallel": 8, "batch_size": 24},
    "高吞吐": {"context": 16384, "parallel": 8, "batch_size": 32},
}


def _short(path: str, keep: int = 52) -> str:
    path = str(path or "")
    if len(path) <= keep:
        return path
    return path[:keep // 2 - 1] + "…" + path[-(keep // 2 - 2):]


def _fmt_size(n: int) -> str:
    n = max(0, int(n))
    if n >= 1048576:
        return f"{n / 1048576:.1f} MB"
    if n >= 1024:
        return f"{n / 1024:.0f} KB"
    return f"{n} B"


class SettingsPage(QWidget):
    def __init__(self, window):
        super().__init__()
        self.win = window
        v = QVBoxLayout(self)
        v.setContentsMargins(12, 6, 12, 12)
        v.setSpacing(0)

        self.header = PageHeader("设置", "所有更改即时生效并自动保存到 config.json")
        v.addWidget(self.header)

        tab_row = QWidget(self)
        th = QHBoxLayout(tab_row)
        th.setContentsMargins(8, 0, 8, 12)
        th.setSpacing(0)
        self.tabs = SegmentedTabs(SECTIONS, tab_row)
        th.addWidget(self.tabs)
        th.addStretch()
        v.addWidget(tab_row)

        self.stack = QStackedWidget(self)
        self.stack.addWidget(self._wrap(self._build_engine()))
        self.stack.addWidget(self._wrap(self._build_translate()))
        self.stack.addWidget(self._wrap(self._build_appearance()))
        self.stack.addWidget(self._wrap(self._build_output()))
        self.stack.addWidget(self._wrap(self._build_data()))
        v.addWidget(self.stack, 1)

        self.tabs.changed.connect(self._switch)
        self.load_from_config()

        for sp in (self.spin_ngl, self.spin_parallel, self.spin_ctx, self.spin_port,
                   self.spin_batch, self.spin_workers):
            sp.valueChanged.connect(self.save_to_config)
        for sp in (self.spin_ctx, self.spin_parallel, self.spin_batch):
            sp.valueChanged.connect(self._refresh_preset_hint)
        self.spin_batch_chars.valueChanged.connect(self.save_to_config)
        self.slider_temp.valueChanged.connect(self._on_temp_change)
        self.chk_force.toggled.connect(self.save_to_config)
        self.chk_replace.toggled.connect(self.save_to_config)
        self.chk_open_out.toggled.connect(self.save_to_config)
        self.chk_glossary.toggled.connect(self._on_glossary_toggle)
        self.chk_remember.toggled.connect(self._on_remember_toggle)
        self.combo_format.currentIndexChanged.connect(self.save_to_config)
        self.combo_kv.currentIndexChanged.connect(self.save_to_config)
        self.combo_kv.currentIndexChanged.connect(self._update_mem_hint)
        self.chk_trim.toggled.connect(self.save_to_config)
        self.spin_ctx.valueChanged.connect(self._update_mem_hint)
        self.spin_ngl.valueChanged.connect(self._update_mem_hint)

    # ------------------------------------------------------------ 通用
    def _wrap(self, widget: QWidget) -> QScrollArea:
        holder = QWidget()
        hl = QVBoxLayout(holder)
        hl.setContentsMargins(0, 0, 2, 0)
        hl.setSpacing(0)
        hl.addWidget(widget)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.NoFrame)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sc.setWidget(holder)
        return sc

    def _column(self) -> tuple[QWidget, QVBoxLayout]:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        return w, v

    def _switch(self, idx: int):
        self.stack.setCurrentIndex(idx)
        if idx == SECTIONS.index("数据"):
            self.refresh_data_stats()

    def switch_section(self, name: str):
        if name in SECTIONS:
            idx = SECTIONS.index(name)
            self.tabs.setCurrentIndex(idx)
            self._switch(idx)

    # ------------------------------------------------------------ 推理引擎
    def _build_engine(self) -> QWidget:
        w, col = self._column()

        status = Card("运行状态", margins=(18, 12, 18, 14), spacing=8)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(10)
        self.state_chip = StatusChip(state="stopped")
        row.addWidget(self.state_chip)
        row.addStretch()
        btn_restart = PrimaryButton("启动 / 重启引擎")
        btn_stop = SecondaryButton("停止")
        btn_restart.clicked.connect(self.win.restart_engine)
        btn_stop.clicked.connect(self.win.stop_engine)
        row.addWidget(btn_restart)
        row.addWidget(btn_stop)
        status.body.addLayout(row)

        exe = make_label(
            f"llama-server 运行时：{'已就绪' if os.path.exists(SERVER_EXE) else '未安装（启动引擎时自动下载，或手动放入 runtime/ 目录）'}",
            "Hint", wrap=True)
        status.body.addWidget(exe)
        self.mem_hint = make_label("", "Hint", wrap=True)
        status.body.addWidget(self.mem_hint)
        col.addWidget(status)

        # 性能预设
        preset = Card("性能预设", margins=(18, 12, 18, 12), spacing=8)
        preset.body.addWidget(make_label(
            "一键切换推理参数，重启引擎后生效。显存吃紧选「省内存」，追速度选「高吞吐」。",
            "Hint", wrap=True))
        prow = QHBoxLayout()
        prow.setContentsMargins(0, 2, 0, 0)
        prow.setSpacing(8)
        for name, values in PRESETS.items():
            b = SecondaryButton(name, height=30)
            b.setMinimumWidth(84)
            b.setToolTip(f"上下文 {values['context']} · 并行 {values['parallel']}"
                         f" · 每批 {values['batch_size']} 条")
            b.clicked.connect(lambda _=False, n=name: self._apply_preset(n))
            prow.addWidget(b)
        prow.addStretch()
        preset.body.addLayout(prow)
        self.preset_tip = make_label("", "Mini")
        preset.body.addWidget(self.preset_tip)
        col.addWidget(preset)

        params = Card("运行参数", margins=(18, 6, 18, 8), spacing=0)
        self.spin_ngl = QSpinBox()
        self.spin_ngl.setRange(0, 99)
        self.spin_ngl.setFixedWidth(112)
        params.body.addWidget(SettingRow("GPU 层数 (ngl)", self.spin_ngl,
                                         "RTX 显卡保持 99 即全量加载到显存", divider=True))
        self.spin_parallel = QSpinBox()
        self.spin_parallel.setRange(1, 16)
        self.spin_parallel.setFixedWidth(112)
        params.body.addWidget(SettingRow("并行请求数", self.spin_parallel,
                                         "同时处理的槽位数，8 左右吞吐最好", divider=True))
        self.spin_ctx = QSpinBox()
        self.spin_ctx.setRange(2048, 65536)
        self.spin_ctx.setSingleStep(1024)
        self.spin_ctx.setFixedWidth(112)
        params.body.addWidget(SettingRow("上下文长度", self.spin_ctx,
                                         "翻译 8192~12288 足够，翻倍即翻倍占显存", divider=True))

        self.combo_kv = QComboBox()
        self.combo_kv.addItem("Q8_0（显存减半，推荐）", "q8_0")
        self.combo_kv.addItem("F16（最高精度，占得多）", "f16")
        self.combo_kv.setFixedWidth(220)
        params.body.addWidget(SettingRow("KV 缓存精度", self.combo_kv,
                                         "量化只影响缓存精度，译文几乎无差异", divider=True))

        self.spin_port = QSpinBox()
        self.spin_port.setRange(1024, 65535)
        self.spin_port.setFixedWidth(112)
        params.body.addWidget(SettingRow("服务端口", self.spin_port,
                                         "本地 llama-server 监听端口，改后需重启引擎", divider=True))

        self.chk_trim = QCheckBox("启动后回收模型内存页")
        params.body.addWidget(SettingRow("内存优化", self.chk_trim,
                                         "权重已在显存中，回收后内存占用从数 GB 降到几十 MB"))
        col.addWidget(params)

        # 模型信息
        model = Card("翻译模型", margins=(18, 12, 18, 14), spacing=6)
        self.model_label = make_label("", wrap=True)
        self.model_meta = make_label("", "Hint", wrap=True)
        model.body.addWidget(self.model_label)
        model.body.addWidget(self.model_meta)
        mrow = QHBoxLayout()
        mrow.setContentsMargins(0, 4, 0, 0)
        btn_model = SecondaryButton("打开模型目录", height=30)
        btn_model.clicked.connect(self.open_model_dir)
        mrow.addWidget(btn_model)
        btn_dl = SecondaryButton("下载模型…", height=30)
        btn_dl.clicked.connect(self.download_model)
        mrow.addWidget(btn_dl)
        mrow.addStretch()
        model.body.addLayout(mrow)
        col.addWidget(model)

        note = Card(margins=(18, 12, 18, 12), spacing=0)
        note.body.addWidget(make_label(
            "参数改动后请点击「启动 / 重启引擎」使其生效；翻译过程中重启会中断当前任务。",
            "Hint", wrap=True))
        col.addWidget(note)

        col.addStretch()
        return w

    # ------------------------------------------------------------ 翻译
    def _build_translate(self) -> QWidget:
        w, col = self._column()

        batch = Card("批量与并发", margins=(18, 6, 18, 8), spacing=0)
        self.spin_batch = QSpinBox()
        self.spin_batch.setRange(1, 60)
        self.spin_batch.setFixedWidth(112)
        batch.body.addWidget(SettingRow("每批条目数", self.spin_batch,
                                        "一次请求合并的条目，24 左右速度与准确率平衡",
                                        divider=True))
        self.spin_batch_chars = QSpinBox()
        self.spin_batch_chars.setRange(200, 6000)
        self.spin_batch_chars.setSingleStep(100)
        self.spin_batch_chars.setFixedWidth(112)
        batch.body.addWidget(SettingRow("每批字符预算", self.spin_batch_chars,
                                        "长文本自动少放几条，防止超出上下文被截断",
                                        divider=True))
        self.spin_workers = QSpinBox()
        self.spin_workers.setRange(1, 16)
        self.spin_workers.setFixedWidth(112)
        batch.body.addWidget(SettingRow("本地并发线程", self.spin_workers,
                                        "同时发出的批量请求数"))
        col.addWidget(batch)

        temp = Card("采样参数", margins=(18, 6, 18, 10), spacing=0)
        temp_box = QWidget()
        th = QHBoxLayout(temp_box)
        th.setContentsMargins(0, 0, 0, 0)
        th.setSpacing(10)
        self.slider_temp = QSlider(Qt.Horizontal)
        self.slider_temp.setRange(0, 100)
        self.slider_temp.setFixedWidth(190)
        self.temp_label = make_label("0.30", "Hint")
        self.temp_label.setFixedWidth(36)
        th.addWidget(self.slider_temp)
        th.addWidget(self.temp_label)
        th.addStretch()
        temp.body.addWidget(SettingRow("采样温度", temp_box,
                                       "越低越稳定、错译和重复更少；推荐 0.2 ~ 0.4"))
        col.addWidget(temp)

        fmt = Card("语言文件格式", margins=(18, 6, 18, 8), spacing=0)
        self.combo_format = QComboBox()
        self.combo_format.addItem("自动（按模组版本判断）", "auto")
        self.combo_format.addItem("旧版 .lang（≤ 1.12.2）", "lang")
        self.combo_format.addItem("新版 .json（1.13+）", "json")
        self.combo_format.setFixedWidth(236)
        fmt.body.addWidget(SettingRow("输出格式", self.combo_format,
                                      "旧版模组用 .lang，1.13+ 用 .json"))
        col.addWidget(fmt)

        beh = Card("翻译行为", margins=(18, 14, 18, 14), spacing=0)
        self.chk_force = QCheckBox("忽略已有中文，强制重新翻译")
        beh.body.addWidget(self._check_row(self.chk_force,
                                           "默认跳过已存在的中文条目，节省时间"))
        beh.body.addSpacing(10)
        self.chk_replace = QCheckBox("汉化 mods 目录中的模组时，自动替换原文件")
        beh.body.addWidget(self._check_row(
            self.chk_replace, "关闭时输出到 output 目录；开启后原模组会改名 .disabled 备份"))
        beh.body.addSpacing(10)
        self.chk_glossary = QCheckBox("使用术语表（内置 + 自定义词条）")
        beh.body.addWidget(self._check_row(
            self.chk_glossary, "开启后术语会先占位保护、再强制回填，保证译名统一"))
        beh.body.addSpacing(10)
        self.chk_open_out = QCheckBox("翻译完成后自动打开输出目录")
        beh.body.addWidget(self._check_row(
            self.chk_open_out, "任务较多时可能频繁弹出资源管理器"))
        col.addWidget(beh)

        col.addStretch()
        return w

    def _check_row(self, chk: QCheckBox, desc: str) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(3)
        v.addWidget(chk)
        lb = make_label(desc, "Mini", wrap=True)
        lb.setContentsMargins(24, 0, 0, 0)
        v.addWidget(lb)
        return w

    # ------------------------------------------------------------ 个性化
    def _build_appearance(self) -> QWidget:
        w, col = self._column()

        tc = Card("主题色", margins=(18, 14, 18, 14), spacing=10)
        tc.body.addWidget(make_label(
            "主色作用于标题栏、背景渐变与所有强调元素；也可自定义任意颜色。", "Hint", wrap=True))
        sw_row = QHBoxLayout()
        sw_row.setContentsMargins(0, 2, 0, 0)
        sw_row.setSpacing(10)
        self.swatches = []
        for name, color in theme.THEMES.items():
            sw = Swatch(color, name, tc)
            sw.clicked.connect(lambda _=False, n=name: self.set_theme(n))
            sw_row.addWidget(sw)
            self.swatches.append(sw)
        sw_row.addSpacing(6)
        btn_custom = SecondaryButton("自定义颜色…")
        btn_custom.clicked.connect(self.pick_custom_color)
        sw_row.addWidget(btn_custom)
        sw_row.addStretch()
        tc.body.addLayout(sw_row)
        self.theme_tip = make_label("", "Mini")
        tc.body.addWidget(self.theme_tip)
        col.addWidget(tc)

        bg = Card("背景", margins=(18, 6, 18, 10), spacing=0)
        self.combo_bg = QComboBox()
        self.combo_bg.addItem("主题色渐变", "gradient")
        self.combo_bg.addItem("自定义图片", "image")
        self.combo_bg.setFixedWidth(180)
        self.combo_bg.currentIndexChanged.connect(self._on_bg_mode)
        bg.body.addWidget(SettingRow("背景模式", self.combo_bg, divider=True))

        img_box = QWidget()
        ih = QHBoxLayout(img_box)
        ih.setContentsMargins(0, 0, 0, 0)
        ih.setSpacing(8)
        self.bg_path_label = make_label("", "Hint")
        self.bg_path_label.setWordWrap(False)
        btn_img = SecondaryButton("选择图片", height=30)
        btn_img.clicked.connect(self.pick_bg_image)
        btn_img_clear = SecondaryButton("清除", height=30)
        btn_img_clear.clicked.connect(lambda: self.set_bg_image(""))
        ih.addWidget(self.bg_path_label, 1)
        ih.addWidget(btn_img)
        ih.addWidget(btn_img_clear)
        bg.body.addWidget(SettingRow("背景图片", img_box, divider=True))

        dim_box = QWidget()
        dh = QHBoxLayout(dim_box)
        dh.setContentsMargins(0, 0, 0, 0)
        dh.setSpacing(10)
        self.slider_dim = QSlider(Qt.Horizontal)
        self.slider_dim.setRange(0, 80)
        self.slider_dim.setFixedWidth(190)
        self.slider_dim.valueChanged.connect(self._on_dim_change)
        self.dim_label = make_label("30%", "Hint")
        self.dim_label.setFixedWidth(36)
        dh.addWidget(self.slider_dim)
        dh.addWidget(self.dim_label)
        dh.addStretch()
        bg.body.addWidget(SettingRow("图片暗化", dim_box, divider=True))

        self.chk_decor = QCheckBox("显示背景装饰圆点（仅渐变模式）")
        self.chk_decor.toggled.connect(self._on_decor)
        bg.body.addWidget(self._check_row(self.chk_decor,
                                          "关闭后内容区只保留纯色渐变"))
        bg.body.setContentsMargins(0, 4, 0, 4)
        col.addWidget(bg)

        ac = Card("动画与窗口", margins=(18, 14, 18, 12), spacing=0)
        self.chk_page_anim = QCheckBox("页面切换滑动动画")
        self.chk_page_anim.toggled.connect(self._on_anim_page)
        ac.body.addWidget(self._check_row(self.chk_page_anim,
                                          "旧页淡出、新页从侧向滑入"))
        ac.body.addSpacing(10)
        self.chk_card_anim = QCheckBox("卡片错落浮入动画")
        self.chk_card_anim.toggled.connect(self._on_anim_cards)
        ac.body.addWidget(self._check_row(self.chk_card_anim,
                                          "页面首次显示时卡片逐张淡入"))
        ac.body.addSpacing(10)
        self.chk_remember = QCheckBox("记住窗口大小与位置")
        ac.body.addWidget(self._check_row(self.chk_remember,
                                          "下次启动时恢复上次的窗口尺寸与位置"))
        ac.body.addSpacing(10)
        self.combo_radius = QComboBox()
        for label, val in (("直角", 0), ("小", 4), ("标准", 6), ("大", 8), ("超大", 10)):
            self.combo_radius.addItem(label, val)
        self.combo_radius.setFixedWidth(120)
        self.combo_radius.currentIndexChanged.connect(self._on_radius)
        ac.body.addWidget(SettingRow("窗口圆角", self.combo_radius,
                                     "窗口与卡片边缘的圆角半径"))
        col.addWidget(ac)

        col.addStretch()
        return w

    # ------------------------------------------------------------ 输出
    def _build_output(self) -> QWidget:
        w, col = self._column()
        out = Card("输出目录", margins=(18, 14, 18, 14), spacing=10)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(10)
        self.out_label = make_label("", "Hint", wrap=True)
        btn_out = SecondaryButton("选择目录", height=30)
        btn_out.clicked.connect(self.pick_out)
        btn_open = SecondaryButton("打开目录", height=30)
        btn_open.clicked.connect(self.open_output_dir)
        row.addWidget(self.out_label, 1)
        row.addWidget(btn_out)
        row.addWidget(btn_open)
        out.body.addLayout(row)
        self.out_count = make_label("", "Mini")
        out.body.addWidget(self.out_count)
        out.body.addWidget(make_label(
            "汉化产物（资源包 / 光影包）会输出到该目录，可在汉化页直接打开。",
            "Hint", wrap=True))
        col.addWidget(out)
        col.addStretch()
        return w

    # ------------------------------------------------------------ 数据
    def _build_data(self) -> QWidget:
        w, col = self._column()

        cache = Card("翻译缓存", margins=(18, 14, 18, 14), spacing=10)
        cache.body.addWidget(make_label(
            "缓存过的译文再次汉化时直接复用，不会重复调用模型。清理后需要重新翻译。",
            "Hint", wrap=True))
        stat = QHBoxLayout()
        stat.setContentsMargins(0, 2, 0, 2)
        stat.setSpacing(34)
        c1, self.cache_count = self._metric("0", "缓存条目")
        c2, self.cache_size = self._metric("0 MB", "占用空间")
        stat.addLayout(c1)
        stat.addLayout(c2)
        stat.addStretch()
        cache.body.addLayout(stat)

        row = QHBoxLayout()
        row.setContentsMargins(0, 4, 0, 0)
        row.setSpacing(8)
        btn_clear = SecondaryButton("清理缓存", height=30)
        btn_clear.clicked.connect(self.clear_cache)
        btn_open_data = SecondaryButton("打开数据目录", height=30)
        btn_open_data.clicked.connect(self.open_data_dir)
        row.addWidget(btn_clear)
        row.addWidget(btn_open_data)
        row.addStretch()
        cache.body.addLayout(row)
        self.cache_path = make_label(_short(CACHE_FILE), "Mini")
        self.cache_path.setToolTip(CACHE_FILE)
        cache.body.addWidget(self.cache_path)
        col.addWidget(cache)

        gloss = Card("术语表", margins=(18, 14, 18, 14), spacing=10)
        gloss.body.addWidget(make_label(
            "内置术语保证常见游戏名词统一；自定义词条优先于内置。",
            "Hint", wrap=True))
        gstat = QHBoxLayout()
        gstat.setContentsMargins(0, 2, 0, 2)
        gstat.setSpacing(34)
        g1, self.gloss_count = self._metric("0", "词条总数")
        g2, self.gloss_user = self._metric("0", "自定义")
        gstat.addLayout(g1)
        gstat.addLayout(g2)
        gstat.addStretch()
        gloss.body.addLayout(gstat)
        grow = QHBoxLayout()
        grow.setContentsMargins(0, 4, 0, 0)
        grow.setSpacing(8)
        btn_gloss = SecondaryButton("打开术语表", height=30)
        btn_gloss.clicked.connect(self.open_glossary)
        grow.addWidget(btn_gloss)
        grow.addStretch()
        gloss.body.addLayout(grow)
        col.addWidget(gloss)

        about = Card("程序与配置", margins=(18, 14, 18, 14), spacing=10)
        self.app_path = make_label(_short(APP_ROOT), "Mini")
        self.app_path.setToolTip(APP_ROOT)
        about.body.addWidget(self.app_path)
        arow = QHBoxLayout()
        arow.setContentsMargins(0, 4, 0, 0)
        arow.setSpacing(8)
        btn_app = SecondaryButton("打开程序目录", height=30)
        btn_app.clicked.connect(self.open_app_dir)
        btn_cfg = SecondaryButton("打开配置文件", height=30)
        btn_cfg.clicked.connect(self.open_config_file)
        arow.addWidget(btn_app)
        arow.addWidget(btn_cfg)
        arow.addStretch()
        about.body.addLayout(arow)
        col.addWidget(about)

        col.addStretch()
        return w

    @staticmethod
    def _metric(text: str, caption: str) -> tuple[QVBoxLayout, QLabel]:
        v = QVBoxLayout()
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(1)
        val = make_label(text, "MetricValue")
        cap = make_label(caption, "MetricLabel")
        v.addWidget(val)
        v.addWidget(cap)
        return v, val

    # ------------------------------------------------------------ 数据操作
    def refresh_data_stats(self):
        cache = self.win.cache
        try:
            n = cache.count()
            size = cache.size()
        except Exception:
            n, size = 0, 0
        self.cache_count.setText(f"{n:,}")
        self.cache_size.setText(_fmt_size(size))
        g = self.win.glossary
        self.gloss_count.setText(f"{len(g.all_terms()):,}")
        self.gloss_user.setText(f"{len(g.user):,}")

    def clear_cache(self):
        cache = self.win.cache
        n = cache.count()
        size = cache.size()
        if n == 0:
            self.win.show_toast("缓存已经是空的")
            return
        if not ask(self.win, "清理翻译缓存",
                   f"将删除 {n:,} 条已缓存译文（约 {_fmt_size(size)}）。\n\n"
                   "清理后再次汉化会重新调用模型，耗时更长；\n"
                   "术语表、设置与输出文件都不受影响。",
                   confirm="清理", danger=True):
            return
        cache.clear()
        cache.save()
        self.refresh_data_stats()
        self.win.home_page.refresh()
        self.win.show_toast(f"已清理 {n:,} 条缓存", icon="E73E")

    @staticmethod
    def _open_path(path: str):
        path = os.path.normpath(path)
        try:
            os.startfile(path)
        except Exception:
            subprocess.Popen(["explorer", path])

    def open_data_dir(self):
        self._open_path(os.path.dirname(CACHE_FILE))

    def open_model_dir(self):
        model = find_model()
        self._open_path(os.path.dirname(model) if model else
                        os.path.join(APP_ROOT, "models"))

    def download_model(self):
        """手动下载/补全模型（启动时后台下载失败或想换源时）。"""
        self.win.open_model_dialog()
        self._refresh_model_info()

    def open_output_dir(self):
        out = self.win.config.get("output_dir", "output")
        os.makedirs(out, exist_ok=True)
        self._open_path(out)

    def open_app_dir(self):
        self._open_path(APP_ROOT)

    def open_config_file(self):
        self._open_path(CONFIG_FILE)

    def open_glossary(self):
        self.win.switch_page(self.win.glossary_page, self.win.tabs[2])

    # ------------------------------------------------------------ 预设 / 模型
    def _apply_preset(self, name: str):
        values = PRESETS.get(name)
        if not values:
            return
        c = self.win.config
        c.update(values)
        c.save()
        self.spin_ctx.setValue(values["context"])
        self.spin_parallel.setValue(values["parallel"])
        self.spin_batch.setValue(values["batch_size"])
        self._refresh_preset_hint()
        self.win.show_toast(f"已应用「{name}」预设，重启引擎后生效", icon="E73E")

    def _refresh_preset_hint(self, *_):
        cur = (self.spin_ctx.value(), self.spin_parallel.value(), self.spin_batch.value())
        for name, v in PRESETS.items():
            if (v["context"], v["parallel"], v["batch_size"]) == cur:
                self.preset_tip.setText(f"当前：{name}")
                return
        self.preset_tip.setText("当前：自定义")

    def _refresh_model_info(self):
        model = find_model()
        if not model:
            self.model_label.setText("未找到模型文件（models/ 目录）")
            self.model_meta.setText("")
            return
        try:
            size = os.path.getsize(model) / 2 ** 30
        except OSError:
            size = 0.0
        self.model_label.setText(os.path.basename(model))
        self.model_meta.setText(f"{size:.2f} GB · {_short(model, 64)}")
        self.model_meta.setToolTip(model)

    # ------------------------------------------------------------ 个性化交互
    def pick_custom_color(self):
        cur = self.win.config.get("theme_color", "蔚蓝")
        initial = QColor(cur if str(cur).startswith("#") else theme.accent(cur))
        color = QColorDialog.getColor(initial, self, "选择主题色")
        if color.isValid():
            self.win.config["theme_color"] = color.name()
            self.win.config.save()
            self.win.apply_theme()

    def _bg_mode(self) -> str:
        return self.combo_bg.currentData() or "gradient"

    def _on_bg_mode(self, _i):
        if self._bg_mode() == "gradient":
            self.win.config["bg_image"] = ""
            self.win.config.save()
            self.win.apply_theme()
        self.bg_path_label.setText(self.win.config.get("bg_image", "")
                                   or "未选择图片（使用主题渐变）")

    def pick_bg_image(self):
        d, _ = QFileDialog.getOpenFileName(self, "选择背景图片", "",
                                           "图片 (*.png *.jpg *.jpeg *.webp *.bmp)")
        if d:
            self.set_bg_image(d)

    def set_bg_image(self, path: str):
        c = self.win.config
        c["bg_image"] = path
        c.save()
        self.combo_bg.setCurrentIndex(1 if path else 0)
        self.bg_path_label.setText(path or "未选择图片（使用主题渐变）")
        self.win.apply_theme()

    def _on_dim_change(self, v):
        self.win.config["bg_dim"] = v
        self.win.config.save()
        self.dim_label.setText(f"{v}%")
        self.win.update()

    def _on_decor(self, checked):
        self.win.config["bg_decorations"] = checked
        self.win.config.save()
        self.win.update()

    def _on_anim_page(self, checked):
        self.win.config["anim_page"] = checked
        self.win.config.save()

    def _on_anim_cards(self, checked):
        self.win.config["anim_cards"] = checked
        self.win.config.save()

    def _on_radius(self, _i):
        self.win.config["window_radius"] = self.combo_radius.currentData()
        self.win.config.save()
        self.win.update()

    def _on_remember_toggle(self, checked):
        self.win.config["remember_window"] = checked
        if not checked:
            self.win.config["win_geom"] = ""
        self.win.config.save()

    def _on_temp_change(self, v):
        self.temp_label.setText(f"{v / 100:.2f}")
        self.win.config["temperature"] = round(v / 100, 2)
        self.win.config.save()

    def _on_glossary_toggle(self, checked):
        self.win.config["use_glossary"] = checked
        self.win.glossary.enabled = checked
        self.win.config.save()

    def pick_out(self):
        d = QFileDialog.getExistingDirectory(self, "选择输出目录",
                                             self.out_label.text())
        if d:
            self.out_label.setText(d)
            self.save_to_config()
            self._refresh_output_count()

    def _refresh_output_count(self):
        out = self.win.config.get("output_dir", "output")
        try:
            files = [f for f in os.listdir(out) if f.lower().endswith((".jar", ".zip"))]
            self.out_count.setText(f"当前目录已有 {len(files)} 个产物")
        except OSError:
            self.out_count.setText("当前目录不存在或不可读")

    # ------------------------------------------------------------ 配置同步
    def load_from_config(self):
        c = self.win.config
        self.spin_ngl.setValue(c.get("n_gpu_layers", 99))
        self.spin_parallel.setValue(c.get("parallel", 8))
        self.spin_ctx.setValue(c.get("context", 12288))
        self.spin_port.setValue(c.get("port", 17832))
        self.spin_batch.setValue(c.get("batch_size", 24))
        self.spin_batch_chars.setValue(c.get("batch_chars", 1200))
        self.spin_workers.setValue(c.get("workers", 12))
        self.slider_temp.setValue(int(round(float(c.get("temperature", 0.3)) * 100)))
        self.temp_label.setText(f"{self.slider_temp.value() / 100:.2f}")
        kv = str(c.get("kv_type", "q8_0")).lower()
        ki = self.combo_kv.findData(kv)
        self.combo_kv.setCurrentIndex(ki if ki >= 0 else 0)
        self.chk_trim.setChecked(bool(c.get("trim_ram", True)))
        self.chk_force.setChecked(c.get("force_retranslate", False))
        self.chk_replace.setChecked(c.get("replace_in_place", False))
        self.chk_glossary.setChecked(bool(c.get("use_glossary", True)))
        self.win.glossary.enabled = self.chk_glossary.isChecked()
        self.chk_open_out.setChecked(bool(c.get("open_output_after", False)))
        self.chk_remember.setChecked(bool(c.get("remember_window", True)))

        bg_img = c.get("bg_image", "")
        self.combo_bg.setCurrentIndex(1 if bg_img else 0)
        self.bg_path_label.setText(bg_img or "未选择图片（使用主题渐变）")
        self.slider_dim.setValue(int(c.get("bg_dim", 30)))
        self.dim_label.setText(f"{int(c.get('bg_dim', 30))}%")
        self.chk_decor.setChecked(c.get("bg_decorations", True))
        self.chk_page_anim.setChecked(c.get("anim_page", True))
        self.chk_card_anim.setChecked(c.get("anim_cards", True))
        ri = self.combo_radius.findData(int(c.get("window_radius", 6)))
        self.combo_radius.setCurrentIndex(ri if ri >= 0 else 2)
        fmt = c.get("lang_format", "auto")
        i = self.combo_format.findData(fmt)
        self.combo_format.setCurrentIndex(i if i >= 0 else 0)
        self.out_label.setText(os.path.abspath(c.get("output_dir", "output")))
        self._sync_theme_tip()
        self._update_mem_hint()
        self._refresh_preset_hint()
        self._refresh_model_info()
        self._refresh_output_count()
        self.refresh_data_stats()
        self.refresh_state()

    def save_to_config(self):
        c = self.win.config
        c["n_gpu_layers"] = self.spin_ngl.value()
        c["parallel"] = self.spin_parallel.value()
        c["context"] = self.spin_ctx.value()
        c["port"] = self.spin_port.value()
        c["batch_size"] = self.spin_batch.value()
        c["batch_chars"] = self.spin_batch_chars.value()
        c["workers"] = self.spin_workers.value()
        c["temperature"] = round(self.slider_temp.value() / 100, 2)
        c["force_retranslate"] = self.chk_force.isChecked()
        c["replace_in_place"] = self.chk_replace.isChecked()
        c["use_glossary"] = self.chk_glossary.isChecked()
        c["open_output_after"] = self.chk_open_out.isChecked()
        c["remember_window"] = self.chk_remember.isChecked()
        c["lang_format"] = self.combo_format.currentData() or "auto"
        c["kv_type"] = self.combo_kv.currentData() or "q8_0"
        c["trim_ram"] = self.chk_trim.isChecked()
        c["output_dir"] = self.out_label.text()
        c.save()
        self._update_mem_hint()

    def _update_mem_hint(self, *_):
        """按 模型大小 + 上下文 × KV 精度 估算显存占用（1.8B / 28 层 GQA 的实测系数）。"""
        try:
            model = find_model()
            size_gb = os.path.getsize(model) / 2 ** 30 if model else 0.0
            ctx = self.spin_ctx.value()
            kv = self.combo_kv.currentData() or "q8_0"
            per_tok_kb = 56 if kv == "q8_0" else 112      # KB / token
            kv_gb = ctx * per_tok_kb / 1024 / 1024
            total = size_gb + kv_gb
            self.mem_hint.setText(
                f"预计显存：模型 {size_gb:.2f} GB + KV 缓存 {kv_gb:.2f} GB "
                f"≈ {total:.2f} GB；内存占用会在启动后自动回收。")
        except Exception:
            pass

    def set_theme(self, name: str):
        self.win.config["theme_color"] = name
        self.win.config.save()
        self.win.apply_theme()

    def _sync_theme_tip(self):
        c = self.win.config.get("theme_color", "蔚蓝")
        if c in theme.THEMES:
            self.theme_tip.setText(f"当前主题：{c}")
        else:
            self.theme_tip.setText(f"当前主题：自定义 {c}")
        for sw in self.swatches:
            sw.set_selected(sw._name == c)

    def refresh_state(self, state: str | None = None):
        st = state or getattr(self.win, "_engine_state", "starting")
        self.state_chip.set_state(st)

    def refresh_palette(self):
        self._sync_theme_tip()
