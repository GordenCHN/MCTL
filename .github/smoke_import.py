"""CI 离屏导入自检：验证依赖齐全、UI 模块可导入（不启动引擎、不需要模型）。"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from PySide6.QtWidgets import QApplication  # noqa: E402

qt_app = QApplication([])

import app.core.cache  # noqa: E402,F401
import app.core.config  # noqa: E402,F401
import app.core.pipeline  # noqa: E402,F401
import app.core.translator  # noqa: E402,F401
import app.ui.splash  # noqa: E402,F401
import app.ui.main_window  # noqa: E402,F401

print("import smoke ok:", qt_app.applicationName() or "MCTL")
