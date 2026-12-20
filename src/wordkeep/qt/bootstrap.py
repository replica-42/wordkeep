"""配置平台、日志和 Qt Quick 运行环境。"""

import logging
import os
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path


def _configure_logging(profile: Path, level: str) -> None:
    """在打开工作台前启用日志，覆盖启动时恢复文字蒙版的过程。"""
    try:
        profile.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(
            profile / "wordkeep.log",
            maxBytes=1_048_576,
            backupCount=2,
            encoding="utf-8",
        )
        logging.basicConfig(
            handlers=[handler],
            level=level,
            format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        )
    except (OSError, ValueError) as error:
        logging.warning("日志初始化失败：%s", error)


def main() -> int:
    """在主线程加载首个窗口并运行事件循环。"""
    if sys.platform == "win32":
        from ctypes import windll

        windll.shell32.SetCurrentProcessExplicitAppUserModelID("com.replica42.wordkeep")

    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QGuiApplication, QIcon
    from PySide6.QtQml import QQmlApplicationEngine
    from PySide6.QtQuickControls2 import QQuickStyle

    from wordkeep.infrastructure.system import profile_directory

    app = QGuiApplication(sys.argv)
    app.setApplicationName("Wordkeep")
    app.setApplicationDisplayName(
        "拾言 Wordkeep" if sys.platform == "darwin" else "拾言 · Wordkeep"
    )
    app.setWindowIcon(QIcon(str(Path(__file__).with_name("assets") / "wordkeep.png")))
    QQuickStyle.setStyle("Fusion")
    qml = Path(__file__).with_name("qml")
    profile = profile_directory()
    os.environ.setdefault("MPLCONFIGDIR", str(profile / "cache/python/matplotlib"))
    desktop = None
    try:
        from wordkeep.application import Preferences
        from wordkeep.qt.shell import Desktop

        preferences = Preferences(profile)
        level = preferences.log_level()
        desktop = Desktop(app, preferences, qml)
        if desktop.macos and not desktop.claim_instance():
            return 0
        _configure_logging(profile, level)
        if not desktop.open_window():
            return 1
    except (OSError, ValueError) as error:
        if desktop is not None:
            desktop.quitting = True
        app.setQuitOnLastWindowClosed(True)
        engine = QQmlApplicationEngine()
        engine.setInitialProperties({"message": str(error)})
        engine.load(QUrl.fromLocalFile(str(qml / "StartupError.qml")))
        if engine.rootObjects():
            app.exec()
        return 1
    try:
        return app.exec()
    finally:
        desktop.close_window()
