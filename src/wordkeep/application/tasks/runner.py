"""串行管理工作台的前台任务，分离后台计算与所属线程的结果提交。"""

import logging
from collections.abc import Callable
from concurrent.futures import CancelledError, Executor, Future, ThreadPoolExecutor
from threading import Event
from typing import Any
from uuid import uuid4

from wordkeep.application.tasks.operations import (
    Changes,
    Operation,
    Reason,
    Status,
    Task,
)
from wordkeep.infrastructure.system import is_allocation_error

type Dispatch = Callable[[Callable[[], None]], None]
type Progress = Callable[[int, int], None]
type Work[T] = Callable[[Event, Progress], T]

logger = logging.getLogger(__name__)


def _message(error: Exception) -> str:
    """将内存分配失败转成可操作的提示，为无消息的异常提供日志指引。"""
    if is_allocation_error(error):
        return "可用内存不足。请关闭一些占用内存较多的应用后重试。"
    return str(error) or "操作失败，请查看日志。"


class TaskRunner:
    """管理一个活动请求。等待确认也占用任务号，终态释放后才可再次提交。"""

    def __init__(
        self,
        *,
        workspace_id: str | None = None,
        dispatch: Dispatch | None = None,
        executor: Executor | None = None,
    ) -> None:
        """默认在调用线程执行。指定 dispatch 后由线程池计算，回调投递到所属线程。

        workspace_id 用于区分工作台，省略时自动生成。
        dispatch 应排队接收无参回调。可注入由外部管理的执行器以控制任务执行。
        """
        if executor is not None and dispatch is None:
            raise ValueError("后台执行器需要提供所属线程的回调投递函数")
        self._owned = (
            ThreadPoolExecutor(max_workers=1)
            if dispatch is not None and executor is None
            else None
        )
        self._executor = executor if executor is not None else self._owned
        self._dispatch = dispatch or (lambda call: call())
        self._future: Future[Any] | None = None
        self._workspace_id = workspace_id or uuid4().hex
        self._number = 0
        self._stop = Event()
        self._counts = (0, 0)
        self.current: Operation | None = None
        self.closing = False
        self._closed = False
        self.changed = Changes()
        self.error = ""

    def _next_id(self) -> str:
        """将序号限定在当前工作台，重开后旧请求无法匹配新任务。"""
        self._number += 1
        return f"{self._workspace_id}:{self._number}"

    @property
    def closed(self) -> bool:
        """已经开始最终清理，重复调用 shutdown 时可跳过资源释放。"""
        return self._closed

    @property
    def task(self) -> Task | None:
        """获取当前任务快照，取消后立即隐藏历史进度。"""
        op = self.current
        if op is None:
            return None
        assert op.task_id is not None
        completed, total = self._counts
        return Task(
            op.task_id,
            op.kind,
            op.status,
            completed / total if total else None,
            op.status == Status.RUNNING
            and op.kind in ("analyze", "annual", "generate", "import", "append"),
            completed,
            total,
        )

    def fail(self, error: Exception) -> Operation:
        """记录同步操作的错误，同时保留原工作区。"""
        self.error = _message(error)
        self.changed.emit()
        return Operation.failed(self.error)

    def prompt(self, kind: str, reason: Reason) -> Operation:
        """为无需后台计算的确认请求分配任务号。"""
        if self.closing or self.current:
            return Operation.blocked(Reason.CLOSING if self.closing else Reason.BUSY)
        request = Operation(
            Status.WAITING, task_id=self._next_id(), kind=kind, reason=reason
        )
        self.current = request
        self.error = ""
        self.changed.emit()
        return request

    def start[T](
        self, kind: str, work: Work[T], apply: Callable[[T], Reason | None]
    ) -> Operation:
        """以独立的取消信号执行 work，回到所属线程后由 apply 校验并提交结果。

        kind 标识任务类型。work 接收取消事件和进度回调，返回值交给 apply。
        apply 返回 None 表示提交成功，返回 REVISION_CHANGED 表示版本已过期，
        返回其他 Reason 时等待确认。调用方可通过返回的 Operation 订阅状态。

        >>> jobs = TaskRunner()
        >>> results = []
        >>> op = jobs.start("analyze", lambda stop, report: 3, results.append)
        >>> op.status is Status.SUCCEEDED, results, jobs.current
        (True, [3], None)
        >>> jobs.shutdown()
        """
        if self.closing:
            return Operation.blocked(Reason.CLOSING)
        if self.current:
            return Operation.blocked(self.current.reason or Reason.BUSY)
        op = Operation(Status.RUNNING, task_id=self._next_id(), kind=kind)
        self.current = op
        self.error = ""
        stop = self._stop = Event()

        def report(completed: int, total: int) -> None:
            """将工作线程上报的进度交给工作台所属线程处理。"""

            def deliver() -> None:
                """仅更新仍在运行的同一任务，忽略取消后到达的进度。"""
                if self.current is op and op.status == Status.RUNNING:
                    self._counts = completed, total
                    self.changed.emit()

            self._dispatch(deliver)

        def execute() -> T:
            """排队期间若已收到取消信号，跳过实际计算。"""
            if stop.is_set():
                raise CancelledError
            return work(stop, report)

        def finish(future: Future[T]) -> None:
            """在所属线程核对任务身份和取消状态，再提交结果或等待用户确认。"""
            # 用户可能已经关窗，或在工作完成和回调执行之间请求取消。
            if self.current is not op:
                return
            self._future = None
            if stop.is_set():
                self.settle(Status.CANCELLED)
                return
            try:
                reason = apply(future.result())
            except CancelledError:
                self.settle(Status.CANCELLED)
            except Exception as exc:
                logger.exception("任务执行失败 %s", kind)
                self.settle(Status.FAILED, error=_message(exc))
            else:
                if reason == Reason.REVISION_CHANGED:
                    self.settle(Status.BLOCKED, reason)
                elif reason is not None:
                    self.settle(Status.WAITING, reason)
                else:
                    self.settle(Status.SUCCEEDED)

        if self._executor is None:
            self.changed.emit()
            future: Future[T] = Future()
            try:
                future.set_result(execute())
            except Exception as exc:
                future.set_exception(exc)
            finish(future)
        else:
            try:
                future = self._executor.submit(execute)
            except Exception as exc:
                self.settle(Status.FAILED, error=_message(exc))
            else:
                self._future = future
                self.changed.emit()
                future.add_done_callback(lambda f: self._dispatch(lambda: finish(f)))
        return op

    def settle(
        self, status: Status, reason: Reason | None = None, *, error: str = ""
    ) -> Operation:
        """继续等待下一次确认或完成当前请求，通知前释放已结束的任务。"""
        op = self.current
        assert op is not None
        self.error = error
        self._counts = 0, 0
        if status != Status.WAITING:
            self.current = None
        op.update(status, reason, error)
        self.changed.emit()
        return op

    def supersede_aggregation(self) -> None:
        """新范围取代旧汇总。停止旧计算，已投递的回调由任务身份检查丢弃。"""
        if self.current is None or self.current.kind != "aggregate":
            return
        self._stop.set()
        future, self._future = self._future, None
        if future is not None:
            future.cancel()
        self.settle(Status.BLOCKED, Reason.REVISION_CHANGED)

    def cancel(self, task_id: str | None = None) -> Operation:
        """只取消匹配且允许中断的任务，等待结束回调再释放任务。"""
        task, op = self.task, self.current
        if not task or not task.cancellable or task_id not in (None, task.id):
            return Operation.blocked(Reason.NOT_CANCELLABLE)
        assert op is not None
        self._stop.set()
        self._counts = 0, 0
        op.update(Status.CANCELLING)
        self.changed.emit()
        return op

    def begin_close(self) -> None:
        """停止接收新请求，通知计算取消，允许宿主等待最后的结果回调。"""
        self.closing = True
        self._stop.set()
        if self.current and self.current.status == Status.RUNNING:
            self._counts = 0, 0
            self.current.update(Status.CANCELLING)
            self.changed.emit()

    def shutdown(self) -> None:
        """停止接收任务，等待已启动的计算退出，丢弃尚未提交的结果。"""
        if self._closed:
            return
        self._closed = self.closing = True
        self._stop.set()
        future, self._future = self._future, None
        if future is not None and not future.cancel():
            try:
                future.result()
            except Exception:
                logger.debug("退出时忽略已取消的计算结果", exc_info=True)
        if self._owned is not None:
            self._owned.shutdown()
        if self.current:
            self.settle(Status.CANCELLED)
        else:
            self.changed.emit()
