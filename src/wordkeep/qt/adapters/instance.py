"""用配置目录锁和用户专属的本机连接转发窗口激活请求。"""

import hashlib
from pathlib import Path
from time import monotonic, sleep

from PySide6.QtCore import QLockFile, QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket


class InstanceLock(QObject):
    """按配置目录识别已启动实例，并将后续启动转为激活请求。"""

    activationRequested = Signal()

    def __init__(self, profile: Path, parent: QObject) -> None:
        """以应用配置路径生成本机锁和通信名称。"""
        super().__init__(parent)
        self.name = "wordkeep-" + hashlib.sha256(str(profile).encode()).hexdigest()[:24]
        self.lock = QLockFile(str(profile / "desktop.lock"))
        self.lock.setStaleLockTime(0)
        self.server = QLocalServer(self)
        self.server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        self.server.newConnection.connect(self._activate)

    def start(self) -> bool:
        """首个实例返回真，后续实例通知已有窗口激活后返回假。"""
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
        """合并当前排队的本机连接，向已有窗口发送一次激活请求。"""
        while self.server.hasPendingConnections():
            self.server.nextPendingConnection().deleteLater()
        self.activationRequested.emit()
