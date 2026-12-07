"""动画工具 —— 对齐 PCL2 的动效语言：

- 页面切换：旧页快照淡出 + 新页从侧向滑入（PCL2 PageChangeActual 的幻灯片效果）
- 卡片进入：逐卡错落淡入（PCL2 TriggerEnterAnimation，去掉了会与布局打架的位移）
- 统一的 QVariantAnimation 封装，保证 Python 端引用不被回收
"""
from PySide6.QtCore import (QEasingCurve, QPoint, QRect, QTimer, Qt,
                            QVariantAnimation)
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtWidgets import QGraphicsOpacityEffect, QWidget

# 页面切换参数（PCL2 约 250ms、位移很小）
PAGE_DURATION = 260
PAGE_OFFSET = 34
CARD_STAGGER = 34
CARD_DURATION = 190


def tween(owner: QWidget, dur: int, start: float, end: float,
          ease: QEasingCurve, on_value, on_done=None) -> QVariantAnimation:
    """数值补间；owner 用于持有动画对象引用（避免包装对象被回收导致信号断开）。"""
    a = QVariantAnimation(owner)
    a.setDuration(max(1, int(dur)))
    a.setStartValue(float(start))
    a.setEndValue(float(end))
    a.setEasingCurve(ease)

    def _changed(v):
        try:
            on_value(float(v))
        except RuntimeError:
            pass

    a.valueChanged.connect(_changed)
    refs = getattr(owner, "_tween_refs", None)
    if refs is None:
        refs = owner._tween_refs = []
    refs.append(a)

    def _cleanup():
        a.deleteLater()
        try:
            refs.remove(a)
        except (ValueError, RuntimeError):
            pass

    if on_done is not None:
        a.finished.connect(on_done)
    a.finished.connect(_cleanup)
    a.start()
    return a


# ---------------- 卡片进入 ----------------
def top_cards(root: QWidget) -> list:
    """取出页面内可见的顶层卡片（不重复收集嵌套卡片）。"""
    from .widgets import Card
    cards = []
    for c in root.findChildren(Card):
        if not c.isVisible():
            continue
        p = c.parentWidget()
        nested = False
        while p is not None and p is not root:
            if isinstance(p, Card):
                nested = True
                break
            p = p.parentWidget()
        if not nested:
            cards.append(c)
    cards.sort(key=lambda w: (w.mapTo(root, QPoint(0, 0)).y() // 8,
                              w.mapTo(root, QPoint(0, 0)).x()))
    return cards


def animate_cards_in(cards, base_delay: int = 0, stagger: int = CARD_STAGGER):
    """逐卡错落淡入。"""
    for i, c in enumerate(list(cards)):
        QTimer.singleShot(base_delay + i * stagger,
                          lambda c=c: fade_in_card(c, CARD_DURATION))


def fade_in_card(card: QWidget, dur: int = CARD_DURATION):
    try:
        if not card.isVisible():
            return
    except RuntimeError:
        return

    gen = getattr(card, "_fade_gen", 0) + 1
    card._fade_gen = gen
    eff = QGraphicsOpacityEffect(card)
    eff.setOpacity(0.0)
    card.setGraphicsEffect(eff)

    def alive() -> bool:
        try:
            return card._fade_gen == gen
        except RuntimeError:
            return False

    def _v(v):
        if alive():
            eff.setOpacity(v)

    def _done():
        if not alive():
            return
        try:
            card.setGraphicsEffect(None)   # 移除效果，交还自绘阴影
        except RuntimeError:
            pass

    tween(card, dur, 0.0, 1.0, QEasingCurve.OutQuad, _v, _done)


# ---------------- 页面容器 ----------------
class _Snapshot(QWidget):
    """过渡期间绘制旧页快照的透明覆盖层。"""

    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self._pm: QPixmap | None = None
        self._alpha = 1.0

    def set_frame(self, pm: QPixmap | None, alpha: float):
        self._pm = pm
        self._alpha = alpha
        self.update()

    def paintEvent(self, _e):
        if self._pm is None or self._pm.isNull():
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        p.setOpacity(max(0.0, min(1.0, self._alpha)))
        p.drawPixmap(0, 0, self._pm)


