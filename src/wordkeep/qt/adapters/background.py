"""让文字试排和配色示例各自串行计算，完成后交回窗口线程。"""

import logging
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from time import perf_counter, process_time, thread_time
from typing import Any

from wordkeep.qt.adapters.dispatch import Dispatcher

logger = logging.getLogger(__name__)


class Previews:
    """每个预览位置只采用最后一次请求，统一在主线程提交结果。"""

    def __init__(self, dispatcher: Dispatcher) -> None:
        """文字试排独享线程，配色示例在资源载入后使用同一条队列。"""
        self._post = dispatcher.post
        self._text = ThreadPoolExecutor(max_workers=1, thread_name_prefix="text-mask")
        self._example = ThreadPoolExecutor(max_workers=1, thread_name_prefix="preview")
        self._requests: dict[str, Future[Any]] = {}
        self._closed = False

    @property
    def idle(self) -> bool:
        """所有预览是否已交付。"""
        return not self._requests

    def pending(self, name: str) -> bool:
        """判断指定位置是否在等待预览图。"""
        return name in self._requests

    def cancel(self, name: str) -> None:
        """取消排队中的任务，让已运行的请求在返回时失效。"""
        previous = self._requests.pop(name, None)
        if previous:
            previous.cancel()

    def submit[T](
        self,
        name: str,
        build: Callable[[], T],
        display: Callable[[T], None],
        failed: Callable[[str], None],
    ) -> None:
        """离开窗口线程计算，按请求身份核对后再交给视图。"""
        if self._closed:
            return
        self.cancel(name)
        submitted = perf_counter()

        def run() -> T:
            """在工作线程内测量计算阶段的实际耗时和 CPU 时间，排队单独计时。"""
            started = perf_counter()
            process_start, thread_start = process_time(), thread_time()
            try:
                return build()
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

        pool = self._text if name == "text" else self._example
        future = pool.submit(run)
        self._requests[name] = future

        def deliver() -> None:
            """只向界面提交同名请求中最新一次的预览结果或错误。"""
            if self._requests.get(name) is not future:
                return
            del self._requests[name]
            try:
                result = future.result()
            except Exception as exc:
                failed(str(exc))
            else:
                display(result)

        future.add_done_callback(lambda _: self._post(deliver))

    def shutdown(self) -> None:
        """释放线程前使所有排队回调失效。"""
        self._closed = True
        self._requests.clear()
        self._text.shutdown(cancel_futures=True)
        self._example.shutdown(cancel_futures=True)
