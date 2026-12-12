"""Own the Qt Quick window and its desktop application lifecycle."""

import hashlib
import sys
from pathlib import Path
from time import monotonic, sleep

from PySide6.QtCore import QEvent, QLockFile, QObject, Qt, QTimer, QUrl
from PySide6.QtGui import QGuiApplication, QWindow
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtQml import QQmlApplicationEngine

from .controller import Workbench
from .settings import Preferences
from .uninstall import installed_bundle, uninstall


class MacInstance(QObject):
    """Forward subsequent launches to the desktop already using this profile."""

    def __init__(self, desktop: Desktop) -> None:
        super().__init__(desktop)
        profile = desktop.preferences.profile
        self.name = "wordkeep-" + hashlib.sha256(str(profile).encode()).hexdigest()[:24]
        self.lock = QLockFile(str(profile / "desktop.lock"))
        self.lock.setStaleLockTime(0)
        self.server = QLocalServer(self)
        self.server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        self.server.newConnection.connect(self._activate)
        self.desktop = desktop

    def start(self) -> bool:
        if self.lock.tryLock(0):
            QLocalServer.removeServer(self.name)
            if self.server.listen(self.name):
                return True
            self.lock.unlock()
            raise OSError(f"无法建立应用连接：{self.server.errorString()}")
        if self.lock.error() != QLockFile.LockError.LockFailedError:
            raise OSError("无法锁定 Wordkeep 用户目录。")

        deadline = monotonic() + 2
        socket = QLocalSocket(self)
        while monotonic() < deadline:
            socket.connectToServer(self.name)
            if socket.waitForConnected(100):
                socket.disconnectFromServer()
                break
            sleep(0.025)
        return False

    def _activate(self) -> None:
        while self.server.hasPendingConnections():
            self.server.nextPendingConnection().deleteLater()
        self.desktop.activate()


class Desktop(QObject):
    def __init__(
        self, app: QGuiApplication, preferences: Preferences, qml: Path
    ) -> None:
        super().__init__(app)
        self.app = app
        self.preferences = preferences
        self.qml = qml
        self.engine: QQmlApplicationEngine | None = None
        self.controller: Workbench | None = None
        self.window: QWindow | None = None
        self.quitting = False
        self.reopen = False
        self.macos = sys.platform == "darwin"
        if self.macos:
            app.setQuitOnLastWindowClosed(False)
            app.lastWindowClosed.connect(self._last_window_closed)
            app.applicationStateChanged.connect(self._app_state_changed)
            app.installEventFilter(self)

    def open_window(self) -> bool:
        engine = QQmlApplicationEngine(self)
        controller = Workbench(
            self.preferences, can_uninstall=installed_bundle() is not None
        )
        self.engine, self.controller = engine, controller
        engine.addImageProvider("wordkeep", controller.images)
        engine.setInitialProperties({"controller": controller})
        engine.load(QUrl.fromLocalFile(str(self.qml / "Main.qml")))
        roots = engine.rootObjects()
        if not roots or not isinstance(roots[0], QWindow):
            self.close_window()
            return False
        self.window = roots[0]
        if self.macos:
            controller.changed.connect(self._update_document)
            controller.closeCancelled.connect(self._cancel_quit)
            controller.settings_session.uninstallRequested.connect(self._uninstall)
        QTimer.singleShot(0, controller, controller.load_resources)
        return True

    def close_window(self) -> None:
        if self.controller is not None:
            self.controller.shutdown()
        if self.engine is not None:
            self.engine.deleteLater()
            self.app.sendPostedEvents(self.engine, QEvent.Type.DeferredDelete)
        self.window = self.engine = self.controller = None

    def activate(self) -> None:
        if self.quitting:
            return
        if self.window is None:
            if self.engine is None and not self.open_window():
                self.app.exit(1)
            return
        if not self.window.isVisible():
            if self.controller is not None and self.controller.jobs.closing:
                self.reopen = True
                return
            self.window.show()
        if self.window.windowState() == Qt.WindowState.WindowMinimized:
            self.window.showNormal()
        self.window.raise_()
        self.window.requestActivate()

    def _app_state_changed(self, state: Qt.ApplicationState) -> None:
        # Cocoa also emits this on a Dock reopen while the app is already active.
        if state == Qt.ApplicationState.ApplicationActive and (
            self.window is None or not self.window.isVisible()
        ):
            self.activate()

    def _last_window_closed(self) -> None:
        QTimer.singleShot(0, self, self._finish_close)

    def _finish_close(self) -> None:
        self.close_window()
        if self.quitting:
            self.app.exit(0)
        elif self.reopen:
            self.reopen = False
            self.activate()

    def _update_document(self) -> None:
        if self.window is not None and self.controller is not None:
            path = self.controller.represented_file
            if self.window.filePath() != path:
                self.window.setFilePath(path)

    def _cancel_quit(self) -> None:
        self.quitting = False

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self.app and event.type() == QEvent.Type.Quit:
            if self.window is not None and self.window.isVisible():
                if not self.quitting and not self.controller.awaiting_confirmation:
                    self.quitting = True
                    self.window.close()
                event.ignore()
                return True
            self.quitting = True
        return super().eventFilter(watched, event)

    def _uninstall(self) -> None:
        if self.controller is None:
            return
        self.controller.shutdown()
        try:
            uninstall(self.preferences.profile)
        except OSError as error:
            self.controller.settings_session.uninstall_failed(str(error))
            return
        self.quitting = True
        self.app.exit(0)
