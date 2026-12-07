"""启动画面：PCL2 风格的圆角卡片 + Logo + 进度条 + 状态文字。

用法：
    splash = SplashScreen()
    splash.show()
    ... 创建主窗口 / 等引擎 ...
    splash.finish(main_window)
"""
import os

from PySide6.QtCore import QEasingCurve, QPoint, QPropertyAnimation, QRectF, Qt, QTimer
from PySide6.QtGui import (QColor, QFont, QLinearGradient, QPainter,
                           QPainterPath, QPixmap)
from PySide6.QtWidgets import QApplication, QWidget

from . import theme

APP_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ICON_FILE = os.path.join(APP_ROOT, "app", "assets", "icon.png")


class SplashScreen(QWidget):
    W = 400
    H = 250

    def __init__(self):
        super().__init__(None, Qt.FramelessWindowHint | Qt.Tool |
                         Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setFixedSize(self.W, self.H)

        self._status = "正在启动…"
        self._phase = 0.0
        self._closing = False
        self._fade = None
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(16)

        self._logo = QPixmap(ICON_FILE)
        if not self._logo.isNull():
            self._logo = self._logo.scaled(72, 72, Qt.KeepAspectRatio,
                                           Qt.SmoothTransformation)

        self._center()
        self.setWindowOpacity(0.0)
        self._fade_in()

    # ------------------------------------------------------------ 位置
    def _center(self):
        screen = QApplication.primaryScreen()
        if screen is None:
            return
        area = screen.availableGeometry()
        self.move(area.center() - QPoint(self.W // 2, self.H // 2 + 30))

    # ------------------------------------------------------------ 动画
    def _fade_in(self):
        anim = QPropertyAnimation(self, b"windowOpacity", self)
        anim.setDuration(200)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.OutCubic)
        anim.start()
        self._fade = anim

    def _tick(self):
        self._phase += 0.016
        self.update()

    def set_status(self, text: str):
        if text and text != self._status:
            self._status = text
            self.update()

    def on_engine_state(self, state: str):
        self.set_status({
            "starting": "正在启动推理引擎…",
            "downloading": "正在准备推理引擎…",
            "ready": "推理引擎就绪",
            "error": "引擎启动失败，可在设置中重试",
            "stopped": "引擎已停止",
        }.get(state, "正在启动…"))

    def finish(self, main_window):
        """淡出后显示主窗口。"""
        if self._closing:
            return
        self._closing = True
        self._timer.stop()
        anim = QPropertyAnimation(self, b"windowOpacity", self)
        anim.setDuration(180)
        anim.setStartValue(self.windowOpacity())
        anim.setEndValue(0.0)
        anim.setEasingCurve(QEasingCurve.InQuad)

        def done():
            # 先显示主窗口再关启动画面，避免中间出现“没有任何窗口”的空档
            main_window.show()
            main_window.raise_()
            main_window.activateWindow()
            self.close()

        anim.finished.connect(done)
        anim.start()
        self._fade = anim

    # ------------------------------------------------------------ 绘制
    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        pal = theme.current()

        card = QRectF(10, 10, self.W - 20, self.H - 20)
        path = QPainterPath()
        path.addRoundedRect(card, 12, 12)

        # 柔和投影
        for i, alpha in ((0, 10), (3, 8), (6, 5)):
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(20, 40, 70, alpha))
            p.drawRoundedRect(card.adjusted(-i, 1 - i, i, 2 + i), 12 + i, 12 + i)

        # 卡片底色（白色微透）
        p.setBrush(QColor(255, 255, 255, 248))
        p.drawPath(path)
        p.setPen(QColor(43, 53, 67, 18))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)

        # Logo
        if not self._logo.isNull():
            lx = (self.W - self._logo.width()) // 2
            p.drawPixmap(lx, 40, self._logo)

        # 标题
        p.setPen(QColor(theme.TEXT))
        f = QFont("Microsoft YaHei UI")
        f.setPixelSize(19)
        f.setBold(True)
        p.setFont(f)
        p.drawText(QRectF(0, 122, self.W, 26), Qt.AlignHCenter, "MCTL")

        # 副标题
        f2 = QFont("Microsoft YaHei UI")
        f2.setPixelSize(11)
        p.setFont(f2)
        p.setPen(QColor(theme.TEXT_HINT))
        p.drawText(QRectF(0, 148, self.W, 18), Qt.AlignHCenter,
                   "本地离线 Minecraft 汉化工具")

        # 进度条（不确定进度：一段渐变从左向右扫过）
        bar = QRectF(48, 182, self.W - 96, 4)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(43, 53, 67, 16))
        p.drawRoundedRect(bar, 2, 2)

        sweep = (self._phase % 1.5) / 1.5
        pos = -0.3 + sweep * 1.6
        seg = QRectF(bar.left() + pos * bar.width(), bar.top(),
                     bar.width() * 0.30, bar.height())
        p.save()
        clip = QPainterPath()
        clip.addRoundedRect(bar, 2, 2)
        p.setClipPath(clip)
        g = QLinearGradient(seg.left(), 0, seg.right(), 0)
        c = QColor(pal.main)
        g.setColorAt(0.0, QColor(c.red(), c.green(), c.blue(), 40))
        g.setColorAt(0.5, QColor(c.red(), c.green(), c.blue(), 220))
        g.setColorAt(1.0, QColor(c.red(), c.green(), c.blue(), 40))
        p.setBrush(g)
        p.drawRoundedRect(seg, 2, 2)
        p.restore()

        # 状态文字 / 版本
        p.setFont(f2)
        p.setPen(QColor(theme.TEXT_HINT))
        p.drawText(QRectF(card.left() + 24, 200, card.width() - 48, 18),
                   Qt.AlignLeft | Qt.AlignVCenter, self._status)
        p.drawText(QRectF(card.left() + 24, 200, card.width() - 48, 18),
                   Qt.AlignRight | Qt.AlignVCenter, "v1.0 GorDen")
