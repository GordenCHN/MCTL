"""术语表页 —— 搜索 / 新增 / 删除 / 导入导出，词条即改即生效。"""
import json

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QAbstractItemView, QFileDialog, QHBoxLayout,
                               QHeaderView, QLineEdit, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)

from .. import theme
from ..widgets import (Badge, Card, MiniButton, PageHeader, PrimaryButton,
                       SecondaryButton, SearchBox, make_label)


class GlossaryPage(QWidget):
    def __init__(self, window):
        super().__init__()
        self.win = window
        v = QVBoxLayout(self)
        v.setContentsMargins(12, 6, 12, 12)
        v.setSpacing(0)

        self.header = PageHeader("术语表", "自定义译名会强制覆盖模型输出，保证专有名词统一")
        self.count_badge = Badge("0 条")
        v.addWidget(self.header)
        self.header.right.addWidget(self.count_badge)

        card = Card("词条", margins=(14, 12, 14, 12), spacing=10)

        self.search = SearchBox("搜索术语 / 译名", card, width=210)
        card.actions.addWidget(self.search)
        btn_import = MiniButton("导入", card)
        btn_export = MiniButton("导出", card)
        card.actions.addWidget(btn_import)
        card.actions.addWidget(btn_export)

        # 新增行
        add = QWidget(card)
        ah = QHBoxLayout(add)
        ah.setContentsMargins(0, 0, 0, 0)
        ah.setSpacing(8)
        self.in_term = QLineEdit(add)
        self.in_term.setPlaceholderText("术语（英文原文）")
        self.in_term.setMinimumWidth(170)
        self.in_zh = QLineEdit(add)
        self.in_zh.setPlaceholderText("译名（中文）")
        self.in_zh.setMinimumWidth(170)
        btn_add = PrimaryButton("添加 / 更新", height=32)
        btn_del = SecondaryButton("删除选中", height=32)
        ah.addWidget(self.in_term, 1)
        ah.addWidget(self.in_zh, 1)
        ah.addWidget(btn_add)
        ah.addWidget(btn_del)
        hint = make_label("双击表格行可载入修改", "Mini")
        ah.addWidget(hint)
        card.body.addWidget(add)

        self.table = self._make_table(card)
        card.body.addWidget(self.table, 1)
        v.addWidget(card, 1)

        btn_add.clicked.connect(self.add_term)
        btn_del.clicked.connect(self.del_selected)
        btn_export.clicked.connect(self.export_terms)
        btn_import.clicked.connect(self.import_terms)
        self.search.line.textChanged.connect(self.refresh)
        self.table.cellDoubleClicked.connect(self._load_row)
        self.refresh()

    def _make_table(self, parent) -> QTableWidget:
        t = QTableWidget(0, 3, parent)
        t.setHorizontalHeaderLabels(["术语", "译名", "来源"])
        hh = t.horizontalHeader()
        hh.setHighlightSections(False)
        hh.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        hh.setFixedHeight(34)
        hh.setSectionResizeMode(0, QHeaderView.Stretch)
        hh.setSectionResizeMode(1, QHeaderView.Stretch)
        hh.setSectionResizeMode(2, QHeaderView.Fixed)
        t.setColumnWidth(2, 110)
        t.verticalHeader().setVisible(False)
        t.verticalHeader().setDefaultSectionSize(36)
        t.setShowGrid(False)
        t.setAlternatingRowColors(True)
        t.setSelectionBehavior(QAbstractItemView.SelectRows)
        t.setSelectionMode(QAbstractItemView.SingleSelection)
        t.setEditTriggers(QAbstractItemView.NoEditTriggers)
        t.setFocusPolicy(Qt.NoFocus)
        t.setMouseTracking(True)
        t.setFrameShape(QTableWidget.NoFrame)
        return t

    # ------------------------------------------------------------ 数据
    def refresh(self):
        g = self.win.glossary
        kw = self.search.text().strip().lower()
        all_terms = g.all_terms()
        rows = []
        for term, zh in sorted(all_terms.items(), key=lambda x: x[0].lower()):
            src = "内置" if term in g.builtin and term not in g.user else "自定义"
            if kw and kw not in term.lower() and kw not in zh.lower():
                continue
            rows.append((term, zh, src))

        self.table.setRowCount(len(rows))
        for r, (term, zh, src) in enumerate(rows):
            self.table.setItem(r, 0, QTableWidgetItem(term))
            self.table.setItem(r, 1, QTableWidgetItem(zh))
            item = QTableWidgetItem(src)
            item.setTextAlignment(Qt.AlignCenter)
            item.setForeground(QColor(theme.current().main if src == "自定义"
                                      else theme.TEXT_HINT))
            self.table.setItem(r, 2, item)
        self.count_badge.set_text(f"{len(all_terms)} 条")
        self.header.set_subtitle(
            f"自定义译名会强制覆盖模型输出 · 当前 {len(all_terms)} 条词条"
            if not kw else f"筛选出 {len(rows)} 条")

    def _load_row(self, row: int, _col: int):
        t = self.table.item(row, 0)
        z = self.table.item(row, 1)
        if t and z:
            self.in_term.setText(t.text())
            self.in_zh.setText(z.text())
            self.in_zh.setFocus()
            self.in_zh.selectAll()

    # ------------------------------------------------------------ 操作
    def add_term(self):
        term = self.in_term.text().strip()
        zh = self.in_zh.text().strip()
        if not term or not zh:
            self.win.show_toast("请填写术语和译名")
            return
        self.win.glossary.set_user(term, zh)
        self.in_term.clear()
        self.in_zh.clear()
        self.refresh()
        self.win.show_toast(f"已更新「{term} → {zh}」", icon="E73E")

    def del_selected(self):
        rows = {i.row() for i in self.table.selectedIndexes()}
        if not rows:
            self.win.show_toast("请先选择要删除的词条")
            return
        for r in rows:
            item = self.table.item(r, 0)
            if item:
                self.win.glossary.set_user(item.text(), "")
        self.refresh()

    def export_terms(self):
        path, _ = QFileDialog.getSaveFileName(self, "导出词条", "glossary.json",
                                              "JSON (*.json)")
        if path:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(self.win.glossary.all_terms(), f,
                          ensure_ascii=False, indent=2)
            self.win.show_toast("词条已导出", icon="E73E")

    def import_terms(self):
        path, _ = QFileDialog.getOpenFileName(self, "导入词条", "", "JSON (*.json)")
        if not path:
            return
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                n = self.win.glossary.set_user_many(data)
                self.refresh()
                self.win.show_toast(f"已导入 {n} 条词条", icon="E73E")
        except Exception as e:
            self.win.show_toast(f"导入失败: {e}")

    def refresh_palette(self):
        self.refresh()
