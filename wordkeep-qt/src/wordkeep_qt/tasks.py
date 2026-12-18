"""Run backend work off the GUI thread."""

import logging
from collections.abc import Callable
from concurrent.futures import CancelledError
from enum import StrEnum
from threading import Event

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, QTimer, Signal, Slot
from wordkeep_backend.core.analysis import AnalysisProgressCallback
from wordkeep_backend.core.inference import check_cancelled
from wordkeep_backend.core.memory import is_allocation_error

from .operations import Operation, Reason, Status

logger = logging.getLogger(__name__)


def _error_message(error: Exception) -> str:
    if is_allocation_error(error):
        return "可用内存不足。请关闭一些占用内存较多的应用后重试。"
    return str(error) or "操作失败，请查看日志。"


class StatusKind(StrEnum):
    IDLE = "idle"
    RUNNING = "running"
    CANCELLING = "cancelling"
    ERROR = "error"
    NOTICE = "notice"
    STALE = "stale"


class JobSignals(QObject):
    finished = Signal(object, object)
    progress = Signal(int, int)


class Job(QRunnable):
    def __init__(
        self, kind: str, action: Callable[[Event, AnalysisProgressCallback], object]
    ) -> None:
        super().__init__()
        self.kind = kind
        self.action = action
        self.cancelled = Event()
        self.signals = JobSignals()

    def run(self) -> None:
        try:
            check_cancelled(self.cancelled)
            result = self.action(self.cancelled, self.signals.progress.emit)
            check_cancelled(self.cancelled)
        except Exception as error:
            if not isinstance(error, CancelledError) and not self.cancelled.is_set():
                logger.exception("Background task failed: %s", self.kind)
            self.signals.finished.emit(None, error)
        else:
            self.signals.finished.emit(result, None)


