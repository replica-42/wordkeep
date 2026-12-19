"""在工作台线程执行一次请求，让 HTTP 事件循环异步等待结果或用户确认。"""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from threading import Event
from typing import Any

from wordkeep.application import Operation, Status, WorkbenchAPI
from wordkeep.application.tasks import Dispatch

type Data = dict[str, Any]
type Progress = Callable[[int, int], Awaitable[None]]


@dataclass(frozen=True, slots=True)
class Focus:
    """窗口当前显示的全文标识和词语。每次查询时读取，沿用工作台的原文标识。"""

    document_id: str | None = None
    words: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Reply:
    """工具的结构化结果和可选图片，缩略图编码交给服务线程。"""

    data: Data
    image: bytes | None = None


@dataclass(frozen=True, slots=True)
class Pending:
    """操作结束或进入等待确认时，在工作台线程就地提取该次结果。"""

    operation: Operation
    finish: Callable[[], Reply]


class Bridge:
    """只传递当前请求的回调。断开连接时解除订阅，工作台继续管理已提交的任务。"""

    def __init__(
        self, api: WorkbenchAPI, post: Dispatch, focus: Callable[[], Focus] = Focus
    ) -> None:
        """由窗口提供工作台、线程投递函数和只读的阅读位置查询。"""
        self.api = api
        self.post = post
        self.focus = focus
        self.closed = Event()
        self._listeners: set[Callable[[], None]] = set()

    def close(self) -> None:
        """在窗口线程停止接收命令，释放正在等待的监听器。"""
        self.closed.set()
        for detach in tuple(self._listeners):
            detach()

    async def call[T](self, read: Callable[[], T]) -> T:
        """将一次同步读取或命令提交放到工作台线程。"""
        from concurrent.futures import Future

        result: Future[T] = Future()

        def invoke() -> None:
            """请求取消或窗口已关闭时丢弃尚未开始的工作。"""
            if not result.set_running_or_notify_cancel():
                return
            try:
                if self.closed.is_set():
                    raise ConnectionError("工作台连接已关闭")
                result.set_result(read())
            except Exception as error:
                result.set_exception(error)

        if self.closed.is_set():
            raise ConnectionError("工作台连接已关闭")
        self.post(invoke)
        return await asyncio.wrap_future(result)

    async def run(
        self, start: Callable[[], Reply | Pending], report: Progress
    ) -> Reply:
        """在提交时订阅，直到收到结果、等待确认或调用方停止等待。"""
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[Reply | tuple[int, int] | Exception] = asyncio.Queue()
        subscriptions: list[Callable[[], None]] = []

        def detach() -> None:
            """在工作台线程释放本次请求的全部订阅。"""
            self._listeners.discard(detach)
            while subscriptions:
                subscriptions.pop()()
            if self.closed.is_set() and not loop.is_closed():
                loop.call_soon_threadsafe(
                    queue.put_nowait, ConnectionError("服务已停止")
                )

        def begin() -> Reply | None:
            """捕获正在运行的那一次操作，进度只取同一任务号。"""
            pending = start()
            if isinstance(pending, Reply):
                return pending
            op = pending.operation
            if op.done or op.status == Status.WAITING:
                return pending.finish()

            def changed() -> None:
                """取回对应操作的终态，确认请求直接返回给调用方。"""
                if op.done or op.status == Status.WAITING:
                    detach()
                    try:
                        value: Reply | Exception = pending.finish()
                    except Exception as exc:
                        value = exc
                    loop.call_soon_threadsafe(queue.put_nowait, value)

            def progress() -> None:
                """工作台的全局变动中只转发匹配的有效进度。"""
                task = self.api.snapshot().task
                if task and task.id == op.task_id and task.total:
                    loop.call_soon_threadsafe(
                        queue.put_nowait, (task.completed, task.total)
                    )

            self._listeners.add(detach)
            subscriptions.extend(
                (op.changed.connect(changed), self.api.changed.connect(progress))
            )
            return None

        try:
            result = await self.call(begin)
            if result is not None:
                return result
            last = (0, 0)
            while True:
                event = await queue.get()
                if isinstance(event, Exception):
                    raise event
                if isinstance(event, Reply):
                    return event
                if event != last:
                    await report(*event)
                    last = event
        except Exception, asyncio.CancelledError:
            # 正常结束由 changed 在工作台线程退订，客户端中断时补做清理。
            if not self.closed.is_set():
                self.post(detach)
            raise
