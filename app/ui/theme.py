"""PCL2 风格设计系统 —— 配色推导 / 尺寸常量 / 小图标路径 / 全局 QSS。

对照 PCL2 (Plain Craft Launcher 2) 的视觉规格：
- 标题栏 46px 主题色水平渐变（深→主→深），白色 Logo 与窗口按钮
- 左侧导航 184px 半透明白面板（#D2FFFFFF 同族），选中项浅主题色 + 主色文字
- 内容区：亮主色 → 主色 → 深主色的对角渐变 + 大圆装饰
- 卡片：白色 81% 圆角 6px + 主题色 10% 柔和投影
- 按钮：圆角 4px，主色实心（白字）/ 主色描边（半透明白底）
- 正文 13px，副标题 12px，弱提示 11px；文字主色 #2b3543
"""
import os
import re
from functools import lru_cache
from string import Template

from PySide6.QtGui import QColor

APP_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ASSET_DIR = os.path.join(APP_ROOT, "app", "assets")
ICON_DIR = os.path.join(ASSET_DIR, "icons")

# ---------- 文本层级 ----------
TEXT = "#2b3543"          # 主文字
TEXT_SUB = "#5b6675"      # 次级文字
TEXT_HINT = "#8792a1"     # 弱提示

# ---------- 尺寸 ----------
TITLE_H = 46              # 标题栏高度
NAV_W = 186               # 左侧导航宽度
CARD_RADIUS = 6           # 卡片圆角
CARD_PAD = 8              # 卡片投影留白（视觉上是卡片间距的一半）
BTN_H = 32                # 标准按钮高度
INPUT_H = 32              # 输入框高度
ROW_H = 40                # 表格行高

THEMES = {
    "蔚蓝": "#1370f3",
    "森绿": "#0e9d5d",
    "樱粉": "#df5f8d",
    "暖橙": "#e07f28",
    "幽紫": "#7a52d6",
}


def _is_hex(s) -> bool:
    return bool(re.match(r"^#[0-9a-fA-F]{6}$", s or ""))


def mix(c1: str, c2: str, t: float) -> str:
    """在 c1 与 c2 之间线性插值，t=0 取 c1。"""
    a, b = QColor(c1), QColor(c2)
    r = round(a.red() + (b.red() - a.red()) * t)
    g = round(a.green() + (b.green() - a.green()) * t)
    bl = round(a.blue() + (b.blue() - a.blue()) * t)
    return f"#{r:02x}{g:02x}{bl:02x}"


def accent(theme_name: str) -> str:
    """主题主色（PCL2 ColorBrush3），支持自定义 #RRGGBB。"""
    if theme_name in THEMES:
        return THEMES[theme_name]
    if _is_hex(theme_name):
        return theme_name
    return THEMES["蔚蓝"]


class Palette:
    """由主色推导出整套配色（对照 PCL2 ColorBrush1~8）。"""

    __slots__ = ("main", "deep", "darker", "light", "pale", "pale_soft",
                 "bg_top", "bg_mid", "bg_bottom", "title_l", "title_r",
                 "shadow", "ghost")

    def __init__(self, name: str):
        main = accent(name)
        self.main = main
        self.deep = mix(main, "#0a2540", 0.42)          # 深主色
        self.darker = mix(main, "#07182b", 0.60)        # 更深（阴影/渐变尾）
        self.light = mix(main, "#ffffff", 0.30)         # 亮主色
        self.pale = mix(main, "#ffffff", 0.90)          # 浅底（选中态）
        self.pale_soft = mix(main, "#ffffff", 0.94)
        self.bg_top = mix(main, "#ffffff", 0.90)        # 背景渐变起
        self.bg_mid = mix(main, "#ffffff", 0.44)        # 背景渐变中
        self.bg_bottom = mix(main, "#0a2540", 0.30)     # 背景渐变止
        self.title_l = mix(main, "#0a2540", 0.26)       # 标题栏两端
        self.title_r = mix(main, "#0a2540", 0.10)
        self.shadow = QColor(24, 44, 78)                # 卡片投影基色
        self.ghost = mix(main, "#ffffff", 0.72)         # 极浅主题色


@lru_cache(maxsize=32)
def palette(theme_name: str) -> Palette:
    return Palette(theme_name)


_CURRENT = "蔚蓝"


def set_current(theme_name: str):
    global _CURRENT
    _CURRENT = theme_name


def current() -> Palette:
    return palette(_CURRENT)


# ---------- 背景 ----------
def bg_stops(name: str = "") -> list:
    """内容区对角渐变（亮→中→深）。"""
    p = palette(name or _CURRENT)
    return [(0.0, p.bg_top), (0.46, p.bg_mid), (1.0, p.bg_bottom)]


def title_stops(name: str = "") -> list:
    """标题栏水平渐变（深→主→深）。"""
    p = palette(name or _CURRENT)
    return [(0.0, p.title_l), (0.5, p.main), (1.0, p.title_r)]


# ---------- 小图标 ----------
def _icon(name: str) -> str:
    from . import icons
    return icons.path(name).replace("\\", "/")


