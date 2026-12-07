"""PCL2 风格基础组件。

全部组件都自绘背景（圆角面板 + 柔和投影），不使用 QGraphicsEffect 阴影，
这样卡片透明度动画不会与投影冲突，渲染也更省。
"""
import functools
import traceback

from PySide6.QtCore import (QEasingCurve, QPointF, QRect, QRectF, Qt,
                            QTimer, QVariantAnimation, Signal)
from PySide6.QtGui import (QBrush, QColor, QFont, QFontMetrics, QIcon,
                           QPainter, QPainterPath, QPen, QPixmap,
                           QRadialGradient)
from PySide6.QtWidgets import (QDialog, QFrame, QGraphicsOpacityEffect,
                               QHBoxLayout, QLabel, QLineEdit, QProgressBar,
                               QPushButton, QSizePolicy, QVBoxLayout, QWidget)

from . import theme
from .anim import tween

# ------------------------------------------------------------------ 文本工具


def make_label(text: str = "", role: str | None = None, wrap: bool = False) -> QLabel:
    lb = QLabel(text)
    if role:
        lb.setObjectName(role)
    lb.setWordWrap(wrap)
    return lb


@functools.lru_cache(maxsize=64)
def glyph_pixmap(code: str, color: str = "#ffffff", size: int = 16) -> QPixmap:
    """用 Segoe MDL2 Assets 渲染图标（3x 超采样 + DPR，任意缩放下清晰）。"""
    s = 3
    pm = QPixmap(int(size * s), int(size * s))
    pm.fill(Qt.transparent)
    pm.setDevicePixelRatio(s)          # QPainter 会按 DPR 自动换算，无需手动 scale
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing | QPainter.TextAntialiasing)
    f = QFont("Segoe MDL2 Assets")
    f.setPixelSize(max(1, int(size * 0.84)))
    p.setFont(f)
    p.setPen(QColor(color))
    p.drawText(QRectF(0, 0, size, size), Qt.AlignCenter, chr(int(code, 16)))
    p.end()
    return pm


def glyph_icon(code: str, color: str = "#ffffff", size: int = 16) -> QIcon:
    return QIcon(glyph_pixmap(code, color, size))


def glyph_label(code: str, color: str, size: int = 16) -> QLabel:
    lb = QLabel()
    lb.setPixmap(glyph_pixmap(code, color, size))
    lb.setFixedSize(size, size)
    lb.setAlignment(Qt.AlignCenter)
    lb.setAttribute(Qt.WA_TransparentForMouseEvents, True)
    return lb


# ------------------------------------------------------------------ 悬停动画
class HoverMixin:
    """统一的悬停进度（0~1），供自绘背景做渐变高亮。"""

    HOVER_DURATION = 150

    def _init_hover(self):
        self._hover = 0.0
        self._hover_anim = None

    def _set_hover(self, target: float):
        if self._hover_anim is not None:
            try:
                self._hover_anim.stop()
                self._hover_anim.deleteLater()
            except RuntimeError:
                pass
            self._hover_anim = None
        if abs(self._hover - target) < 0.001:
            return
        self._hover_anim = tween(self, self.HOVER_DURATION, self._hover,
                                 target, QEasingCurve.OutQuad, self._on_hover)

    def _on_hover(self, v: float):
        self._hover = v
        try:
            self.update()
        except RuntimeError:
            pass

    def enterEvent(self, e):
        self._set_hover(1.0)
        super().enterEvent(e)

    def leaveEvent(self, e):
        self._set_hover(0.0)
        super().leaveEvent(e)


def rgba(color: str, alpha: int) -> QColor:
    c = QColor(color)
    c.setAlpha(max(0, min(255, alpha)))
    return c