class AnimatedStack(QWidget):
    """手动管理子页面几何的容器：切页 = 旧页快照淡出 + 新页滑入。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._pages: list[QWidget] = []
        self._current: QWidget | None = None
        self._anim: QVariantAnimation | None = None
        self._page_eff = None
        self._overlay = _Snapshot(self)
        self._overlay.hide()
        self._offset = 0

    # ---- 页面管理 ----
    def addWidget(self, page: QWidget) -> QWidget:
        page.setParent(self)
        page.hide()
        self._pages.append(page)
        return page

    def count(self) -> int:
        return len(self._pages)

    def indexOf(self, page: QWidget) -> int:
        try:
            return self._pages.index(page)
        except ValueError:
            return -1

    def currentWidget(self) -> QWidget | None:
        return self._current

    # ---- 切换 ----
    def setCurrentWidget(self, page: QWidget, animate: bool = True,
                         forward: bool | None = None):
        if page is None or page not in self._pages:
            return
        old = self._current
        if page is old:
            if not page.isVisible():
                page.setGeometry(self.rect())
                page.show()
            return
        if forward is None:
            if old is None:
                forward = True
            else:
                forward = self.indexOf(page) >= self.indexOf(old)
        if not animate or old is None or not old.isVisible() or self.width() <= 0:
            self._apply_now(page, old)
            return
        self._slide(old, page, forward)

    def _apply_now(self, page: QWidget, old: QWidget | None):
        self._stop_anim()
        if old is not None and old is not page:
            old.hide()
            old.move(0, 0)
        page.setGeometry(self.rect())
        page.show()
        page.raise_()
        self._current = page
        animate_cards_in(top_cards(page))

    def _slide(self, old: QWidget, page: QWidget, forward: bool):
        """旧页快照快速淡出，新页（活页）边滑入边淡入 —— 两段错开，避免重影。"""
        self._stop_anim()
        rect = self.rect()
        old.move(0, 0)
        snapshot = old.grab()
        old.hide()

        page.setGeometry(rect)
        page.show()
        page.raise_()
        self._current = page

        eff = QGraphicsOpacityEffect(page)
        eff.setOpacity(0.0)
        page.setGraphicsEffect(eff)
        self._page_eff = eff

        self._offset = PAGE_OFFSET if forward else -PAGE_OFFSET
        self._overlay.setGeometry(rect)
        self._overlay.set_frame(snapshot, 1.0)
        self._overlay.show()
        self._overlay.raise_()
        page.move(self._offset, 0)

        anim = QVariantAnimation(self)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setDuration(PAGE_DURATION)
        anim.setEasingCurve(QEasingCurve.Linear)   # 进度曲线在 tick 内自行 shaping
        anim.valueChanged.connect(lambda v: self._on_tick(float(v)))
        anim.finished.connect(self._on_finish)
        self._anim = anim
        anim.start()

    def _on_tick(self, t: float):
        page = self._current
        if page is None:
            return
        ease = 1.0 - (1.0 - t) ** 3                      # OutCubic
        page.move(int(self._offset * (1.0 - ease)), 0)
        # 旧页在 30% 处完全消失；新页从 30% 开始淡入 —— 两段不重叠，无重影
        self._overlay.set_frame(self._overlay._pm, max(0.0, 1.0 - t / 0.30))
        eff = getattr(self, "_page_eff", None)
        if eff is not None:
            try:
                eff.setOpacity(min(1.0, max(0.0, (t - 0.30) / 0.70)))
            except RuntimeError:
                pass

    def _on_finish(self):
        page = self._current
        self._overlay.hide()
        self._overlay.set_frame(None, 0.0)
        if page is not None:
            page.move(0, 0)
            try:
                page.setGraphicsEffect(None)
            except RuntimeError:
                pass
        self._page_eff = None
        self._anim = None

    def _stop_anim(self):
        if self._anim is not None:
            try:
                self._anim.stop()
                self._anim.deleteLater()
            except RuntimeError:
                pass
            self._anim = None
        self._overlay.hide()
        self._overlay.set_frame(None, 0.0)
        eff = getattr(self, "_page_eff", None)
        if eff is not None:
            try:
                self._current.setGraphicsEffect(None)
            except RuntimeError:
                pass
            self._page_eff = None
        if self._current is not None:
            try:
                self._current.move(0, 0)
            except RuntimeError:
                pass

    # ---- 几何 ----
    def resizeEvent(self, e):
        self._stop_anim()
        for p in self._pages:
            p.setGeometry(QRect(0, 0, self.width(), self.height()))
        super().resizeEvent(e)
