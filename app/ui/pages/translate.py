"""汉化页 —— 导入区 / 任务列表 / 运行日志。"""
import os
import subprocess

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QFileDialog,
                               QHBoxLayout, QHeaderView, QLabel,
                               QPlainTextEdit, QSizePolicy, QStackedWidget,
                               QTableWidget, QTableWidgetItem, QVBoxLayout,
                               QWidget)

from .. import theme
from ..widgets import (Badge, Card, EmptyState, MiniButton, PageHeader,
                       PrimaryButton, SecondaryButton, SmoothProgressBar,
                       glyph_icon, make_label)
from ...core.pipeline import Pipeline, Task
from ...core.parsers import modpack as mp

KIND_TEXT = {"mod": "模组", "shader": "光影包", "resourcepack": "资源包",
             "instance": "整合包", "modpack_cf": "整合包 CF",
             "modpack_mr": "整合包 MR"}

STATUS_COLOR = {"完成": "#2ea36b", "失败": "#d04343", "跳过": "#c78a2b",
                "待翻译": theme.TEXT_HINT}


class RunWorker(QThread):
    sig_log = Signal(str)
    sig_task = Signal(object)
    sig_done = Signal(list)

    def __init__(self, pipeline: Pipeline, tasks: list, parent=None):
        super().__init__(parent)
        self.pipeline = pipeline
        self.tasks = tasks

    def run(self):
        try:
            outputs = self.pipeline.run(
                self.tasks,
                log=lambda s: self.sig_log.emit(s),
                task_cb=lambda t: self.sig_task.emit(t))
        except Exception as e:
            self.sig_log.emit(f"[错误] {e}")
            outputs = []
            # 出错时把没跑完的任务标成失败，避免界面上一直停在“翻译中/已展开”
            for t in self.tasks:
                if t.status in ("待翻译", "解析中", "翻译中", "已展开"):
                    t.status = "失败"
                    t.message = "出错，详见日志"
                    t.eta = ""
                    self.sig_task.emit(t)
        self.sig_done.emit(outputs)