_QSS = Template("""
* {
    font-family: "Microsoft YaHei UI", "Microsoft YaHei", "Segoe UI", sans-serif;
    font-size: 13px;
    color: ${text};
    outline: none;
}
QLabel { background: transparent; }
QLabel#PageTitle { font-size: 22px; font-weight: 700; color: ${text}; }
QLabel#PageSub   { font-size: 12px; color: rgba(43, 53, 67, 0.60); }
QLabel#CardTitle { font-size: 14px; font-weight: 600; color: ${text}; }
QLabel#SectionTitle { font-size: 13px; font-weight: 600; color: ${text}; }
QLabel.Hint, QLabel#Hint { font-size: 12px; color: ${hint}; }
QLabel.Mini, QLabel#Mini { font-size: 11px; color: ${hint}; }
QLabel.Badge {
    background: ${pale};
    color: ${main};
    border-radius: 9px;
    padding: 1px 9px;
    font-size: 11px;
}
QLabel.Value { font-size: 13px; color: ${text}; }
QLabel#MetricValue { font-size: 19px; font-weight: 700; color: ${text}; }
QLabel#MetricLabel { font-size: 11px; color: ${hint}; }

/* ---------- 按钮 ---------- */
QPushButton {
    background: transparent;
    border: none;
    padding: 0;
}
QPushButton.Primary {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                stop:0 ${light}, stop:1 ${main});
    color: #ffffff;
    border: 1px solid ${deep};
    border-radius: 4px;
    padding: 0 15px;
    font-weight: 600;
}
QPushButton.Primary:hover {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                stop:0 ${light2}, stop:1 ${light});
    border-color: ${main};
}
QPushButton.Primary:pressed { background: ${deep}; }
QPushButton.Primary:disabled {
    background: #c3ccd8; border-color: #c3ccd8; color: rgba(255,255,255,0.85);
}
QPushButton.Secondary {
    background: rgba(255, 255, 255, 150);
    color: ${main};
    border: 1px solid ${border_accent};
    border-radius: 4px;
    padding: 0 12px;
}
QPushButton.Secondary:hover {
    background: rgba(255, 255, 255, 235);
    border-color: ${main};
}
QPushButton.Secondary:pressed { background: ${pale}; }
QPushButton.Secondary:disabled {
    color: ${hint}; border-color: rgba(43, 53, 67, 0.14);
    background: rgba(255, 255, 255, 90);
}
QPushButton.Ghost {
    background: transparent;
    color: ${sub};
    border: 1px solid transparent;
    border-radius: 4px;
    padding: 0 10px;
}
QPushButton.Ghost:hover { background: rgba(255, 255, 255, 150); color: ${main}; }
QPushButton.Ghost:pressed { background: ${pale}; }
QPushButton.Mini {
    background: transparent;
    color: ${hint};
    border: 1px solid transparent;
    border-radius: 3px;
    padding: 0 7px;
    font-size: 12px;
}
QPushButton.Mini:hover { background: rgba(255,255,255,170); color: ${main}; }
QPushButton.Danger { color: ${danger}; }
QPushButton.Danger:hover { background: rgba(208, 67, 67, 28); color: ${danger}; }

/* ---------- 输入类 ---------- */
QLineEdit, QSpinBox, QComboBox {
    background: rgba(255, 255, 255, 200);
    border: 1px solid rgba(43, 53, 67, 0.16);
    border-radius: 4px;
    padding: 0 9px;
    selection-background-color: ${main};
    selection-color: #ffffff;
}
QLineEdit:hover, QSpinBox:hover, QComboBox:hover {
    border-color: rgba(43, 53, 67, 0.30);
}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus {
    background: #ffffff;
    border-color: ${main};
}
QLineEdit:disabled, QSpinBox:disabled, QComboBox:disabled { color: ${hint}; }

QSpinBox { padding-right: 22px; }
QSpinBox::up-button, QSpinBox::down-button {
    subcontrol-origin: border;
    width: 20px;
    background: transparent;
    border-left: 1px solid rgba(43, 53, 67, 0.10);
}
QSpinBox::up-button { subcontrol-position: top right; border-top-right-radius: 4px;
    border-bottom: 1px solid rgba(43, 53, 67, 0.12); }
QSpinBox::down-button { subcontrol-position: bottom right; border-bottom-right-radius: 4px; }
QSpinBox::up-button:hover, QSpinBox::down-button:hover {
    background: rgba(255, 255, 255, 230);
}
QSpinBox::up-arrow {
    image: url("${chevron_up}");
    width: 8px; height: 5px;
}
QSpinBox::down-arrow {
    image: url("${chevron_down}");
    width: 8px; height: 5px;
}

QComboBox { padding-right: 26px; }
QComboBox::drop-down {
    subcontrol-origin: padding;
    subcontrol-position: center right;
    width: 24px;
    border: none;
    background: transparent;
}
QComboBox::down-arrow {
    image: url("${chevron_down}");
    width: 10px; height: 6px;
}
QComboBox QAbstractItemView {
    background: #ffffff;
    border: 1px solid rgba(43, 53, 67, 0.12);
    border-radius: 6px;
    padding: 5px;
    outline: none;
    selection-background-color: ${pale};
    selection-color: ${main};
}
QComboBox QAbstractItemView::item {
    min-height: 26px;
    padding: 2px 8px;
    border-radius: 4px;
}

/* ---------- 复选框 ---------- */
QCheckBox {
    spacing: 8px;
    background: transparent;
    color: ${text};
}
QCheckBox::indicator {
    width: 16px; height: 16px;
    border: 1px solid rgba(43, 53, 67, 0.30);
    border-radius: 4px;
    background: rgba(255, 255, 255, 210);
}
QCheckBox::indicator:hover { border-color: ${main}; }
QCheckBox::indicator:checked {
    background: ${main};
    border-color: ${main};
    image: url("${check}");
}

/* ---------- 滑条 ---------- */
QSlider::groove:horizontal {
    background: rgba(43, 53, 67, 0.14);
    height: 6px;
    border-radius: 3px;
}
QSlider::sub-page:horizontal {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                stop:0 ${main}, stop:1 ${light});
    border-radius: 3px;
}
QSlider::handle:horizontal {
    background: #ffffff;
    width: 15px;
    height: 15px;
    margin: -5px 0;
    border: 2px solid ${main};
    border-radius: 8px;
}
QSlider::handle:horizontal:hover { border-color: ${light}; }

/* ---------- 进度条 ---------- */
QProgressBar {
    background: rgba(43, 53, 67, 0.10);
    border: none;
    border-radius: 3px;
    text-align: center;
    color: transparent;
}
QProgressBar::chunk {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                stop:0 ${main}, stop:1 ${light});
    border-radius: 3px;
}

/* ---------- 表格 ---------- */
QTableWidget {
    background: transparent;
    border: none;
    gridline-color: transparent;
    alternate-background-color: rgba(255, 255, 255, 55);
}
QTableWidget::item {
    padding: 0 10px;
    border-bottom: 1px solid rgba(43, 53, 67, 0.06);
}
QTableWidget::item:hover {
    background: rgba(255, 255, 255, 170);
}
QTableWidget::item:selected {
    background: ${pale};
    color: ${text};
}
QHeaderView { background: transparent; }
QHeaderView::section {
    background: rgba(255, 255, 255, 130);
    border: none;
    border-bottom: 1px solid rgba(43, 53, 67, 0.10);
    padding: 0 10px;
    font-size: 12px;
    font-weight: 600;
    color: ${sub};
    text-align: left;
}
QTableCornerButton::section { background: transparent; border: none; }

/* ---------- 日志 ---------- */
QPlainTextEdit#LogBox {
    background: rgba(247, 249, 252, 235);
    color: #4b5666;
    border: 1px solid rgba(43, 53, 67, 0.08);
    border-radius: 4px;
    padding: 7px 9px;
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 11px;
    selection-background-color: ${pale};
    selection-color: ${text};
}

/* ---------- 滚动区 / 滚动条 ---------- */
QScrollArea, QScrollArea > QWidget, QScrollArea > QWidget > QWidget {
    background: transparent;
    border: none;
}
QScrollBar:vertical { background: transparent; width: 10px; margin: 2px 0; }
QScrollBar::handle:vertical {
    background: rgba(43, 53, 67, 0.20);
    border-radius: 4px;
    min-height: 32px;
    margin: 0 1px;
}
QScrollBar::handle:vertical:hover { background: rgba(43, 53, 67, 0.34); }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 0 2px; }
QScrollBar::handle:horizontal {
    background: rgba(43, 53, 67, 0.20);
    border-radius: 4px;
    min-width: 32px;
    margin: 1px 0;
}
QScrollBar::handle:horizontal:hover { background: rgba(43, 53, 67, 0.34); }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal { background: transparent; }

/* ---------- 提示 ---------- */
QToolTip {
    background: #ffffff;
    color: ${text};
    border: 1px solid rgba(43, 53, 67, 0.16);
    padding: 5px 9px;
    border-radius: 4px;
    font-size: 12px;
}

/* ---------- 分隔线 ---------- */
QFrame.HLine { background: rgba(43, 53, 67, 0.08); max-height: 1px; }
QFrame.VLine { background: rgba(43, 53, 67, 0.08); max-width: 1px; }
""")


@lru_cache(maxsize=16)
def build_qss(theme_name: str) -> str:
    p = palette(theme_name)
    return _QSS.substitute(
        text=TEXT, sub=TEXT_SUB, hint=TEXT_HINT,
        main=p.main, deep=p.deep, light=p.light, light2=p.light,
        pale=p.pale, pale_soft=p.pale_soft,
        border_accent=mix(p.main, "#ffffff", 0.45),
        danger="#d04343",
        check=_icon("check"),
        chevron_down=_icon("chevron_down"),
        chevron_up=_icon("chevron_up"),
    )
