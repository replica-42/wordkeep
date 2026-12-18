"""将工作台回调排入所属线程的事件队列。"""

from collections.abc import Callable

from PySide6.QtCore import QObject, Qt, Signal, Slot


class Dispatcher(QObject):
    """在窗口线程创建，允许工作线程通过 post 投递无参回调。"""

    queued = Signal(object)

    def __init__(self, parent: QObject | None = None) -> None:
        """绑定所属线程，窗口可作为父对象管理投递器。"""
        super().__init__(parent)
        self.queued.connect(self._run, Qt.ConnectionType.QueuedConnection)

    def post(self, callback: Callable[[], None]) -> None:
        """排队执行，保证工作线程不直接访问 Qt 视图。"""
        self.queued.emit(callback)

    @Slot(object)
    def _run(self, callback: Callable[[], None]) -> None:
        """在接收信号的 Qt 对象所属线程执行回调。"""
        callback()