class TranslatePage(QWidget):
    def __init__(self, window):
        super().__init__()
        self.win = window
        self.tasks: list[Task] = []
        self.worker: RunWorker | None = None
        self._import_icons = []
        self.setAcceptDrops(True)

        v = QVBoxLayout(self)
        v.setContentsMargins(12, 6, 12, 12)
        v.setSpacing(0)
        self.header = PageHeader(
            "汉化", "导入模组 / 光影包 / 资源包 / 整合包，本地离线翻译")
        self._idle_subtitle = self.header.sub.text()
        v.addWidget(self.header)
        v.addWidget(self._build_toolbar())
        v.addWidget(self._build_tasks(), 1)
        v.addWidget(self._build_log())

    # ------------------------------------------------------------ 工具栏
    def _build_toolbar(self) -> Card:
        card = Card(margins=(12, 8, 12, 8), spacing=0)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)

        tip = make_label("导入", "Mini")
        row.addWidget(tip)
        row.addSpacing(2)

        specs = [("模组", "E8A5", "mod", "选择 .jar 模组文件"),
                 ("光影包", "E706", "shader", "选择光影包 .zip"),
                 ("资源包", "E71D", "resourcepack", "选择资源包 .zip"),
                 ("整合包", "E838", "pack", "选择整合包 / 实例文件夹")]
        for text, glyph, kind, tip_text in specs:
            b = SecondaryButton(text, height=30)
            b.setToolTip(tip_text)
            b.setMinimumWidth(78)
            b.setIcon(glyph_icon(glyph, theme.current().main, 12))
            self._import_icons.append((b, glyph))
            if kind == "pack":
                b.clicked.connect(self.pick_dir)
            else:
                b.clicked.connect(lambda _=False, k=kind: self.pick_file(k))
            row.addWidget(b)

        row.addStretch()

        self.btn_cancel = SecondaryButton("取消", height=30)
        self.btn_cancel.setMinimumWidth(60)
        self.btn_cancel.setEnabled(False)
        self.btn_open_out = SecondaryButton("打开输出", height=30)
        self.btn_open_out.setMinimumWidth(84)
        self.btn_start = PrimaryButton("开始翻译", height=30)
        self.btn_start.setMinimumWidth(92)

        row.addWidget(self.btn_cancel)
        row.addWidget(self.btn_open_out)
        row.addWidget(self.btn_start)
        card.body.addLayout(row)

        self.btn_cancel.clicked.connect(self.cancel)
        self.btn_open_out.clicked.connect(self.open_output)
        self.btn_start.clicked.connect(self.start)
        return card

    # ------------------------------------------------------------ 任务区
    def _build_tasks(self) -> Card:
        card = Card(margins=(14, 12, 14, 10), spacing=8)
        head = QWidget(card)
        h = QHBoxLayout(head)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(8)

        h.addWidget(make_label("任务列表", "SectionTitle"))
        self.task_badge = Badge("0 个")
        h.addWidget(self.task_badge)
        h.addSpacing(4)
        h.addStretch()

        self.sum_label = make_label("", "Mini")
        h.addWidget(self.sum_label)
        self.sum_bar = SmoothProgressBar(head)
        self.sum_bar.setFixedWidth(132)
        self.sum_bar.setValue(0)
        h.addWidget(self.sum_bar)
        h.addSpacing(6)
        self.btn_clear = MiniButton("清空")
        h.addWidget(self.btn_clear)
        card.body.addWidget(head)

        self.table = self._make_table()
        self.empty = EmptyState("拖放文件到此处",
                                "支持 .jar / .zip / 整合包文件夹，也可用上方按钮导入",
                                "E8E5", card)
        self.task_stack = QStackedWidget(card)
        self.task_stack.addWidget(self.empty)
        self.task_stack.addWidget(self.table)
        card.body.addWidget(self.task_stack, 1)
        self.task_card = card

        self.btn_clear.clicked.connect(self.clear_all)
        return card

    def _make_table(self) -> QTableWidget:
        t = QTableWidget(0, 5)
        t.setHorizontalHeaderLabels(["文件", "类型", "状态", "进度", "输出"])
        hh = t.horizontalHeader()
        hh.setHighlightSections(False)
        hh.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        hh.setFixedHeight(34)
        hh.setSectionResizeMode(0, QHeaderView.Stretch)
        # 进度列加宽，用于同时显示百分比 + 预计剩余时间
        for col, w in ((1, 88), (2, 118), (3, 198), (4, 128)):
            hh.setSectionResizeMode(col, QHeaderView.Fixed)
            t.setColumnWidth(col, w)
        t.verticalHeader().setVisible(False)
        t.verticalHeader().setDefaultSectionSize(theme.ROW_H)
        t.setShowGrid(False)
        t.setWordWrap(False)
        t.setAlternatingRowColors(True)
        t.setSelectionBehavior(QAbstractItemView.SelectRows)
        t.setSelectionMode(QAbstractItemView.SingleSelection)
        t.setEditTriggers(QAbstractItemView.NoEditTriggers)
        t.setFocusPolicy(Qt.NoFocus)
        t.setMouseTracking(True)
        t.setFrameShape(QTableWidget.NoFrame)
        t.verticalHeader().setSectionResizeMode(QHeaderView.Fixed)
        return t

    # ------------------------------------------------------------ 日志区
    def _build_log(self) -> Card:
        card = Card(margins=(14, 12, 14, 12), spacing=8)
        head = QWidget(card)
        h = QHBoxLayout(head)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(6)
        h.addWidget(make_label("运行日志", "SectionTitle"))
        h.addStretch()
        self.btn_copy_log = MiniButton("复制")
        self.btn_log_clear = MiniButton("清空")
        h.addWidget(self.btn_copy_log)
        h.addWidget(self.btn_log_clear)
        card.body.addWidget(head)

        self.log_box = QPlainTextEdit(card)
        self.log_box.setObjectName("LogBox")
        self.log_box.setReadOnly(True)
        self.log_box.setMaximumBlockCount(1200)   # 只保留最近 1200 行，长时间翻译不会越吃越多
        self.log_box.setPlaceholderText("引擎与翻译日志会显示在这里…")
        self.log_box.setFixedHeight(112)
        card.body.addWidget(self.log_box)

        self.btn_copy_log.clicked.connect(self._copy_log)
        self.btn_log_clear.clicked.connect(self.log_box.clear)
        return card

    # ------------------------------------------------------------ 导入
    def pick_file(self, want: str):
        filt = "模组文件 (*.jar)" if want == "mod" else "压缩包 (*.zip)"
        paths, _ = QFileDialog.getOpenFileNames(self, "选择文件", "", filt)
        for p in paths:
            self.add_path(p)

    def pick_dir(self):
        d = QFileDialog.getExistingDirectory(self, "选择整合包 / 实例文件夹")
        if d:
            self.add_path(d)

    def add_path(self, path: str) -> bool:
        if self.worker and self.worker.isRunning():
            self.win.show_toast("翻译进行中，请等待完成或取消")
            return False
        kind = mp.classify_path(path)
        if kind == "unknown":
            self.win.show_toast(f"无法识别的文件：{os.path.basename(path)}")
            return False
        task = Task(path, kind)
        if kind in ("instance", "modpack_cf", "modpack_mr"):
            scan = (mp.scan_instance(path) if kind == "instance"
                    else mp.scan_curseforge_zip(path) if kind == "modpack_cf"
                    else mp.scan_modrinth_mrpack(path))
            if not scan:
                self.win.show_toast("整合包内容无法识别")
                return False
            task.payload_scan = scan
            total = len(scan.mod_jars) + len(scan.resourcepacks) + len(scan.shaderpacks)
            task.message = f"内含 {total} 个可处理文件"
        self.tasks.append(task)
        self.log(f"[导入] {task.name} ({KIND_TEXT.get(kind, kind)})")
        self.refresh_table()
        return True

    def clear_all(self):
        if self.worker and self.worker.isRunning():
            self.win.show_toast("翻译进行中，无法清空")
            return
        self.tasks.clear()
        self.refresh_table()

    # ------------------------------------------------------------ 表格
    @staticmethod
    def _cell(table, r: int, c: int) -> QTableWidgetItem:
        """复用已有单元格，避免每次刷新都重建 item（任务多时刷新更省）"""
        item = table.item(r, c)
        if item is None:
            item = QTableWidgetItem()
            table.setItem(r, c, item)
        return item

    @staticmethod
    def _set_cell(table, r: int, c: int, text: str, color=None,
                  align=None, tip: str = ""):
        item = TranslatePage._cell(table, r, c)
        if item.text() != text:
            item.setText(text)
        if color is not None and item.foreground().color() != QColor(color):
            item.setForeground(QColor(color))
        if align is not None:
            item.setTextAlignment(align)
        if item.toolTip() != tip:
            item.setToolTip(tip)
        return item

    def refresh_table(self):
        pal = theme.current()
        n = len(self.tasks)
        if self.table.rowCount() != n:
            self.table.setRowCount(n)
        for r, t in enumerate(self.tasks):
            tip = f"{t.path}\n条目数：{t.entries}" if t.entries else t.path
            self._set_cell(self.table, r, 0, t.name, tip=tip)
            self._set_cell(self.table, r, 1, KIND_TEXT.get(t.kind, t.kind),
                           color=theme.TEXT_SUB)

            if t.status == "翻译中":
                status = t.message or f"翻译中 {int(t.progress * 100)}%"
                color = pal.main
            else:
                status = t.status or "待翻译"
                color = STATUS_COLOR.get(status, theme.TEXT_SUB)
            self._set_cell(self.table, r, 2, status, color=color)

            w = self.table.cellWidget(r, 3)
            if w is None:
                w = self._make_progress_widget()
                self.table.setCellWidget(r, 3, w)
            pct = int(max(0.0, min(1.0, t.progress)) * 100)
            w._bar.animate_to(pct)
            # 进度处同时显示百分比 + 预计剩余时间（翻译中实时刷新）
            w._label.setText(f"{pct}% · {t.eta}" if t.eta and t.status == "翻译中"
                             else f"{pct}%")

            self._set_cell(self.table, r, 4,
                           os.path.basename(t.output) if t.output else "",
                           color=pal.main if t.output else None,
                           tip=t.output)
        self.task_stack.setCurrentIndex(1 if self.tasks else 0)
        self.task_badge.set_text(f"{len(self.tasks)} 个")
        if self.tasks:
            avg = sum(max(0.0, min(1.0, t.progress)) for t in self.tasks) / len(self.tasks)
            self.sum_bar.animate_to(int(avg * 100))
            done = sum(1 for t in self.tasks if t.status == "完成")
            eta = next((t.eta for t in self.tasks
                        if t.status == "翻译中" and t.eta), "")
            extra = f" · 剩余约 {eta}" if eta else ""
            self.sum_label.setText(f"总进度 {int(avg * 100)}%{extra} · 完成 {done}")
        else:
            self.sum_bar.setValue(0)
            self.sum_label.setText("")

    def _make_progress_widget(self) -> QWidget:
        w = QWidget(self.table)
        h = QHBoxLayout(w)
        h.setContentsMargins(10, 0, 10, 0)
        h.setSpacing(8)
        bar = SmoothProgressBar(w)
        bar.setValue(0)
        bar.setMinimumWidth(36)
        # 允许进度条被压缩，保证右侧「百分比 · 剩余时间」不被挤出单元格
        bar.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        h.addWidget(bar, 1)
        lb = QLabel("0%", w)
        lb.setStyleSheet("font-size: 11px; color: rgba(43,53,67,0.55);")
        lb.setFixedWidth(84)
        lb.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        h.addWidget(lb)
        w._bar = bar
        w._label = lb
        return w

    # ------------------------------------------------------------ 执行
    def start(self):
        if self.worker and self.worker.isRunning():
            self.win.show_toast("已有任务在进行中")
            return
        if not self.tasks:
            self.win.show_toast("请先导入要汉化的文件")
            return
        if self.win.engine.state() != "ready":
            self.win.show_toast("推理引擎未就绪，请等待启动完成")
            return
        for t in self.tasks:
            t.status = "待翻译"
            t.progress = 0.0
            t.output = ""
            t.message = ""
        self.refresh_table()
        self.pipeline = Pipeline(self.win.engine, dict(self.win.config),
                                 self.win.cache, self.win.glossary)
        self.worker = RunWorker(self.pipeline, list(self.tasks))
        self.worker.sig_log.connect(self.log)
        self.worker.sig_task.connect(self._on_task)
        self.worker.sig_done.connect(self._on_done)
        self.worker.start()
        self.btn_start.setEnabled(False)
        self.btn_cancel.setEnabled(True)
        self._set_busy(True)

    def cancel(self):
        if self.worker and self.worker.isRunning():
            self.pipeline.cancel()
            self.log("[取消] 正在停止…")
            self.btn_cancel.setEnabled(False)

    def _set_busy(self, busy: bool):
        self.header.set_subtitle("正在翻译…" if busy else self._idle_subtitle)

    def _on_task(self, task: object):
        self.refresh_table()

    def _on_done(self, outputs: list):
        self.btn_start.setEnabled(True)
        self.btn_cancel.setEnabled(False)
        self._set_busy(False)
        self.refresh_table()
        n = len(outputs)
        secs = getattr(self.pipeline, "elapsed", 0.0) or 0.0
        if n:
            self.win.show_toast(f"完成！输出 {n} 个文件 · 总用时 {secs:.1f} s", 3200)
            if self.win.config.get("open_output_after", False):
                self.open_output()
        else:
            self.win.show_toast("没有产生输出")
        self.win.home_page.refresh()

    def open_output(self):
        out = self.win.config.get("output_dir", "output")
        os.makedirs(out, exist_ok=True)
        subprocess.Popen(["explorer", os.path.abspath(out)])

    def log(self, text: str):
        sb = self.log_box.verticalScrollBar()
        # 停在底部时自动跟随最新日志；用户往上翻看历史时不要抢滚动
        follow = sb.value() >= sb.maximum() - 4
        self.log_box.appendPlainText(text)
        if follow:
            sb.setValue(sb.maximum())

    def _copy_log(self):
        QApplication.clipboard().setText(self.log_box.toPlainText())
        self.win.show_toast("日志已复制到剪贴板")

    # ------------------------------------------------------------ 拖放
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
            self.task_card.set_highlight(True)

    def dragLeaveEvent(self, e):
        self.task_card.set_highlight(False)
        super().dragLeaveEvent(e)

    def dropEvent(self, e):
        self.task_card.set_highlight(False)
        for url in e.mimeData().urls():
            p = url.toLocalFile()
            if p:
                self.add_path(p)

    # ------------------------------------------------------------ 主题
    def refresh_palette(self):
        pal = theme.current()
        for btn, glyph in self._import_icons:
            btn.setIcon(glyph_icon(glyph, pal.main, 12))
        self.refresh_table()
