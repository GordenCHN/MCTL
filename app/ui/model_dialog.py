"""模型下载对话框（无边框卡片风，与主界面一致）：显示进度、切换源、取消/重试。"""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox, QDialog, QHBoxLayout, QLabel,
                               QLineEdit, QProgressBar, QVBoxLayout)

from ..core.downloader import MODEL_SIZE, SOURCES
from . import theme
from .widgets import Card, PrimaryButton, SecondaryButton, make_label


def _fmt_size(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.1f} {unit}" if unit != "B" else f"{int(n)} B"
        n /= 1024


class ModelDownloadDialog(QDialog):
    def __init__(self, parent, center):
        super().__init__(parent)
        self.center = center
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setModal(True)
        self.setFixedWidth(540)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(10, 10, 10, 10)

        card = Card(margins=(22, 18, 22, 18), spacing=10, alpha=255)
        head = make_label("翻译模型")
        head.setStyleSheet("font-size: 16px; font-weight: 700;")
        card.body.addWidget(head)

        self.desc = make_label(
            f"本地离线翻译需要 Hy-MT3-1.8B 模型（约 {_fmt_size(MODEL_SIZE)}）。\n"
            "国内直连 HuggingFace 较慢，默认走 hf-mirror 镜像；支持断点续传与 SHA256 校验。",
            "Hint", wrap=True)
        card.body.addWidget(self.desc)

        src_row = QHBoxLayout()
        src_row.setSpacing(8)
        src_row.addWidget(make_label("下载源"))
        self.combo = QComboBox()
        self.combo.addItem("自动（镜像 → 官方）", "auto")
        for name, url in SOURCES:
            self.combo.addItem(name, url)
        self.combo.addItem("自定义 URL", "custom")
        self.combo.currentIndexChanged.connect(self._on_source_changed)
        src_row.addWidget(self.combo, 1)
        card.body.addLayout(src_row)

        self.custom = QLineEdit()
        self.custom.setPlaceholderText("粘贴直链，例如 https://hf-mirror.com/tencent/Hy-MT3-1.8B-GGUF/resolve/main/Hy-MT3-1.8B-Q8_0.gguf")
        self.custom.setVisible(False)
        card.body.addWidget(self.custom)

        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(8)
        pal = theme.current()
        self.bar.setStyleSheet(
            "QProgressBar { background: rgba(43,53,67,0.10); border: none; border-radius: 4px; }"
            f"QProgressBar::chunk {{ background: {pal.main}; border-radius: 4px; }}")
        card.body.addWidget(self.bar)

        self.status = make_label("准备就绪", "Hint")
        card.body.addWidget(self.status)

        row = QHBoxLayout()
        row.setContentsMargins(0, 8, 0, 0)
        row.setSpacing(8)
        row.addStretch()
        self.btn_close = SecondaryButton("关闭", height=30)
        self.btn_close.clicked.connect(self.accept)
        self.btn_action = PrimaryButton("开始下载", height=30)
        self.btn_action.clicked.connect(self._on_action)
        row.addWidget(self.btn_close)
        row.addWidget(self.btn_action)
        card.body.addLayout(row)

        outer.addWidget(card)
        self.adjustSize()

        self.center.state_changed.connect(self._on_state)
        self._on_state(self.center.state, self.center.pct, self.center.detail)

    # ------------------------------------------------------------ 交互
    def _on_source_changed(self, _idx):
        self.custom.setVisible(self.combo.currentData() == "custom")

    def _sources(self):
        d = self.combo.currentData()
        if d == "custom":
            url = self.custom.text().strip()
            return [("自定义", url)] if url else []
        if d == "auto":
            return list(SOURCES)
        return [(self.combo.currentText(), d)]

    def _on_action(self):
        if self.center.state == "downloading":
            self.center.cancel()
            return
        sources = self._sources()
        if not sources:
            self.status.setText("请先填写自定义下载地址")
            return
        self.center.start(sources)

    # ------------------------------------------------------------ 状态
    def _on_state(self, state: str, pct: int, detail: str):
        running = state == "downloading"
        self.combo.setEnabled(not running)
        self.custom.setEnabled(not running)
        self.bar.setValue(pct)
        if running:
            self.btn_action.setText("取消下载")
            self.status.setText(f"已下载 {pct}%   {detail}")
        elif state == "done":
            self.btn_action.setText("已就绪")
            self.btn_action.setEnabled(False)
            self.status.setText("模型已下载并校验完成，正在启动引擎…")
        elif state == "error":
            self.btn_action.setText("重试")
            self.btn_action.setEnabled(True)
            self.status.setText(f"下载失败：{detail or '未知错误'}")
        else:
            self.btn_action.setText("开始下载")
            self.btn_action.setEnabled(True)
            self.status.setText("准备就绪" if not detail else detail)

    def showEvent(self, e):
        super().showEvent(e)
        pw = self.parentWidget()
        if pw is not None:
            c = pw.frameGeometry().center()
            self.move(c.x() - self.width() // 2, c.y() - self.height() // 2)
