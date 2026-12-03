"""Run the Qt Quick client."""

import logging
import sys
from logging.handlers import RotatingFileHandler
from multiprocessing import freeze_support
from pathlib import Path


def main() -> int:
    freeze_support()

    if sys.platform == "win32":
        from ctypes import windll

        windll.shell32.SetCurrentProcessExplicitAppUserModelID("com.replica42.wordkeep")

    from PySide6.QtCore import QEvent, QStandardPaths, QTimer, QUrl
    from PySide6.QtGui import QGuiApplication, QIcon
    from PySide6.QtQml import QQmlApplicationEngine
    from PySide6.QtQuickControls2 import QQuickStyle

    from .controller import Workbench
    from .settings import Preferences

    app = QGuiApplication(sys.argv)
    app.setApplicationName("Wordkeep")
    app.setApplicationDisplayName("拾言 · Wordkeep")
    app.setWindowIcon(QIcon(str(Path(__file__).with_name("assets") / "wordkeep.png")))
    QQuickStyle.setStyle("Fusion")
    qml = Path(__file__).with_name("qml")
    data = Path(
        QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation)
    )
    if sys.platform.startswith("linux"):
        location = QStandardPaths.StandardLocation.GenericConfigLocation
        profile = Path(QStandardPaths.writableLocation(location)) / "Wordkeep"
    else:
        profile = data
    engine = QQmlApplicationEngine()
    try:
        preferences = Preferences(profile, data.with_name("Wordkeep Qt"))
        level = preferences.log_level()
    except (OSError, ValueError) as error:
        engine.setInitialProperties({"message": str(error)})
        engine.load(QUrl.fromLocalFile(str(qml / "StartupError.qml")))
        if engine.rootObjects():
            app.exec()
        return 1
    try:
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
        logging.warning("Cannot initialize log: %s", error)
    controller = Workbench(preferences)
    engine.addImageProvider("wordkeep", controller.images)
    engine.setInitialProperties({"controller": controller})
    engine.load(QUrl.fromLocalFile(str(qml / "Main.qml")))
    if not engine.rootObjects():
        return 1
    QTimer.singleShot(0, controller.load_resources)
    status = app.exec()
    controller.shutdown()
    engine.deleteLater()
    app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    return status


if __name__ == "__main__":
    raise SystemExit(main())
