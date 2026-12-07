"""主页 —— PCL2 启动页布局：左侧大启动卡 + 右侧入口 / 关于卡片。"""
import os
import subprocess
import time

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QFontMetrics
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel,
                               QScrollArea, QSizePolicy, QVBoxLayout, QWidget)

from .. import theme
from ..widgets import (Badge, Card, Divider, EntryRow, IconBadge,
                       PrimaryButton, SecondaryButton, PageHeader, StatusChip,
                       glyph_pixmap, make_label)
from ...core.engine import find_model

ENTRY_ROWS = [
    ("模组汉化", "翻译 .jar 内的语言文件", "E8A5", "mod"),
    ("光影包汉化", "Iris / OptiFine 光影包", "E706", "shader"),
    ("资源包汉化", "补全资源包中文语言文件", "E71D", "resourcepack"),
    ("整合包汉化", "实例文件夹 / 整合包", "E838", "modpack"),
]

ABOUT_LINES = [
    "完全本地运行，不上传任何数据",
    "已翻译内容自动缓存，重跑只处理新增条目",
    "术语表可自定义，统一译名（Enderman → 末影人）",
]


class HomePage(QWidget):
    def __init__(self, window):
        super().__init__()
        self.win = window
        v = QVBoxLayout(self)
        v.setContentsMargins(12, 6, 12, 12)
        v.setSpacing(0)
        v.addWidget(PageHeader("主页",
                               "本地离线 Minecraft 汉化 · 内置腾讯混元 Hy-MT 模型"))

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)

        left = QVBoxLayout()
        left.setContentsMargins(0, 0, 0, 0)
        left.setSpacing(0)
        left.addWidget(self._build_launch(), 1)
        left.addWidget(self._build_stats())
        row.addLayout(left, 54)

        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(0)
        right.addWidget(self._build_entries(), 1)
        right.addWidget(self._build_about())
        row.addLayout(right, 46)

        body = QWidget(self)
        body.setLayout(row)

        sc = QScrollArea(self)
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.NoFrame)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sc.setWidget(body)
        v.addWidget(sc, 1)
        self.refresh()

    # ------------------------------------------------------------ 启动卡
    def _build_launch(self) -> Card:
        card = Card(glow=True, margins=(22, 20, 22, 18), spacing=0)
        b = card.body

        tag = QWidget(card)
        tl = QHBoxLayout(tag)
        tl.setContentsMargins(0, 0, 0, 0)
        tl.setSpacing(6)
        dot = QLabel(tag)
        dot.setPixmap(glyph_pixmap("E8F1", theme.current().main, 13))
        tl.addWidget(dot)
        tag_text = make_label("本地离线推理", "Mini")
        tl.addWidget(tag_text)
        tl.addStretch()
        b.addWidget(tag)
        b.addSpacing(8)

        title = QLabel("Minecraft 汉化")
        title.setStyleSheet("font-size: 26px; font-weight: 700;")
        b.addWidget(title)
        b.addSpacing(4)

        sub = make_label("内置腾讯混元 Hy-MT3-1.8B 量化模型，无需联网，随时可用。",
                         "Hint", wrap=True)
        b.addWidget(sub)

        b.addSpacing(18)

        # 最近输出（填充竖向空间，也是最有用的信息）
        recent = QWidget(card)
        rv = QVBoxLayout(recent)
        rv.setContentsMargins(0, 0, 0, 0)
        rv.setSpacing(6)
        rv.addWidget(make_label("最近输出", "Mini"))
        self.recent_list = QVBoxLayout()
        self.recent_list.setContentsMargins(0, 2, 0, 0)
        self.recent_list.setSpacing(5)
        rv.addLayout(self.recent_list)
        rv.addStretch(1)
        b.addWidget(recent, 1)

        b.addSpacing(12)
        b.addWidget(Divider(card))
        b.addSpacing(14)

        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(10)
        grid.setColumnMinimumWidth(0, 66)
        grid.setColumnStretch(1, 1)

        def add_row(r: int, name: str, widget: QWidget):
            lb = QLabel(name)
            lb.setStyleSheet("color: rgba(43,53,67,0.55); font-size: 12px;")
            grid.addWidget(lb, r, 0, Qt.AlignLeft | Qt.AlignVCenter)
            grid.addWidget(widget, r, 1)

        self.model_label = QLabel()
        self.model_label.setStyleSheet("font-size: 12.5px; color: #2b3543;")
        self.model_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        add_row(0, "翻译模型", self.model_label)

        self.state_chip = StatusChip(state="starting", clickable=True)
        self.state_chip.clicked.connect(lambda: self.win.open_model_dialog())
        chip_wrap = QWidget()
        ch = QHBoxLayout(chip_wrap)
        ch.setContentsMargins(0, 0, 0, 0)
        ch.setSpacing(0)
        ch.addWidget(self.state_chip)
        ch.addStretch()
        add_row(1, "推理引擎", chip_wrap)

        self.out_label = make_label("", "Hint")
        self.out_label.setToolTip("汉化产物默认输出目录")
        add_row(2, "输出目录", self.out_label)

        b.addLayout(grid)
        b.addSpacing(18)

        btns = QHBoxLayout()
        btns.setContentsMargins(0, 0, 0, 0)
        btns.setSpacing(10)
        start = PrimaryButton("开始汉化", height=38)
        start.setMinimumWidth(148)
        start.setCursor(Qt.PointingHandCursor)
        start.clicked.connect(lambda: self.win.goto_translate("mod"))
        out = SecondaryButton("打开输出目录", height=38)
        out.setMinimumWidth(124)
        out.clicked.connect(self.open_output)
        btns.addWidget(start)
        btns.addWidget(out)
        btns.addStretch()
        b.addLayout(btns)
        b.addSpacing(12)

        ver = make_label("MCTL v1.0 · 不上传任何数据", "Mini")
        b.addWidget(ver)
        return card

    # ------------------------------------------------------------ 数据卡
    def _build_stats(self) -> Card:
        card = Card(margins=(10, 12, 10, 12), spacing=0)
        h = QHBoxLayout()
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        self.metrics = {}
        for i, (key, text) in enumerate((("cache", "缓存译文"),
                                         ("terms", "术语词条"),
                                         ("outputs", "输出产物"))):
            col = QVBoxLayout()
            col.setContentsMargins(0, 2, 0, 2)
            col.setSpacing(2)
            val = make_label("0", "MetricValue")
            val.setAlignment(Qt.AlignHCenter)
            lb = make_label(text, "MetricLabel")
            lb.setAlignment(Qt.AlignHCenter)
            col.addWidget(val)
            col.addWidget(lb)
            h.addLayout(col, 1)
            self.metrics[key] = val
            if i < 2:
                line = QWidget(card)
                line.setFixedWidth(1)
                line.setStyleSheet("background: rgba(43,53,67,0.08);")
                h.addWidget(line)
        card.body.addLayout(h)
        card.setMinimumHeight(92)
        card.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        return card

    # ------------------------------------------------------------ 入口卡
    def _build_entries(self) -> Card:
        card = Card("汉化入口", margins=(8, 12, 8, 8), spacing=0)
        self.entries_badge = Badge("4 类文件")
        card.actions.addWidget(self.entries_badge)
        for i, (title, desc, glyph, kind) in enumerate(ENTRY_ROWS):
            row = EntryRow(title, desc, glyph, card)
            row.clicked.connect(lambda k=kind: self.win.goto_translate(k))
            card.body.addWidget(row)
        card.body.addStretch(1)
        return card

    # ------------------------------------------------------------ 关于卡
    def _build_about(self) -> Card:
        card = Card("关于 MCTL", margins=(16, 12, 16, 10), spacing=6)
        for i, text in enumerate(ABOUT_LINES):
            row = QWidget(card)
            h = QHBoxLayout(row)
            h.setContentsMargins(0, 0, 0, 0)
            h.setSpacing(8)
            dot = QLabel(row)
            dot.setPixmap(glyph_pixmap("E73E", theme.current().main, 11))
            dot.setFixedWidth(12)
            dot.setAttribute(Qt.WA_TransparentForMouseEvents, True)
            h.addWidget(dot, 0, Qt.AlignTop)
            lb = make_label(text, "Hint", wrap=True)
            h.addWidget(lb, 1)
            card.body.addWidget(row)
        card.body.addStretch(1)
        return card

    # ------------------------------------------------------------ 刷新
    def update_model_chip(self, engine_state: str | None = None):
        """推理引擎胶囊：模型下载中/缺失时优先显示模型状态，点击可打开下载详情。"""
        mc = getattr(self.win, "model_center", None)
        st = engine_state or getattr(self.win, "_engine_state", "starting")
        if mc is not None and mc.state == "downloading":
            self.state_chip.set_state("downloading", f"模型下载中 {mc.pct}%")
            self.state_chip.setToolTip("点击查看下载详情")
        elif mc is not None and mc.state == "error":
            self.state_chip.set_state("error", "模型下载失败，点击重试")
            self.state_chip.setToolTip(mc.detail or "点击重试")
        elif find_model() is None:
            self.state_chip.set_state("stopped", "缺少模型，点击下载")
            self.state_chip.setToolTip("点击下载混元翻译模型")
        else:
            self.state_chip.set_state(st)
            self.state_chip.setToolTip("")

    def refresh(self, state: str | None = None):
        model = find_model()
        name = os.path.basename(model) if model else "未找到模型文件（会自动下载）"
        self.model_label.setText(name)
        self.model_label.setToolTip(model or "")

        out = self.win.config.get("output_dir", "output")
        self.out_label.setText(os.path.basename(os.path.abspath(out)))
        self.out_label.setToolTip(os.path.abspath(out))

        self.update_model_chip(state)

        try:
            self.metrics["cache"].setText(f"{self.win.cache.count():,}")
        except Exception:
            self.metrics["cache"].setText("0")
        try:
            self.metrics["terms"].setText(f"{len(self.win.glossary.all_terms()):,}")
        except Exception:
            self.metrics["terms"].setText("0")

        files = self._list_outputs(out)          # 一次扫描同时用于统计和“最近输出”
        self.metrics["outputs"].setText(str(len(files)))
        self._refresh_recent(files)

    @staticmethod
    def _list_outputs(out: str) -> list:
        files = []
        try:
            for f in os.listdir(out):
                if f.lower().endswith((".jar", ".zip")):
                    p = os.path.join(out, f)
                    try:
                        files.append((os.path.getmtime(p), f, p))
                    except OSError:
                        continue
        except OSError:
            return []
        files.sort(reverse=True)
        return files

    def _refresh_recent(self, files: list):
        sig = tuple(f[1] for f in files[:3])
        if sig == getattr(self, "_recent_sig", None):
            return                               # 内容没变就不重建（避免每次引擎状态变化都抖一下）
        self._recent_sig = sig
        while self.recent_list.count():
            item = self.recent_list.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        if not files:
            self.recent_list.addWidget(make_label(
                "还没有输出文件 —— 导入模组或光影包后开始汉化", "Mini", wrap=True))
            return
        for mtime, fname, path in files[:3]:
            row = QWidget()
            h = QHBoxLayout(row)
            h.setContentsMargins(0, 0, 0, 0)
            h.setSpacing(7)
            ic = QLabel(row)
            ic.setPixmap(glyph_pixmap("E7C3", theme.TEXT_HINT, 12))
            ic.setFixedSize(12, 12)
            ic.setAttribute(Qt.WA_TransparentForMouseEvents, True)
            h.addWidget(ic)
            lb = QLabel(_elide(fname, 250), row)
            lb.setStyleSheet("font-size: 12px; color: #2b3543;")
            lb.setToolTip(path)
            h.addWidget(lb, 1)
            ts = QLabel(time.strftime("%m-%d %H:%M", time.localtime(mtime)), row)
            ts.setStyleSheet(f"font-size: 11px; color: {theme.TEXT_HINT};")
            h.addWidget(ts)
            self.recent_list.addWidget(row)

    def open_output(self):
        out = self.win.config.get("output_dir", "output")
        os.makedirs(out, exist_ok=True)
        subprocess.Popen(["explorer", os.path.abspath(out)])

    def refresh_palette(self):
        for b in self.findChildren(IconBadge):
            b.refresh_palette()
        self.refresh()


def _elide(text: str, width: int, px: int = 12) -> str:
    f = QFont()
    f.setPixelSize(px)
    return QFontMetrics(f).elidedText(text, Qt.ElideMiddle, width)
