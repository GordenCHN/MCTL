"""QSS 所需的小图标 —— 用 QImage 直接绘制（不依赖 QApplication），首次使用时生成 PNG。

生成到 app/assets/icons/，之后直接复用文件；删掉目录会自动重建。
"""
import os
from functools import lru_cache

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPolygonF

ICON_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "assets", "icons")
SS = 4  # 超采样倍数


def _render(name: str, w: int, h: int, draw) -> str:
    path = os.path.join(ICON_DIR, name)
    if os.path.exists(path):
        return path
    os.makedirs(ICON_DIR, exist_ok=True)
    img = QImage(w * SS, h * SS, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing, True)
    p.scale(SS, SS)
    draw(p, w, h)
    p.end()
    img.scaled(w, h, Qt.IgnoreAspectRatio, Qt.SmoothTransformation).save(path, "PNG")
    return path


def _check(p: QPainter, w, h):
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(QColor("#ffffff"), 2.0, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.drawPolyline(QPolygonF([QPointF(w * 0.22, h * 0.52),
                              QPointF(w * 0.43, h * 0.73),
                              QPointF(w * 0.79, h * 0.29)]))


def _chevron(p: QPainter, w, h, down=True):
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(QColor("#5b6675"), 1.7, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    if down:
        pts = [QPointF(w * 0.15, h * 0.25), QPointF(w * 0.5, h * 0.72),
               QPointF(w * 0.85, h * 0.25)]
    else:
        pts = [QPointF(w * 0.15, h * 0.75), QPointF(w * 0.5, h * 0.28),
               QPointF(w * 0.85, h * 0.75)]
    p.drawPolyline(QPolygonF(pts))


def _search(p: QPainter, w, h):
    p.setPen(QPen(QColor("#8792a1"), 1.6, Qt.SolidLine, Qt.RoundCap))
    p.setBrush(Qt.NoBrush)
    d = w * 0.58
    p.drawEllipse(QPointF(w * 0.44, h * 0.44), d / 2, d / 2)
    p.drawLine(QPointF(w * 0.63, h * 0.63), QPointF(w * 0.86, h * 0.86))


_TABLE = {
    "check": (16, 16, _check),
    "chevron_down": (10, 6, lambda p, w, h: _chevron(p, w, h, True)),
    "chevron_up": (10, 6, lambda p, w, h: _chevron(p, w, h, False)),
    "search": (14, 14, _search),
}


@lru_cache(maxsize=16)
def path(name: str) -> str:
    if name not in _TABLE:
        raise KeyError(name)
    w, h, fn = _TABLE[name]
    return _render(f"{name}.png", w, h, fn)
