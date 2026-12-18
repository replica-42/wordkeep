"""将窗口内可被替代的预览请求交给单独的工作线程。"""

from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any

from wordkeep.qt.adapters.dispatch import Dispatcher


class Previews:
    """每个预览位置只采用最后一次请求，统一在主线程提交结果。"""

    def __init__(self, dispatcher: Dispatcher) -> None:
        """用单线程复用蒙版样例的排版缓存。"""
        self._post = dispatcher.post
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="preview")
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
        future = self._pool.submit(build)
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
        self._pool.shutdown(cancel_futures=True)
