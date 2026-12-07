"""主窗口 —— PCL2 布局：

- 46px 主题色渐变标题栏：白色 Logo / 名称 / 引擎状态胶囊 / 自绘窗口按钮
- 左侧 186px 白色导航栏（图标 + 文字，选中态浅主题色 + 左侧色条）
- 内容区对角渐变背景 + 装饰圆点，卡片浮于其上
- 切页：旧页快照淡出 + 新页侧向滑入，新页卡片逐张错落淡入
- 无边框圆角窗口：拖拽、双击最大化、四边/四角缩放
"""
import os

from PySide6.QtCore import (QEvent, QEasingCurve, QPoint, QPointF, QRect, QRectF,
                            Qt, QThread, QTimer)
from PySide6.QtGui import (QColor, QFont, QIcon, QImage, QLinearGradient,
                           QPainter, QPainterPath, QPixmap, QRadialGradient)
from PySide6.QtWidgets import (QApplication, QHBoxLayout, QLabel, QStyleFactory,
                               QVBoxLayout, QWidget)

from . import theme
from .anim import AnimatedStack, tween
from .theme import NAV_W, TEXT_HINT, TITLE_H
from .widgets import (NavItem, StatusChip, Toast, WindowButton, guard_paint)
from .pages.home import HomePage
from .pages.translate import TranslatePage
from .pages.glossary import GlossaryPage
from .pages.settings import SettingsPage

RESIZE_MARGIN = 5

APP_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ICON_FILE = os.path.join(APP_ROOT, "app", "assets", "mctl.ico")

PAGES = [
    ("主页", "E80F"),
    ("汉化", "E774"),
    ("术语表", "E82D"),
    ("设置", "E713"),
]

STATE_TEXT = {"ready": "引擎运行中", "starting": "引擎启动中…",
              "downloading": "下载运行时…", "error": "引擎异常",
              "stopped": "引擎已停止"}


class EngineStarter(QThread):
    def __init__(self, engine, parent=None):
        super().__init__(parent)
        self.engine = engine

    def run(self):
        self.engine.start()


