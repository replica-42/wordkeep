"""控制主窗口、应用退出和 Dock 重开。"""

import sys
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, Qt, QTimer, QUrl
from PySide6.QtGui import QGuiApplication, QWindow
from PySide6.QtQml import QQmlApplicationEngine

from wordkeep.application import Preferences
from wordkeep.qt.adapters import InstanceLock
from wordkeep.qt.shell.uninstall import installed_bundle, uninstall
from wordkeep.qt.viewmodels import Workbench


class Desktop(QObject):
    """管理 Qt 引擎、主窗口和应用退出。"""

    def __init__(
        self, app: QGuiApplication, preferences: Preferences, qml: Path
    ) -> None:
        """根据平台注册窗口关闭与应用激活事件。"""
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

    def claim_instance(self) -> bool:
        """保留当前用户目录的桌面实例，后续启动只需激活此窗口。"""
        lock = InstanceLock(self.preferences.profile, self)
        lock.activationRequested.connect(self.activate)
        return lock.start()

    def open_window(self) -> bool:
        """创建新工作台并加载主窗口，返回加载结果。"""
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
        """先停止窗口任务，再释放 QML 引擎。"""
        if self.controller is not None:
            self.controller.shutdown()
        if self.engine is not None:
            self.engine.deleteLater()
            self.app.sendPostedEvents(self.engine, QEvent.Type.DeferredDelete)
        self.window = self.engine = self.controller = None

    def activate(self) -> None:
        """唤起当前窗口或通过 Dock 打开新窗口。"""
        if self.quitting:
            return
        if self.window is None:
            if self.engine is None and not self.open_window():
                self.app.exit(1)
            return
        if not self.window.isVisible():
            if self.controller is not None and self.controller.api.snapshot().closing:
                self.reopen = True
                return
            self.window.show()
        if self.window.windowState() == Qt.WindowState.WindowMinimized:
            self.window.showNormal()
        self.window.raise_()
        self.window.requestActivate()

    def _app_state_changed(self, state: Qt.ApplicationState) -> None:
        # 应用已激活时再次点 Dock 也会收到此事件。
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
        """让应用退出请求经过主窗口的保存确认和任务清理。"""
        if watched is self.app and event.type() == QEvent.Type.Quit:
            if self.window is not None and self.window.isVisible():
                if (
                    self.controller
                    and not self.quitting
                    and not self.controller.awaiting_confirmation
                ):
                    self.quitting = True
                    self.window.close()
                event.ignore()
                return True
            self.quitting = True
        return super().eventFilter(watched, event)

    def _uninstall(self) -> None:
        if self.controller is None:
            return
        try:
            uninstall(self.preferences.profile)
        except OSError as error:
            self.controller.settings_session.uninstall_failed(str(error))
            return
        self.controller.shutdown()
        self.quitting = True
        self.app.exit(0)