# ------------------------------------------------------------------ 卡片
class Card(QFrame):
    """PCL2 MyCard：白色半透明 + 圆角 6 + 主题色柔和投影。"""

    PAD = theme.CARD_PAD

    def __init__(self, title: str | None = None, parent=None, *,
                 radius: int = theme.CARD_RADIUS,
                 margins=(16, 14, 16, 14), spacing=10, pad: int | None = None,
                 glow: bool = False, alpha: int = 210):
        super().__init__(parent)
        self._pad = Card.PAD if pad is None else pad
        self._radius = radius
        self._glow = glow
        self._alpha = max(0, min(255, int(alpha)))
        self._highlight = False
        self.setAttribute(Qt.WA_StyledBackground, False)
        self.setAttribute(Qt.WA_Hover, True)

        self._root = QVBoxLayout(self)
        p = self._pad
        self._root.setContentsMargins(p + margins[0], p + margins[1],
                                      p + margins[2], p + margins[3])
        self._root.setSpacing(0)

        self.title_label = None
        self.actions = None
        if title is not None:
            head = QWidget(self)
            h = QHBoxLayout(head)
            h.setContentsMargins(0, 0, 0, 0)
            h.setSpacing(8)
            self.title_label = make_label(title, "CardTitle")
            h.addWidget(self.title_label)
            h.addStretch()
            self.actions = QHBoxLayout()
            self.actions.setSpacing(6)
            h.addLayout(self.actions)
            self._root.addWidget(head)
            self._root.addSpacing(11)

        self.body = QVBoxLayout()
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(spacing)
        self._root.addLayout(self.body, 1)

    # ---- 外观 ----
    def set_highlight(self, on: bool):
        if self._highlight != on:
            self._highlight = on
            self.update()

    def panel_rect(self) -> QRectF:
        return QRectF(self.rect()).adjusted(self._pad, self._pad,
                                            -self._pad, -self._pad)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        r = self.panel_rect()
        R = self._radius
        base = theme.current().shadow

        # 柔和投影（PCL2：主色 10% 阴影）
        p.setPen(Qt.NoPen)
        pad = self._pad
        for i in range(pad, 0, -1):
            t = (i - 1) / max(1.0, pad - 1.0)
            a = int(1 + 6.0 * (1.0 - t) ** 2)
            p.setBrush(QColor(base.red(), base.green(), base.blue(), a))
            rr = r.adjusted(-i + 0.5, -i + 1.5, i - 0.5, i + 0.5)
            p.drawRoundedRect(rr, R + i, R + i)

        # 面板
        p.setBrush(QColor(255, 255, 255, self._alpha))
        p.drawRoundedRect(r, R, R)

        # 主色微光（仅强调卡片）
        if self._glow:
            path = QPainterPath()
            path.addRoundedRect(r, R, R)
            p.save()
            p.setClipPath(path)
            pal = theme.current()
            cx, cy = r.right() - r.width() * 0.18, r.top() + r.height() * 0.06
            g = QRadialGradient(QPointF(cx, cy), r.width() * 0.7)
            g.setColorAt(0.0, rgba(pal.main, 34))
            g.setColorAt(1.0, rgba(pal.main, 0))
            p.fillRect(r, QBrush(g))
            p.restore()

        # 1px 高光边
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(255, 255, 255, 160), 1))
        p.drawRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), R, R)

        # 拖放高亮
        if self._highlight:
            path = QPainterPath()
            path.addRoundedRect(r.adjusted(1, 1, -1, -1), R, R)
            p.fillPath(path, rgba(theme.current().main, 22))
            p.setPen(QPen(rgba(theme.current().main, 210), 2))
            p.drawRoundedRect(r.adjusted(1.5, 1.5, -1.5, -1.5), R - 1, R - 1)


class Divider(QFrame):
    def __init__(self, parent=None, vertical: bool = False):
        super().__init__(parent)
        self.setAttribute(Qt.WA_StyledBackground, True)
        if vertical:
            self.setProperty("class", "VLine")
            self.setFixedWidth(1)
        else:
            self.setProperty("class", "HLine")
            self.setFixedHeight(1)
        self.setStyleSheet("background: rgba(43, 53, 67, 0.08);")


class Badge(QLabel):
    """小圆角标签（计数 / 状态）。"""

    def __init__(self, text: str = "", parent=None):
        super().__init__(text, parent)
        self.setProperty("class", "Badge")
        self.setAlignment(Qt.AlignCenter)
        self.setFixedHeight(20)

    def set_text(self, text: str):
        self.setText(text)


