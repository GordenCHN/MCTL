"""MCTL —— 本地离线 Minecraft 汉化工具"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

APP_ROOT = os.path.dirname(os.path.abspath(__file__))
ICON_FILE = os.path.join(APP_ROOT, "app", "assets", "mctl.ico")


def main():
    QApplication.setApplicationName("MCTL")
    QApplication.setApplicationDisplayName("MCTL")
    # Windows 任务栏图标归属（避免显示 python.exe 默认图标）
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("MCTL.Application")
    except Exception:
        pass
    app = QApplication(sys.argv)
    if os.path.exists(ICON_FILE):
        app.setWindowIcon(QIcon(ICON_FILE))

    # 启动画面：先亮出 Logo，再后台加载主界面 / 引擎，像 PCL2 那样有个过渡
    from app.ui.splash import SplashScreen
    splash = SplashScreen()
    splash.show()
    app.processEvents()

    from app.ui.main_window import MainWindow
    win = MainWindow()
    win.engine.state_changed.connect(splash.on_engine_state)

    # 等引擎就绪（最多 2.5 秒，至少展示 1 秒）：等太久会显得启动慢，
    # 引擎没就绪也没关系，主界面会显示“启动中”，就绪后再提示
    t0 = time.time()
    while time.time() - t0 < 2.5:
        app.processEvents()
        if time.time() - t0 >= 1.0 and win._engine_state in ("ready", "error", "stopped"):
            break
        time.sleep(0.03)

    splash.finish(win)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