class MainWindow(QWidget):
    def __init__(self):
        super().__init__()
        from ..core.cache import TranslationCache
        from ..core.config import Config
        from ..core.engine import Engine
        from ..core.glossary import Glossary
        from ..core.model_center import ModelCenter

        self.config = Config()
        self.cache = TranslationCache()
        self.glossary = Glossary()
        self.glossary.enabled = bool(self.config.get("use_glossary", True))
        self.engine = Engine(self.config)
        self.model_center = ModelCenter(self)
        self._engine_state = "starting"
        self._theme_name = self.config.get("theme_color", "蔚蓝")
        theme.set_current(self._theme_name)
        self._bg_pix = None
        self._bg_scaled = None
        self._bg_scaled_size = (0, 0)

        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Window)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setMouseTracking(True)
        self._pending_move = None
        self.setMinimumSize(920, 600)
        self.resize(1040, 660)
        self._restore_geometry()

        self._setup_app_style()

        self._build_ui()
        self.apply_theme()

        self.engine.state_changed.connect(self._on_engine_state)
        self.engine.log_line.connect(self._on_engine_log)
        self.engine.download_progress.connect(self._on_dl_progress)

        self.model_center.state_changed.connect(self._on_model_state)
        self.model_center.finished.connect(self._on_model_done)

        self._starter = EngineStarter(self.engine, self)
        self._starter.start()

        # 没有模型时：后台自动下载（不弹窗），主页胶囊显示进度，点击查看详情
        if not self.model_center.has_model():
            QTimer.singleShot(600, self.model_center.start)

        icon_file = ICON_FILE
        if os.path.exists(icon_file):
            self.setWindowIcon(QIcon(icon_file))

        QApplication.instance().installEventFilter(self)

    # ------------------------------------------------------------------ 基础
    def _setup_app_style(self):
        app = QApplication.instance()
        if app is None:
            return
        app.setStyle(QStyleFactory.create("Fusion"))
        f = QFont("Microsoft YaHei UI")
        f.setPixelSize(13)
        app.setFont(f)

    def _build_ui(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # ---- 标题栏 ----
        bar = QWidget(self)
        bar.setFixedHeight(TITLE_H)
        bar.setMouseTracking(True)
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(14, 0, 2, 0)
        bl.setSpacing(0)

        self.logo = QLabel(bar)
        self.logo.setFixedSize(24, 24)
        self.logo.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        if os.path.exists(ICON_FILE):
            self._logo_pm = QPixmap(ICON_FILE).scaled(
                24, 24, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            self.logo.setPixmap(self._logo_pm)
        bl.addWidget(self.logo)
        bl.addSpacing(9)

        name = QLabel("MCTL", bar)
        name.setStyleSheet("color: white; font-size: 15px; font-weight: 700;")
        name.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        bl.addWidget(name)
        bl.addSpacing(7)

        ver = QLabel("v1.0", bar)
        ver.setStyleSheet("color: rgba(255,255,255,150); font-size: 11px;")
        ver.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        bl.addWidget(ver)

        bl.addStretch()

        self.engine_chip = StatusChip(bar, dark=True, state="starting")
        bl.addWidget(self.engine_chip)
        bl.addSpacing(8)

        self.btn_min = WindowButton("min", bar)
        self.btn_max = WindowButton("max", bar)
        self.btn_close = WindowButton("close", bar)
        bl.addWidget(self.btn_min)
        bl.addWidget(self.btn_max)
        bl.addWidget(self.btn_close)
        outer.addWidget(bar)
        self.title_bar = bar

        # ---- 主体：左侧导航 + 内容 ----
        body = QWidget(self)
        bh = QHBoxLayout(body)
        bh.setContentsMargins(0, 0, 0, 0)
        bh.setSpacing(0)

        self.nav = QWidget(body)
        self.nav.setFixedWidth(NAV_W)
        self.nav.setMouseTracking(True)
        nl = QVBoxLayout(self.nav)
        nl.setContentsMargins(10, 10, 10, 12)
        nl.setSpacing(4)

        self.stack = AnimatedStack(body)

        self.home_page = HomePage(self)
        self.translate_page = TranslatePage(self)
        self.glossary_page = GlossaryPage(self)
        self.settings_page = SettingsPage(self)
        pages = [self.home_page, self.translate_page,
                 self.glossary_page, self.settings_page]

        self.tabs = []
        for (text, glyph), page in zip(PAGES, pages):
            item = NavItem(text, glyph, self.nav)
            item.clicked.connect(lambda _=False, p=page, t=item: self.switch_page(p, t))
            nl.addWidget(item)
            self.tabs.append(item)
            self.stack.addWidget(page)

        nl.addStretch()
        foot = QLabel("本地离线 · 混元模型", self.nav)
        foot.setStyleSheet(f"color: {TEXT_HINT}; font-size: 11px;")
        nl.addWidget(foot)
        foot2 = QLabel("MCTL v1.0 GorDen", self.nav)
        foot2.setStyleSheet("color: rgba(43,53,67,0.55); font-size: 11px;")
        nl.addWidget(foot2)

        bh.addWidget(self.nav)
        bh.addWidget(self.stack, 1)
        outer.addWidget(body, 1)

        self.toast = Toast(self)
        self.toast.default_x = NAV_W + 22

        self._sync_max_button()
        self.switch_page(self.home_page, self.tabs[0], animate=False)

    # ------------------------------------------------------------------ 切页
    def switch_page(self, page, tab=None, animate=True):
        current = self.stack.currentWidget()
        if page is current:
            if page is self.home_page:
                self.home_page.refresh()   # 再点一次“主页”= 手动刷新
            return
        forward = True
        if current is not None:
            forward = self.stack.indexOf(page) >= self.stack.indexOf(current)
        if tab is None:
            idx = self.stack.indexOf(page)
            tab = self.tabs[idx] if 0 <= idx < len(self.tabs) else None
        self.stack.setCurrentWidget(page, animate=animate and
                                    self.config.get("anim_page", True),
                                    forward=forward)
        for t in self.tabs:
            t.setChecked(t is tab)
        # 每次切到主页都重新统计（输出文件、缓存、术语、引擎状态可能已变化）
        if page is self.home_page:
            self.home_page.refresh()
        elif page is self.settings_page:
            self.settings_page.refresh_data_stats()

    def goto_translate(self, kind: str):
        self.switch_page(self.translate_page, self.tabs[1])
        hint = {"mod": "点击「添加模组」选择 .jar 文件",
                "shader": "点击「添加光影包」选择 .zip 文件",
                "modpack": "点击「添加整合包 / 实例文件夹」",
                "resourcepack": "点击「添加资源包」选择 .zip 文件"}
        self.show_toast(hint.get(kind, ""))

    def show_toast(self, text: str, ms: int = 2400, icon: str = "E946"):
        if not text:
            return
        self.toast.show_message(text, ms, x=NAV_W + 22, icon=icon)

    # ------------------------------------------------------------------ 主题
    def apply_theme(self):
        name = self.config.get("theme_color", "蔚蓝")
        self._theme_name = name
        theme.set_current(name)
        QApplication.instance().setStyleSheet(theme.build_qss(name))

        self._bg_pix = None
        self._bg_scaled = None
        self._bg_scaled_size = (0, 0)
        img = self.config.get("bg_image", "")
        if img and os.path.isfile(img):
            pm = QPixmap(img)
            if not pm.isNull():
                self._bg_pix = pm
        for wdg in (self.home_page, self.translate_page,
                    self.glossary_page, self.settings_page):
            wdg.refresh_palette()
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        w, h = self.width(), self.height()
        radius = 0 if self.isMaximized() else int(self.config.get("window_radius", 6))
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()), radius, radius)
        p.setClipPath(path)

        # ---- 内容区背景 ----
        if self._bg_pix is not None:
            # 缓存缩放结果：拖动窗口时每帧都缩放 4K 壁纸会明显卡顿
            if self._bg_scaled is None or self._bg_scaled_size != (w, h):
                self._bg_scaled = self._bg_pix.scaled(
                    w, h, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
                self._bg_scaled_size = (w, h)
            scaled = self._bg_scaled
            p.drawPixmap((w - scaled.width()) // 2, (h - scaled.height()) // 2, scaled)
            dim = int(self.config.get("bg_dim", 30)) * 2
            p.fillRect(self.rect(), QColor(16, 30, 54, dim))
        else:
            g = QLinearGradient(0, 0, w * 0.58, h)
            for pos, col in theme.bg_stops(self._theme_name):
                g.setColorAt(pos, QColor(col))
            p.fillRect(self.rect(), g)
            if self.config.get("bg_decorations", True):
                # 左上柔光
                rg = QRadialGradient(QPointF(w * 0.18, h * 0.06), w * 0.56)
                rg.setColorAt(0.0, QColor(255, 255, 255, 74))
                rg.setColorAt(1.0, QColor(255, 255, 255, 0))
                p.fillRect(self.rect(), rg)
                # 装饰圆（PCL2 背景大色块）
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(255, 255, 255, 26))
                p.drawEllipse(QRectF(-150, h - 280, 430, 430))
                p.setBrush(QColor(255, 255, 255, 20))
                p.drawEllipse(QRectF(w - 330, -210, 520, 520))
                p.setBrush(QColor(255, 255, 255, 14))
                p.drawEllipse(QRectF(w * 0.55, h * 0.62, 260, 260))

        # ---- 标题栏 ----
        tg = QLinearGradient(0, 0, w, 0)
        for pos, col in theme.title_stops(self._theme_name):
            tg.setColorAt(pos, QColor(col))
        p.fillRect(QRectF(0, 0, w, TITLE_H), tg)
        p.fillRect(QRectF(0, TITLE_H - 1, w, 1), QColor(0, 0, 0, 22))

        # ---- 左侧导航面板（在窗口层绘制，保证圆角裁切） ----
        p.fillRect(QRectF(0, TITLE_H, NAV_W, h - TITLE_H), QColor(255, 255, 255, 208))
        p.fillRect(QRectF(NAV_W, TITLE_H, 1, h - TITLE_H), QColor(255, 255, 255, 110))

        # ---- 窗口描边 ----
        if radius:
            p.setClipping(False)
            p.setBrush(Qt.NoBrush)
            p.setPen(QColor(0, 0, 0, 28))
            p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5),
                              radius, radius)

    # ------------------------------------------------------------------ 窗口交互
    def _resize_edges(self, pos: QPoint):
        e = Qt.Edges()
        if self.isMaximized():
            return e
        r = self.rect()
        m = RESIZE_MARGIN
        if pos.x() <= m:
            e |= Qt.LeftEdge
        if pos.x() >= r.width() - m:
            e |= Qt.RightEdge
        if pos.y() <= m:
            e |= Qt.TopEdge
        if pos.y() >= r.height() - m:
            e |= Qt.BottomEdge
        return e

    def _cursor_for(self, edges):
        if edges == Qt.Edges():
            return Qt.ArrowCursor
        if edges in (Qt.LeftEdge, Qt.RightEdge):
            return Qt.SizeHorCursor
        if edges in (Qt.TopEdge, Qt.BottomEdge):
            return Qt.SizeVerCursor
        if edges in (Qt.LeftEdge | Qt.TopEdge, Qt.RightEdge | Qt.BottomEdge):
            return Qt.SizeFDiagCursor
        return Qt.SizeBDiagCursor

    def _over_button(self, pos: QPoint) -> bool:
        w = self.childAt(pos)
        while w is not None:
            if isinstance(w, WindowButton):
                return True
            w = w.parentWidget()
        return False

    def eventFilter(self, obj, ev):
        """全局过滤：让内容区边缘也能拖动缩放（子控件会截获鼠标事件）。

        用 QWidget.window()（显式调基类方法，避开子类同名属性）判断事件是否属于本窗口，
        文件对话框等独立窗口不会被误判成“窗口内”，避免吞掉它们的点击。
        """
        t = ev.type()
        if t in (QEvent.MouseMove, QEvent.MouseButtonPress,
                 QEvent.MouseButtonRelease):
            try:
                if not isinstance(obj, QWidget):
                    return False
                if obj is not self and QWidget.window(obj) is not self:
                    return False
                if self.isMaximized():
                    return False
                gp = ev.globalPosition().toPoint() if hasattr(ev, "globalPosition") \
                    else ev.globalPos()
                pos = self.mapFromGlobal(gp)
                if not self.rect().contains(pos):
                    return False
                edges = self._resize_edges(pos)
                if t == QEvent.MouseButtonPress and ev.button() == Qt.LeftButton:
                    if edges and not self._over_button(pos):
                        self.windowHandle().startSystemResize(edges)
                        return True
                elif t == QEvent.MouseMove:
                    if edges:
                        self.setCursor(self._cursor_for(edges))
                    else:
                        self.unsetCursor()
            except (RuntimeError, AttributeError, TypeError):
                return False
        return super().eventFilter(obj, ev)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            pos = e.position().toPoint()
            if pos.y() <= TITLE_H and not self._over_button(pos):
                # 先记录，真正拖动超过阈值才进入系统移动（否则双击最大化的第二次点击会被吞掉）
                self._pending_move = e.globalPosition().toPoint()
                return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        pending = getattr(self, "_pending_move", None)
        if pending is not None and (e.buttons() & Qt.LeftButton):
            if (e.globalPosition().toPoint() - pending).manhattanLength() >= 4:
                self._pending_move = None
                self.windowHandle().startSystemMove()
                return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        self._pending_move = None
        super().mouseReleaseEvent(e)

    def mouseDoubleClickEvent(self, e):
        pos = e.position().toPoint()
        if e.button() == Qt.LeftButton and pos.y() <= TITLE_H \
                and not self._over_button(pos):
            self.toggle_max()
            return
        super().mouseDoubleClickEvent(e)

    def toggle_max(self):
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()

    def _sync_max_button(self):
        self.btn_max.set_kind("restore" if self.isMaximized() else "max")

    def changeEvent(self, e):
        if e.type() == QEvent.WindowStateChange:
            self._sync_max_button()
            self.update()
        super().changeEvent(e)

    def leaveEvent(self, e):
        self.unsetCursor()
        super().leaveEvent(e)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if hasattr(self, "toast") and self.toast.isVisible():
            self.toast.move(self.toast.x(),
                            self.height() - self.toast.height() - 22)

    def showEvent(self, e):
        super().showEvent(e)
        self._send_native_icon()
        if getattr(self, "_shown", False):
            return
        self._shown = True
        if self.config.get("anim_page", True):
            # PCL2 启动弹性：0.965 → 1.0
            target = self.geometry()
            sw, sh = int(target.width() * 0.965), int(target.height() * 0.965)
            self.setGeometry(QRect(target.x() + (target.width() - sw) // 2,
                                   target.y() + (target.height() - sh) // 2,
                                   sw, sh))
            tween(self, 280, 0.0, 1.0, QEasingCurve.OutCubic,
                  lambda v: self.setGeometry(QRect(
                      int(target.x() + (target.width() - sw) / 2 * (1 - v)),
                      int(target.y() + (target.height() - sh) / 2 * (1 - v)),
                      int(sw + (target.width() - sw) * v),
                      int(sh + (target.height() - sh) * v))))

    # ------------------------------------------------------------------ 引擎
    def _send_native_icon(self):
        """任务栏图标兜底：绕过 Qt，直接用 Win32 WM_SETICON 推送 HICON。
        （python.exe 宿主 + 无边框半透明窗口下，部分场景任务栏图标会失效/被缓存）"""
        try:
            import ctypes
            from ctypes import wintypes

            from PIL import Image as PILImage
            from PIL import ImageWin

            hwnd = int(self.winId())
            if not hwnd:
                return
            icon = self.windowIcon()
            if icon.isNull():
                return

            def make_hicon(size: int):
                img = icon.pixmap(size, size).toImage().convertToFormat(
                    QImage.Format_RGBA8888)
                pil = PILImage.frombytes(
                    "RGBA", (img.width(), img.height()),
                    bytes(img.constBits()), "raw", "RGBA", img.bytesPerLine())
                color = ImageWin.HBITMAP(pil)
                mask = ImageWin.HBITMAP(PILImage.new("1", pil.size, 0))

                class ICONINFO(ctypes.Structure):
                    _fields_ = [("fIcon", wintypes.BOOL),
                                ("xHotspot", wintypes.DWORD),
                                ("yHotspot", wintypes.DWORD),
                                ("hbmMask", wintypes.HBITMAP),
                                ("hbmColor", wintypes.HBITMAP)]

                ii = ICONINFO(1, 0, 0, mask, color)
                return ctypes.windll.user32.CreateIconIndirect(ctypes.byref(ii))

            user32 = ctypes.windll.user32
            WM_SETICON = 0x80
            user32.SendMessageW(hwnd, WM_SETICON, 1, make_hicon(32))  # ICON_BIG
            user32.SendMessageW(hwnd, WM_SETICON, 0, make_hicon(16))  # ICON_SMALL
        except Exception:
            pass

    def restart_engine(self):
        self.engine.stop()
        # 等上一次启动线程退出，避免两个线程同时拉起 llama-server
        if getattr(self, "_starter", None) is not None and self._starter.isRunning():
            self._starter.wait(3000)
        self._starter = EngineStarter(self.engine, self)
        self._starter.start()

    def stop_engine(self):
        self.engine.stop()

    def _on_engine_state(self, state: str):
        self._engine_state = state
        self.engine_chip.set_state(state, STATE_TEXT.get(state, state))
        self.home_page.refresh(state=state)
        self.settings_page.refresh_state(state=state)
        if state == "ready":
            self.show_toast("推理引擎已就绪，可以开始汉化", icon="E73E")

    # ------------------------------------------------------------------ 模型
    def _on_model_state(self, state: str, pct: int, detail: str):
        self.home_page.update_model_chip()
        if state == "error" and self.translate_page.isVisible():
            self.translate_page.log(f"[模型] 下载失败：{detail}")

    def _on_model_done(self, path: str):
        self.home_page.refresh()
        self.show_toast("模型下载完成，正在启动引擎…", 2600, icon="E73E")
        QTimer.singleShot(200, self.restart_engine)

    def open_model_dialog(self):
        from .model_dialog import ModelDownloadDialog
        ModelDownloadDialog(self, self.model_center).exec()

    def _on_engine_log(self, line: str):
        self.translate_page.log(line)

    def _on_dl_progress(self, done: int, total: int):
        if total:
            pct = done * 100 // total
            self.engine_chip.set_state("downloading", f"下载运行时 {pct}%")

    def _restore_geometry(self):
        """恢复上次的窗口大小与位置（越界/过小时忽略）"""
        if not self.config.get("remember_window", True):
            return
        geom = str(self.config.get("win_geom", "") or "")
        try:
            x, y, w, h = (int(v) for v in geom.split(","))
        except (ValueError, TypeError):
            return
        if w < 880 or h < 560:
            return
        screen = QApplication.primaryScreen()
        area = screen.availableGeometry() if screen else QRect(0, 0, 1920, 1080)
        w = min(w, area.width())
        h = min(h, area.height())
        # 窗口整个落在可用区域里（多显示器/分辨率变化后不会飘到屏幕外）
        x = max(area.left(), min(x, area.right() - w + 1))
        y = max(area.top(), min(y, area.bottom() - h + 1))
        self.setGeometry(QRect(x, y, w, h))

    def _save_geometry(self):
        if not self.config.get("remember_window", True):
            self.config["win_geom"] = ""
            return
        g = self.normalGeometry()
        self.config["win_geom"] = f"{g.x()},{g.y()},{g.width()},{g.height()}"

    # ------------------------------------------------------------------ 关闭
    def closeEvent(self, e):
        try:
            QApplication.instance().removeEventFilter(self)
        except Exception:
            pass
        self._save_geometry()
        try:
            self.model_center.cancel()
            self.model_center.wait(1500)
        except Exception:
            pass
        self.engine.stop()
        starter = getattr(self, "_starter", None)
        if starter is not None and starter.isRunning():
            starter.wait(3000)
        self.cache.save()
        self.config.save()
        super().closeEvent(e)


# 自绘兜底：窗口本身也套一层，避免绘制异常时 Qt 刷 endPaint 警告
guard_paint(MainWindow)