# ------------------------------------------------------------------ 按钮
class ScaleButton(QPushButton):
    """PCL2 MyButton：按下轻微缩小（80ms），松开回弹（220ms）。"""

    PRESS_SCALE = 0.955

    def __init__(self, text="", parent=None, *, role="Secondary", height=theme.BTN_H):
        super().__init__(text, parent)
        self.setProperty("class", role)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(height)
        self.setFocusPolicy(Qt.NoFocus)
        self._geom_anim = None
        self._base: QRect | None = None

    def _anim_geom(self, factor: float, dur: int):
        base = self._base or self.geometry()
        if base.width() <= 0:
            return
        w = max(1, int(round(base.width() * factor)))
        h = max(1, int(round(base.height() * factor)))
        target = QRect(base.x() + (base.width() - w) // 2,
                       base.y() + (base.height() - h) // 2, w, h)
        if self._geom_anim is not None:
            try:
                self._geom_anim.stop()
                self._geom_anim.deleteLater()
            except RuntimeError:
                pass
        a = QVariantAnimation(self)
        a.setDuration(dur)
        a.setStartValue(self.geometry())
        a.setEndValue(target)
        a.setEasingCurve(QEasingCurve.OutCubic)
        a.valueChanged.connect(lambda v: self.setGeometry(v))
        a.finished.connect(self._on_geom_done)
        self._geom_anim = a
        a.start()

    def _on_geom_done(self):
        if self._geom_anim is not None:
            try:
                self._geom_anim.deleteLater()
            except RuntimeError:
                pass
            self._geom_anim = None

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and self.isEnabled():
            self._base = self.geometry()
            self._anim_geom(self.PRESS_SCALE, 70)
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.isEnabled():
            self._anim_geom(1.0, 220)
        super().mouseReleaseEvent(e)

    def leaveEvent(self, e):
        if self.isDown():
            self._anim_geom(1.0, 180)
            self._base = None
        super().leaveEvent(e)


class PrimaryButton(ScaleButton):
    def __init__(self, text="", parent=None, *, height=theme.BTN_H):
        super().__init__(text, parent, role="Primary", height=height)


class SecondaryButton(ScaleButton):
    def __init__(self, text="", parent=None, *, height=theme.BTN_H):
        super().__init__(text, parent, role="Secondary", height=height)


class MiniButton(QPushButton):
    """卡片头部的小文字按钮（清空 / 复制 / 导入…）。"""

    def __init__(self, text="", parent=None):
        super().__init__(text, parent)
        self.setProperty("class", "Mini")
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        self.setFixedHeight(24)


# ------------------------------------------------------------------ 图标块
class IconBadge(QWidget):
    """浅主题色圆角方块 + 主题色图标（导航 / 列表 / 入口）。"""

    def __init__(self, glyph: str, size: int = 34, parent=None,
                 *, radius: int = 8, bg_alpha: int = 0):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self._glyph = glyph
        self._radius = radius
        self._color = theme.current().main
        self._pm = glyph_pixmap(glyph, self._color, int(size * 0.5))

    def set_glyph(self, glyph: str):
        self._glyph = glyph
        self._refresh_pixmap()

    def refresh_palette(self):
        self._refresh_pixmap()

    def _refresh_pixmap(self):
        self._color = theme.current().main
        self._pm = glyph_pixmap(self._glyph, self._color, int(self.height() * 0.5))
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        pal = theme.current()
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(Qt.NoPen)
        p.setBrush(rgba(pal.main, 26))
        p.drawRoundedRect(r, self._radius, self._radius)
        p.drawPixmap(int((self.width() - self._pm.width() / self._pm.devicePixelRatio()) / 2),
                     int((self.height() - self._pm.height() / self._pm.devicePixelRatio()) / 2),
                     self._pm)


# ------------------------------------------------------------------ 导航项
class NavItem(HoverMixin, QPushButton):
    """左侧导航：图标 + 文字，选中态浅主题色底 + 主色文字 + 左侧色条。"""

    HEIGHT = 40

    def __init__(self, text: str, glyph: str, parent=None):
        super().__init__(text, parent)
        self._init_hover()
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        self.setFixedHeight(self.HEIGHT)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._glyph = glyph
        self._icons = {}
        self.setAttribute(Qt.WA_Hover, True)

    def _icon_pm(self, color: str) -> QPixmap:
        key = color
        if key not in self._icons:
            self._icons[key] = glyph_pixmap(self._glyph, color, 16)
        return self._icons[key]

    def checkStateSet(self):
        self._icons.clear()
        super().checkStateSet()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        pal = theme.current()
        checked = self.isChecked()
        r = QRectF(self.rect()).adjusted(0, 1, 0, -1)

        # 背景
        if checked:
            path = QPainterPath()
            path.addRoundedRect(r, 6, 6)
            p.fillPath(path, QColor(pal.pale))
        elif self._hover > 0.01:
            path = QPainterPath()
            path.addRoundedRect(r, 6, 6)
            p.fillPath(path, rgba("#ffffff", int(120 * self._hover)))

        # 左侧色条
        if checked:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(pal.main))
            p.drawRoundedRect(QRectF(r.left() + 0.5, r.center().y() - 8, 3,
                                    16), 1.5, 1.5)

        color = pal.main if checked else theme.TEXT_SUB
        pm = self._icon_pm(color)
        dpr = pm.devicePixelRatio()
        iw = pm.width() / dpr
        ih = pm.height() / dpr
        p.drawPixmap(QPointF(16, (self.height() - ih) / 2), pm)

        f = QFont(self.font())
        f.setPixelSize(13)
        f.setBold(checked)
        p.setFont(f)
        p.setPen(QColor(pal.main if checked else theme.TEXT))
        tr = QRectF(16 + iw + 11, 0, self.width() - iw - 40, self.height())
        p.drawText(tr, Qt.AlignVCenter | Qt.AlignLeft, self.text())


