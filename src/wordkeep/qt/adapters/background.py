"""在窗口线程合并预览请求，后台计算和回收，按请求身份交付结果。"""

import logging
from collections import Counter
from collections.abc import Callable
from concurrent.futures import CancelledError, Future, ThreadPoolExecutor
from threading import Event
from time import perf_counter, process_time, thread_time

from wordkeep.qt.adapters.dispatch import Dispatcher

logger = logging.getLogger(__name__)


class Previews:
    """每个位置只保留最新请求，旧排版退出期间可并行启动下一份排版。"""

    def __init__(self, dispatcher: Dispatcher) -> None:
        """文字试排独享线程。示例的两个工作线程各自管理一次性进程。"""
        self._post = dispatcher.post
        self._text = ThreadPoolExecutor(max_workers=1, thread_name_prefix="text-mask")
        self._example = ThreadPoolExecutor(max_workers=2, thread_name_prefix="preview")
        self._requests: dict[str, Event] = {}
        self._active: Counter[str] = Counter()
        self._waiting: dict[str, Callable[[], None]] = {}
        self._closed = False
        self._on_drained: Callable[[], None] | None = None

    @property
    def idle(self) -> bool:
        """当前界面需要的预览都已交付，失效任务可以仍在回收。"""
        return not self._requests

    @property
    def drained(self) -> bool:
        """所有后台调用都已退出，包括已取消的任务。"""
        return not any(self._active.values())

    def pending(self, name: str) -> bool:
        """判断指定位置是否在等待预览图。"""
        return name in self._requests

    def cancel(self, name: str) -> None:
        """丢弃尚未提交的请求，通知已运行的计算退出并撤销交付资格。"""
        self._waiting.pop(name, None)
        previous = self._requests.pop(name, None)
        if previous:
            previous.set()

    def submit[T](
        self,
        name: str,
        build: Callable[[Event], T],
        display: Callable[[T], None],
        failed: Callable[[str], None],
    ) -> None:
        """在窗口线程提交。每次独立的取消事件也标识这次请求，避免重选误用。"""
        if self._closed:
            return
        self.cancel(name)
        stop = self._requests[name] = Event()
        submitted = perf_counter()

        def run() -> T:
            """在工作线程内测量计算阶段的实际耗时和 CPU 时间，排队单独计时。"""
            if stop.is_set():
                raise CancelledError
            started = perf_counter()
            process_start, thread_start = process_time(), thread_time()
            try:
                return build(stop)
            finally:
                finished = perf_counter()
                logger.log(
                    logging.WARNING if finished - submitted >= 1 else logging.INFO,
                    "预览任务 %s 排队=%.1fms 计算=%.1fms 进程CPU=%.1fms 线程CPU=%.1fms",
                    name,
                    (started - submitted) * 1000,
                    (finished - started) * 1000,
                    (process_time() - process_start) * 1000,
                    (thread_time() - thread_start) * 1000,
                )

        def deliver(future: Future[T]) -> None:
            """在所属线程释放名额，只有最新请求有权更新缓存、画面和错误。"""
            self._active[name] -= 1
            if self._closed:
                if self.drained and self._on_drained:
                    notify, self._on_drained = self._on_drained, None
                    notify()
                return
            if waiting := self._waiting.pop(name, None):
                waiting()
            if self._requests.get(name) is not stop:
                return
            del self._requests[name]
            try:
                result = future.result()
            except Exception as exc:
                logger.exception("预览任务 %s 失败", name)
                failed(str(exc))
            else:
                display(result)

        def start() -> None:
            """只有名额可用时才交给执行器，避免积压失效的蒙版字节。"""
            pool = self._text if name == "text" else self._example
            future = pool.submit(run)
            self._active[name] += 1
            future.add_done_callback(lambda f: self._post(lambda: deliver(f)))

        if self._active[name] < (2 if name == "example" else 1):
            start()
        else:
            self._waiting[name] = start

    def close(self, drained: Callable[[], None] | None = None) -> None:
        """撤销全部请求。仍有工作时，最后一个任务回收后在窗口线程通知。"""
        self._closed = True
        self._on_drained = drained if not self.drained else None
        for name in tuple(self._requests):
            self.cancel(name)

    def shutdown(self) -> None:
        """宿主销毁投递器前收回所有工作线程，也覆盖直接退出和启动失败。"""
        self.close()
        self._text.shutdown(cancel_futures=True)
        self._example.shutdown(cancel_futures=True)
