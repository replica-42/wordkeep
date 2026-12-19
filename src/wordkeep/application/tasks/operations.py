"""定义工作台的命令结果、等待原因和状态变更通知。"""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum


class Status(StrEnum):
    """命令从执行、等待或取消中进入成功、取消、阻止或失败终态。"""

    SUCCEEDED = "succeeded"
    RUNNING = "running"
    CANCELLING = "cancelling"
    CANCELLED = "cancelled"
    WAITING = "waiting"
    BLOCKED = "blocked"
    FAILED = "failed"


class Reason(StrEnum):
    """区分操作条件、待确认事项、输入缺失和版本冲突。"""

    CLOSING = "closing"
    BUSY = "busy"
    SETTINGS = "settings"
    DIALOG = "dialog"
    IMPORT_REVIEW = "import_review"
    CONFIRM_REPLACE = "confirm_replace"
    CONFIRM_SETTINGS = "confirm_settings"
    NO_SOURCE = "no_source"
    NO_ARTICLES = "no_articles"
    INVALID_PERIOD = "invalid_period"
    EMPTY_SCOPE = "empty_scope"
    NO_WORD_LISTS = "no_word_lists"
    NO_ANALYSIS = "no_analysis"
    STALE_ANALYSIS = "stale_analysis"
    NO_TERMS = "no_terms"
    NO_FONT = "no_font"
    FILE_EXISTS = "file_exists"
    NO_OUTPUT = "no_output"
    REVISION_CHANGED = "revision_changed"
    INVALID_ARGUMENT = "invalid_argument"
    NOT_CANCELLABLE = "not_cancellable"


class Changes:
    """在状态所属线程通知订阅方，允许回调中取消订阅。"""

    def __init__(self) -> None:
        """创建本实例的订阅列表。"""
        self._listeners: list[Callable[[], None]] = []

    def connect(self, listener: Callable[[], None]) -> Callable[[], None]:
        """注册无参回调，返回解除本次订阅的函数。"""
        self._listeners.append(listener)
        return lambda: self._listeners.remove(listener)

    def emit(self) -> None:
        """逐个通知订阅者，单个展示回调异常时继续通知其他订阅者。"""
        for listener in tuple(self._listeners):
            try:
                listener()
            except Exception:
                logging.getLogger(__name__).exception("工作台状态通知失败")


@dataclass(frozen=True, slots=True)
class Task:
    """任务快照。id 限定在当前工作台，progress 表示进度比例，未报告时为 None。"""

    id: str
    kind: str
    status: Status
    progress: float | None
    cancellable: bool
    completed: int = 0
    total: int = 0


class Operation:
    """一次命令的持续结果，整个确认流程共享同一个对象和任务号。

    >>> request = Operation.blocked(Reason.NO_SOURCE)
    >>> request.done, request.reason.value
    (True, 'no_source')
    """

    def __init__(
        self,
        status: Status = Status.SUCCEEDED,
        *,
        task_id: str | None = None,
        kind: str = "",
        reason: Reason | None = None,
        error: str = "",
    ) -> None:
        """同步命令默认成功，由任务执行器给后台请求分配编号。"""
        self.task_id = task_id
        self.kind = kind
        self.status = status
        self.reason = reason
        self.error = error
        self.changed = Changes()

    @classmethod
    def blocked(cls, reason: Reason) -> Operation:
        """返回带明确原因的拒绝结果。"""
        return cls(Status.BLOCKED, reason=reason)

    @classmethod
    def failed(cls, message: str) -> Operation:
        """返回包含错误说明的失败结果。"""
        return cls(Status.FAILED, error=message)

    @property
    def done(self) -> bool:
        """等待确认或取消期间仍属于未结束的请求。"""
        return self.status not in (Status.RUNNING, Status.CANCELLING, Status.WAITING)

    def update(
        self, status: Status, reason: Reason | None = None, error: str = ""
    ) -> None:
        """由任务执行器在应用状态提交后更新命令并发出通知。"""
        if not self.done:
            self.status, self.reason, self.error = status, reason, error
            self.changed.emit()