# ------------------------------------------------------------------ 入口行
class EntryRow(HoverMixin, QWidget):
    """主页入口行：图标块 + 标题/说明 + 右侧箭头，悬停高亮并右移箭头。"""

    clicked = Signal()

    HEIGHT = 62

    def __init__(self, title: str, desc: str, glyph: str, parent=None):
        super().__init__(parent)
        self._init_hover()
        self.setAttribute(Qt.WA_Hover, True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(self.HEIGHT)

        h = QHBoxLayout(self)
        h.setContentsMargins(10, 8, 12, 8)
        h.setSpacing(12)
        self.badge = IconBadge(glyph, 36)
        h.addWidget(self.badge)

        col = QVBoxLayout()
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(1)
        self.title = make_label(title)
        self.title.setStyleSheet("font-size: 13px; font-weight: 600;")
        self.desc = make_label(desc, "Hint")
        for lb in (self.title, self.desc):
            lb.setAttribute(Qt.WA_TransparentForMouseEvents, True)
            col.addWidget(lb)
        h.addLayout(col, 1)

        self.arrow = glyph_label("E76C", theme.TEXT_HINT, 12)
        self.arrow.setParent(self)
        self.arrow.setFixedSize(16, 16)
        h.addSpacing(22)
        self._arrow_shift = 0.0

    def _on_hover(self, v: float):
        super()._on_hover(v)
        self._arrow_shift = 3.0 * v
        self._layout_arrow()

    def _layout_arrow(self):
        try:
            self.arrow.move(self.width() - 13 - 16 + int(self._arrow_shift),
                            (self.height() - 16) // 2)
        except RuntimeError:
            pass

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._layout_arrow()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        r = QRectF(self.rect()).adjusted(0, 1, 0, -1)
        if self._hover > 0.01:
            path = QPainterPath()
            path.addRoundedRect(r, 6, 6)
            p.fillPath(path, rgba("#ffffff", int(150 * self._hover)))
            path2 = QPainterPath()
            path2.addRoundedRect(r.adjusted(1, 1, -1, -1), 5, 5)
            p.setPen(QPen(rgba(theme.current().main, int(40 * self._hover)), 1))
            p.setBrush(Qt.NoBrush)
            p.drawPath(path2)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(e)


# ------------------------------------------------------------------ 状态
class StatusDot(QWidget):
    """状态圆点，starting / downloading 时呼吸闪烁。"""

    COLORS = {"stopped": "#a6a6a6", "starting": "#e8a23c", "ready": "#3cb96e",
              "error": "#d04343", "downloading": "#4890f5"}

    def __init__(self, parent=None, size: int = 9):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self._state = "stopped"
        self._pulse = 0.0
        self._anim = None

    def set_state(self, state: str):
        self._state = state
        self._tick_pulse()
        self.update()

    def _tick_pulse(self):
        busy = self._state in ("starting", "downloading")
        if busy and self._anim is None:
            self._anim = QVariantAnimation(self)
            self._anim.setStartValue(0.0)
            self._anim.setEndValue(1.0)
            self._anim.setDuration(1100)
            self._anim.setLoopCount(-1)
            self._anim.setEasingCurve(QEasingCurve.InOutSine)
            self._anim.valueChanged.connect(self._on_pulse)
            self._anim.start()
        elif not busy and self._anim is not None:
            self._anim.stop()
            self._anim.deleteLater()
            self._anim = None
            self._pulse = 0.0

    def _on_pulse(self, v: float):
        self._pulse = float(v)
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        color = QColor(self.COLORS.get(self._state, "#a6a6a6"))
        d = self.width()
        if self._pulse > 0:
            halo = QColor(color)
            halo.setAlpha(int(70 * (1.0 - self._pulse)))
            p.setBrush(halo)
            p.setPen(Qt.NoPen)
            rr = (d - 1) / 2 * (1 + 1.6 * self._pulse)
            p.drawEllipse(QPointF(d / 2, d / 2), rr, rr)
        p.setBrush(color)
        p.setPen(Qt.NoPen)
        p.drawEllipse(QPointF(d / 2, d / 2), d / 2 - 0.5, d / 2 - 0.5)


class StatusChip(QWidget):
    """状态胶囊：圆点 + 文字，可用于标题栏（深色）或卡片内（浅色）。

    clickable=True 时变成可点击（用于“模型下载中”跳转下载详情）。
    """

    TEXT = {"stopped": "引擎未启动", "starting": "引擎启动中", "ready": "引擎运行中",
            "error": "引擎异常", "downloading": "下载运行时"}
    clicked = Signal()

    def __init__(self, parent=None, *, dark: bool = False, state: str = "stopped",
                 text: str | None = None, clickable: bool = False):
        super().__init__(parent)
        if not clickable:
            self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        else:
            self.setCursor(Qt.PointingHandCursor)
        self._clickable = clickable
        self._dark = dark
        self._state = state
        self._text = text or self.TEXT.get(state, state)
        self._dot = StatusDot(self, 8)
        self._dot.move(9, 7)
        self._dot.set_state(state)
        self.setFixedHeight(22)
        self._fit()

    def mouseReleaseEvent(self, e):
        if self._clickable and e.button() == Qt.LeftButton \
                and self.rect().contains(e.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(e)

    def _fit(self):
        fm = QFontMetrics(self.font())
        w = 9 + 8 + 6 + fm.horizontalAdvance(self._text) + 12
        self.setFixedWidth(max(52, w))
        self._dot.move(9, (22 - 8) // 2)

    def set_state(self, state: str, text: str | None = None):
        self._state = state
        self._text = text or self.TEXT.get(state, state)
        self._dot.set_state(state)
        self._fit()
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        pal = theme.current()
        if self._dark:
            p.setBrush(rgba("#ffffff", 44))
            p.setPen(QPen(rgba("#ffffff", 26), 1))
            p.drawRoundedRect(r, 11, 11)
            p.setPen(QColor(255, 255, 255, 235))
        else:
            p.setBrush(rgba("#ffffff", 160))
            p.setPen(QPen(rgba(pal.main, 40), 1))
            p.drawRoundedRect(r, 11, 11)
            p.setPen(QColor(theme.TEXT_SUB))
        f = QFont(self.font())
        f.setPixelSize(12)
        p.setFont(f)
        p.drawText(QRectF(30, 0, self.width() - 34, self.height()),
                   Qt.AlignVCenter | Qt.AlignLeft, self._text)


# ------------------------------------------------------------------ 页面标题
class PageHeader(QWidget):
    def __init__(self, title: str, subtitle: str = "", parent=None):
        super().__init__(parent)
        h = QHBoxLayout(self)
        h.setContentsMargins(8, 6, 8, 12)
        h.setSpacing(12)
        col = QVBoxLayout()
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(2)
        self.title = make_label(title, "PageTitle")
        self.sub = make_label(subtitle, "PageSub")
        col.addWidget(self.title)
        col.addWidget(self.sub)
        h.addLayout(col)
        h.addStretch()
        self.right = QHBoxLayout()
        self.right.setSpacing(8)
        h.addLayout(self.right)

    def set_subtitle(self, text: str):
        self.sub.setText(text)


# ------------------------------------------------------------------ 空状态
class EmptyState(QWidget):
    """拖放区空状态：虚线框 + 图标 + 两行提示。"""

    def __init__(self, title: str, subtitle: str, glyph: str = "E8E5", parent=None):
        super().__init__(parent)
        self._title = title
        self._subtitle = subtitle
        self._glyph = glyph

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        pal = theme.current()
        r = QRectF(self.rect()).adjusted(6, 6, -6, -6)
        pen = QPen(rgba(pal.main, 90), 1.4)
        pen.setStyle(Qt.DashLine)
        pen.setDashPattern([4, 4])
        p.setPen(pen)
        p.setBrush(rgba("#ffffff", 70))
        p.drawRoundedRect(r, 8, 8)

        cy = r.center().y()
        pm = glyph_pixmap(self._glyph, pal.main, 34)
        p.setOpacity(0.55)
        p.drawPixmap(QPointF(r.center().x() - 17, cy - 62), pm)
        p.setOpacity(1.0)

        f = QFont(self.font())
        f.setPixelSize(14)
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor(theme.TEXT))
        p.drawText(QRectF(r.left(), cy - 18, r.width(), 24),
                   Qt.AlignHCenter | Qt.AlignVCenter, self._title)
        f.setPixelSize(12)
        f.setBold(False)
        p.setFont(f)
        p.setPen(QColor(theme.TEXT_HINT))
        p.drawText(QRectF(r.left() + 20, cy + 8, r.width() - 40, 22),
                   Qt.AlignHCenter | Qt.AlignVCenter, self._subtitle)


# ------------------------------------------------------------------ Toast
class Toast(QWidget):
    """PCL2 Hint：左下角白色圆角提示，滑入 + 淡出。"""

    HEIGHT = 42

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self._text = ""
        self._icon = "E946"
        self._opacity = 0.0
        self._effect = None
        self._anim = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._fade_out)
        self._anim_fade = None
        self._anim_slide = None
        self._anim_out = None
        self.hide()

    # ---- 对外 ----
    def show_message(self, text: str, ms: int = 2400, *, x: int | None = None,
                     y: int | None = None, icon: str = "E946"):
        if not text:
            return
        self._text = text
        self._icon = icon
        fm = QFontMetrics(self.font())
        w = fm.horizontalAdvance(text) + 30 + 14 + 18
        self.resize(max(150, w), self.HEIGHT)
        self._place(x, y)
        self.raise_()
        self.show()
        self._animate_in()
        self._timer.start(ms)

    def _place(self, x=None, y=None):
        pw = self.parentWidget()
        if pw is None:
            return
        if x is None:
            x = getattr(self, "default_x", 24)
        if y is None:
            y = pw.height() - self.height() - 22
        self.move(int(x), int(y))

    # ---- 动画 ----
    def _animate_in(self):
        self._stop()
        eff = QGraphicsOpacityEffect(self)
        eff.setOpacity(0.0)
        self.setGraphicsEffect(eff)
        self._effect = eff
        target = self.pos()
        self.move(target.x(), target.y() + 10)
        self._anim_fade = tween(self, 180, 0.0, 1.0, QEasingCurve.OutCubic,
                                lambda v: eff.setOpacity(v))
        self._anim_slide = tween(
            self, 260, 0.0, 1.0, QEasingCurve.OutCubic,
            lambda v: self.move(target.x(), int(target.y() + 10 * (1 - v))))

    def _fade_out(self):
        self._stop()
        if self._effect is None:
            eff = QGraphicsOpacityEffect(self)
            self.setGraphicsEffect(eff)
            self._effect = eff
        self._opacity = self._effect.opacity()
        self._anim_out = tween(self, 220, self._opacity, 0.0,
                               QEasingCurve.OutQuad,
                               lambda v: self._effect.setOpacity(v))
        self._anim_out.finished.connect(self._on_faded)

    def _on_faded(self):
        self.hide()
        self.setGraphicsEffect(None)
        self._effect = None

    def _stop(self):
        self._timer.stop()
        for name in ("_anim_fade", "_anim_slide", "_anim_out"):
            a = getattr(self, name, None)
            if a is not None:
                try:
                    a.stop()
                    a.deleteLater()
                except RuntimeError:
                    pass
                setattr(self, name, None)

    # ---- 绘制 ----
    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        r = QRectF(self.rect()).adjusted(6, 6, -6, -6)
        # 投影
        p.setPen(Qt.NoPen)
        for i in range(5, 0, -1):
            a = int(3 + 5 * (1 - (i - 1) / 4))
            p.setBrush(QColor(24, 44, 78, a))
            p.drawRoundedRect(r.adjusted(-i, -i + 2, i, i + 2), 6 + i, 6 + i)
        p.setBrush(QColor(255, 255, 255, 246))
        p.setPen(QPen(rgba("#ffffff", 180), 1))
        p.drawRoundedRect(r, 6, 6)

        pal = theme.current()
        pm = glyph_pixmap(self._icon, pal.main, 16)
        p.drawPixmap(QPointF(r.left() + 12, r.center().y() - 8), pm)
        f = QFont(self.font())
        f.setPixelSize(13)
        p.setFont(f)
        p.setPen(QColor(theme.TEXT))
        p.drawText(QRectF(r.left() + 36, r.top(), r.width() - 48, r.height()),
                   Qt.AlignVCenter | Qt.AlignLeft, self._text)


# ------------------------------------------------------------------ 进度条
class SmoothProgressBar(QProgressBar):
    """数值变化时有 240ms 缓动（进度不再是跳跃的）。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setTextVisible(False)
        self.setFixedHeight(6)
        self._anim = None

    def animate_to(self, value: int, dur: int = 240):
        value = int(value)
        if not self.isVisible() or dur <= 0:
            self.setValue(value)
            return
        if value == self.value():
            return
        if self._anim is not None:
            try:
                self._anim.stop()
                self._anim.deleteLater()
            except RuntimeError:
                pass
        a = QVariantAnimation(self)
        a.setDuration(dur)
        a.setStartValue(self.value())
        a.setEndValue(value)
        a.setEasingCurve(QEasingCurve.OutCubic)
        a.valueChanged.connect(lambda v: self.setValue(int(v)))
        a.finished.connect(self._cleanup)
        self._anim = a
        a.start()

    def _cleanup(self):
        if self._anim is not None:
            self._anim.deleteLater()
            self._anim = None


# ------------------------------------------------------------------ 分段标签
class SegmentedTabs(QWidget):
    """分段切换（设置页分区）：白色滑块在浅色底槽上滑动。"""

    changed = Signal(int)

    def __init__(self, items: list[str], parent=None):
        super().__init__(parent)
        self._items = list(items)
        self._index = 0
        self._hover = -1
        self._ind = QRectF()
        self._anim = None
        self.setFixedHeight(36)
        self.setMouseTracking(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self._fit()

    def _fit(self):
        fm = QFontMetrics(self.font())
        w = 6
        self._widths = []
        for s in self._items:
            ww = fm.horizontalAdvance(s) + 40
            self._widths.append(ww)
            w += ww
        self.setFixedWidth(w)
        self._layout_indicator(animate=False)

    def _tab_rect(self, i: int) -> QRectF:
        x = 3
        for j in range(i):
            x += self._widths[j]
        return QRectF(x, 4, self._widths[i], self.height() - 8)

    def _layout_indicator(self, animate=True):
        target = self._tab_rect(self._index)
        if not animate or self._ind.isNull():
            self._ind = QRectF(target)
            self.update()
            return
        start = QRectF(self._ind)
        if self._anim is not None:
            try:
                self._anim.stop()
                self._anim.deleteLater()
            except RuntimeError:
                pass
        a = QVariantAnimation(self)
        a.setDuration(220)
        a.setStartValue(0.0)
        a.setEndValue(1.0)
        a.setEasingCurve(QEasingCurve.OutCubic)

        def _v(v):
            self._ind = QRectF(start.x() + (target.x() - start.x()) * v,
                               start.y(),
                               start.width() + (target.width() - start.width()) * v,
                               target.height())
            self.update()

        a.valueChanged.connect(lambda v: _v(float(v)))
        a.finished.connect(self._clean)
        self._anim = a
        a.start()

    def _clean(self):
        if self._anim is not None:
            self._anim.deleteLater()
            self._anim = None

    def currentIndex(self) -> int:
        return self._index

    def setCurrentIndex(self, i: int, notify: bool = False):
        if not (0 <= i < len(self._items)) or i == self._index:
            return
        self._index = i
        self._layout_indicator(animate=True)
        if notify:
            self.changed.emit(i)

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        for i in range(len(self._items)):
            if self._tab_rect(i).contains(e.position()):
                self.setCurrentIndex(i, notify=True)
                return

    def mouseMoveEvent(self, e):
        idx = -1
        for i in range(len(self._items)):
            if self._tab_rect(i).contains(e.position()):
                idx = i
                break
        if idx != self._hover:
            self._hover = idx
            self.update()

    def leaveEvent(self, e):
        self._hover = -1
        self.update()
        super().leaveEvent(e)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        pal = theme.current()
        outer = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QPen(rgba(pal.main, 26), 1))
        p.setBrush(rgba("#ffffff", 120))
        p.drawRoundedRect(outer, 8, 8)

        # 滑块
        p.setPen(Qt.NoPen)
        for i in range(4, 0, -1):
            p.setBrush(QColor(24, 44, 78, int(2 + 3 * (1 - (i - 1) / 3))))
            p.drawRoundedRect(self._ind.adjusted(-i, -i + 1, i, i + 1), 6 + i, 6 + i)
        p.setBrush(QColor(255, 255, 255, 240))
        p.drawRoundedRect(self._ind, 6, 6)

        f = QFont(self.font())
        f.setPixelSize(13)
        for i, s in enumerate(self._items):
            r = self._tab_rect(i)
            selected = i == self._index
            f.setBold(selected)
            p.setFont(f)
            if selected:
                p.setPen(QColor(pal.main))
            elif i == self._hover:
                p.setPen(QColor(theme.TEXT))
            else:
                p.setPen(QColor(theme.TEXT_SUB))
            p.drawText(r, Qt.AlignCenter, s)


# ------------------------------------------------------------------ 窗口按钮
class WindowButton(QWidget):
    """自绘窗口按钮（最小化 / 最大化 / 还原 / 关闭），线条比字体更锐利。"""

    WIDTH = 46

    def __init__(self, kind: str, parent=None):
        super().__init__(parent)
        self._kind = kind
        self._hover = False
        self._down = False
        self.setFixedSize(self.WIDTH, theme.TITLE_H)
        self.setCursor(Qt.ArrowCursor)
        self.setAttribute(Qt.WA_Hover, True)
        self.setToolTip({"min": "最小化", "max": "最大化",
                         "restore": "还原", "close": "关闭"}.get(kind, ""))

    def set_kind(self, kind: str):
        if self._kind != kind:
            self._kind = kind
            self.update()

    def enterEvent(self, e):
        self._hover = True
        self.update()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self._hover = False
        self._down = False
        self.update()
        super().leaveEvent(e)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._down = True
            self.update()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton:
            was = self._down
            self._down = False
            self.update()
            if was and self.rect().contains(e.position().toPoint()):
                w = self.window()
                if self._kind == "min":
                    w.showMinimized()
                elif self._kind == "max":
                    w.showMaximized()
                elif self._kind == "restore":
                    w.showNormal()
                elif self._kind == "close":
                    w.close()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        if self._hover:
            if self._kind == "close":
                p.fillRect(self.rect(), QColor("#d04343"))
            else:
                p.fillRect(self.rect(), rgba("#ffffff", 62 if self._down else 38))

        c = QColor(255, 255, 255, 255 if self._hover else 232)
        pen = QPen(c, 1.0)
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        cx, cy = self.width() / 2, self.height() / 2
        s = 5.0
        if self._kind == "min":
            p.drawLine(QPointF(cx - s, cy + 1.5), QPointF(cx + s, cy + 1.5))
        elif self._kind == "max":
            p.drawRect(QRectF(cx - s, cy - s + 1, s * 2, s * 2 - 1))
        elif self._kind == "restore":
            p.drawRect(QRectF(cx - s + 1, cy - s, s * 2 - 1, s * 2 - 1))
            p.drawRect(QRectF(cx - s, cy - s + 2, s * 2 - 2, s * 2 - 2))
        elif self._kind == "close":
            p.drawLine(QPointF(cx - s, cy - s + 1), QPointF(cx + s, cy + s + 1))
            p.drawLine(QPointF(cx + s, cy - s + 1), QPointF(cx - s, cy + s + 1))


# ------------------------------------------------------------------ 交互控件
class Swatch(QPushButton):
    """主题色圆形色块，选中时外圈高亮。"""

    def __init__(self, color: str, name: str, parent=None):
        super().__init__(parent)
        self._color = QColor(color)
        self._name = name
        self._selected = False
        self._hover = False
        self.setFixedSize(30, 30)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(name)
        self.setAttribute(Qt.WA_Hover, True)

    def set_selected(self, on: bool):
        if self._selected != on:
            self._selected = on
            self.update()

    def enterEvent(self, e):
        self._hover = True
        self.update()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self._hover = False
        self.update()
        super().leaveEvent(e)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        c = QRectF(self.rect()).adjusted(2.5, 2.5, -2.5, -2.5)
        if self._selected:
            p.setPen(QPen(rgba(theme.current().main, 200), 2))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(c.adjusted(-1.6, -1.6, 1.6, 1.6))
        if self._hover and not self._selected:
            p.setPen(QPen(QColor(255, 255, 255, 220), 1.5))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(c.adjusted(-1.6, -1.6, 1.6, 1.6))
        p.setPen(QPen(QColor(255, 255, 255, 210), 1.2))
        p.setBrush(self._color)
        p.drawEllipse(c)


class SearchBox(QWidget):
    """带放大镜的圆角搜索框。"""

    def __init__(self, placeholder: str = "搜索", parent=None, width: int = 200):
        super().__init__(parent)
        self.setFixedHeight(theme.INPUT_H)
        self.setFixedWidth(width)
        h = QHBoxLayout(self)
        h.setContentsMargins(10, 0, 8, 0)
        h.setSpacing(6)
        from . import icons as _icons
        ic = QLabel()
        ic.setPixmap(QPixmap(_icons.path("search")))
        ic.setFixedSize(14, 14)
        ic.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        h.addWidget(ic)
        self.line = QLineEdit()
        self.line.setObjectName("SearchInput")
        self.line.setPlaceholderText(placeholder)
        self.line.setStyleSheet(
            "QLineEdit#SearchInput { background: transparent; border: none;"
            " padding: 0; font-size: 13px; }")
        h.addWidget(self.line, 1)

    def text(self) -> str:
        return self.line.text()

    def clear(self):
        self.line.clear()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        pal = theme.current()
        p.setBrush(QColor(255, 255, 255, 205))
        focus = self.line.hasFocus()
        # 注意：QPen(颜色字符串, 宽度) 不是合法重载，必须转成 QColor
        p.setPen(QPen(QColor(pal.main) if focus else rgba(theme.TEXT, 42), 1))
        p.drawRoundedRect(r, 5, 5)


class SettingRow(QWidget):
    """设置项：左标签 + 控件 + 右侧说明，行间可选分隔线。"""

    def __init__(self, label: str, editor: QWidget, tip: str = "",
                 parent=None, *, label_width: int = 132, divider: bool = False):
        super().__init__(parent)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        row = QWidget(self)
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 12 if divider else 4, 0, 12 if divider else 4)
        h.setSpacing(12)
        lb = QLabel(label)
        lb.setFixedWidth(label_width)
        lb.setStyleSheet(f"color: {theme.TEXT};")
        h.addWidget(lb)
        editor.setFixedHeight(theme.INPUT_H)
        h.addWidget(editor)
        if tip:
            t = QLabel(tip)
            t.setObjectName("Hint")
            t.setWordWrap(True)
            h.addWidget(t, 1)
        else:
            h.addStretch(1)
        v.addWidget(row)
        if divider:
            line = QFrame(self)
            line.setFixedHeight(1)
            line.setStyleSheet("background: rgba(43, 53, 67, 0.07);")
            v.addWidget(line)


# ------------------------------------------------------------------ 确认框
class ConfirmDialog(QDialog):
    """PCL2 风格确认框：无边框白卡片 + 文案 + 取消/主按钮。"""

    def __init__(self, parent, title: str, message: str, *,
                 confirm: str = "确定", cancel: str = "取消", danger: bool = False):
        super().__init__(parent)
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setModal(True)
        self.setWindowTitle(title)
        self.setFixedWidth(460)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(10, 10, 10, 10)
        card = Card(margins=(22, 18, 22, 16), spacing=10, alpha=255)

        head = make_label(title)
        head.setStyleSheet("font-size: 15px; font-weight: 600;")
        card.body.addWidget(head)
        card.body.addWidget(make_label(message, "Hint", wrap=True))

        row = QHBoxLayout()
        row.setContentsMargins(0, 8, 0, 0)
        row.setSpacing(8)
        row.addStretch()
        btn_cancel = SecondaryButton(cancel, height=30)
        btn_ok = PrimaryButton(confirm, height=30)
        if danger:
            btn_ok.setStyleSheet(
                "QPushButton { background: #d04343; border: 1px solid #b53535;"
                " color: #ffffff; border-radius: 4px; padding: 0 16px;"
                " font-weight: 600; }"
                "QPushButton:hover { background: #dc5656; border-color: #d04343; }"
                "QPushButton:pressed { background: #b53535; }")
        btn_cancel.clicked.connect(self.reject)
        btn_ok.clicked.connect(self.accept)
        row.addWidget(btn_cancel)
        row.addWidget(btn_ok)
        card.body.addLayout(row)

        outer.addWidget(card)
        self.adjustSize()

    def showEvent(self, e):
        super().showEvent(e)
        pw = self.parentWidget()
        if pw is not None:
            center = pw.frameGeometry().center()
            self.move(center.x() - self.width() // 2,
                      center.y() - self.height() // 2)


def ask(parent, title: str, message: str, *, confirm: str = "确定",
        danger: bool = False) -> bool:
    dlg = ConfirmDialog(parent, title, message, confirm=confirm, danger=danger)
    return dlg.exec() == QDialog.Accepted


# ------------------------------------------------------------------ 自绘兜底
def guard_paint(cls):
    """给自绘控件套一层保护：paintEvent 抛异常时打印一次并让 QPainter 及时析构/end()，
    避免 Qt 刷屏 ‘QBackingStore::endPaint() called with active painter’。
    治本之道仍是修掉绘制代码里的错误，这里只是兜底。"""
    fn = cls.__dict__.get("paintEvent")
    if fn is None or getattr(fn, "_guarded", False):
        return

    @functools.wraps(fn)
    def wrapper(self, event, _fn=fn):
        try:
            _fn(self, event)
        except Exception:
            traceback.print_exc()

    wrapper._guarded = True
    cls.paintEvent = wrapper


for _cls in (Card, IconBadge, NavItem, EntryRow, StatusDot, StatusChip,
             EmptyState, Toast, SegmentedTabs, WindowButton, Swatch, SearchBox):
    guard_paint(_cls)