class TaskRunner(QObject):
    """One foreground task, with a shared pool for independent preview work."""

    changed = Signal()
    finished = Signal()
    stopped = Signal()

    def __init__(self, parent: QObject) -> None:
        super().__init__(parent)
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(2)
        self.job: Job | None = None
        self.completed: Callable | None = None
        self.current: Operation | None = None
        self.waiting: Operation | None = None
        self._task_number = 0
        self.analysis_progress = -1.0
        self.closing = False
        self._progress_text = self._notice = self.error = ""
        self._timeout = QTimer(self)
        self._timeout.setSingleShot(True)
        self._timeout.timeout.connect(self.clear_notice)

    def notify(self, message: str, duration_ms: int = 3000) -> None:
        self._notice = message
        self._timeout.start(duration_ms)
        self.changed.emit()

    def _reset_notice(self) -> None:
        self._timeout.stop()
        self._notice = ""

    def clear_notice(self) -> None:
        if self._notice:
            self._reset_notice()
            self.changed.emit()

    def shutdown(self) -> None:
        self.closing = True
        self._reset_notice()
        if self.job:
            self.job.cancelled.set()
        self.pool.waitForDone()
        if operation := self.current:
            self.job = self.completed = self.current = None
            operation._update(Status.CANCELLED)
        self.resolve_waiting(None, cancelled=True)

    def report_error(self, message: str) -> None:
        self._reset_notice()
        self.error = message
        self.changed.emit()

    def _status(self, stale_hint: str) -> tuple[StatusKind, str]:
        """Derive the visible state from the task and document. Only notices expire."""
        if self.job is not None:
            if self.job.cancelled.is_set():
                return StatusKind.CANCELLING, "正在取消，等待当前操作结束…"
            return StatusKind.RUNNING, self._progress_text
        if self.error:
            return StatusKind.ERROR, ""  # The dismissible banner owns the error.
        if self._notice:
            return StatusKind.NOTICE, self._notice
        if stale_hint:
            return StatusKind.STALE, stale_hint
        return StatusKind.IDLE, ""

    @property
    def job_kind(self) -> str:
        return self.current.kind if self.current else ""

    @property
    def cancellable(self) -> bool:
        return bool(
            self.job
            and not self.job.cancelled.is_set()
            and self.job_kind in ("analyze", "annual", "generate", "articles")
        )

    def state(self, stale_hint: str = "") -> dict:
        kind, message = self._status(stale_hint)
        return dict(
            busy=self.job is not None or self.closing,
            job=self.job_kind,
            analysisProgress=self.analysis_progress,
            status=message,
            statusKind=kind.value,
            error=self.error,
            cancellable=self.cancellable,
        )

    def start[T](
        self,
        kind: str,
        status: str,
        action: Callable[[Event, AnalysisProgressCallback], T],
        done: Callable[[T], Reason | None],
    ) -> Operation:
        if self.job or self.closing:
            return Operation.blocked(Reason.CLOSING if self.closing else Reason.BUSY)
        self._task_number += 1
        operation = Operation(Status.RUNNING, task_id=self._task_number, kind=kind)
        self.current = operation
        self._reset_notice()
        self.error = ""
        self._progress_text, self.completed = status, done
        self.job = Job(kind, action)
        self.job.signals.progress.connect(
            self._analysis_progress, Qt.ConnectionType.QueuedConnection
        )
        self.job.signals.finished.connect(
            self._finish, Qt.ConnectionType.QueuedConnection
        )
        self.changed.emit()
        self.pool.start(self.job)
        return operation

    @Slot(int, int)
    def _analysis_progress(self, completed: int, total: int) -> None:
        if self.job is None or self.job.cancelled.is_set():
            return
        self.analysis_progress = completed / total
        if self.job_kind == "articles":
            self._progress_text = f"正在读取 {completed:,} / {total:,} 个文件…"
        elif completed == total:
            self._progress_text = "分词完成，正在整理结果…"
        else:
            percent = completed * 100 // total
            self._progress_text = (
                f"正在分词 · 已处理 {completed:,} / {total:,} 句 · {percent}%"
            )
        self.changed.emit()

    @Slot(object, object)
    def _finish(self, result: object, error: Exception | None) -> None:
        if self.closing and self.job is None:
            return  # shutdown() already settled the queued result.
        assert self.job is not None and self.completed is not None
        cancelled = self.job.cancelled.is_set() or isinstance(error, CancelledError)
        # Applying a result can start another task (e.g. an annual review).
        # Keep the original handle separate from the next task.
        operation = self.current
        assert operation is not None
        done, kind = self.completed, self.job_kind
        self.job = self.completed = self.current = None
        self._progress_text = ""
        self.analysis_progress = -1.0
        if self.closing:
            operation._update(Status.CANCELLED)
            self.stopped.emit()
            return
        try:
            if cancelled:
                self.notify("已取消，已完成的结果仍保留。")
                operation._update(Status.CANCELLED)
            elif error:
                self.error = _error_message(error)
                operation._update(Status.FAILED, error=self.error)
            else:
                reason = done(result)
                if reason == Reason.REVISION_CHANGED:
                    operation._update(Status.BLOCKED, reason)
                elif reason:
                    self.waiting = operation
                    operation._update(Status.WAITING, reason)
                else:
                    operation._update(Status.SUCCEEDED)
        except Exception as failure:
            logger.exception("Cannot apply task result: %s", kind)
            self.error = _error_message(failure)
            operation._update(Status.FAILED, error=self.error)
        self.changed.emit()
        QTimer.singleShot(0, self, self.finished.emit)

    def resolve_waiting(self, reason: Reason | None, *, cancelled: bool) -> None:
        operation = self.waiting
        if operation is None:
            return
        if reason:
            operation._update(Status.WAITING, reason)
        else:
            self.waiting = None
            operation._update(Status.CANCELLED if cancelled else Status.SUCCEEDED)
        self.changed.emit()

    @Slot()
    def cancel(self) -> None:
        if self.job is not None and self.current is not None:
            self.job.cancelled.set()
            self.analysis_progress = -1.0
            self.current._update(Status.CANCELLING)
            self.changed.emit()
