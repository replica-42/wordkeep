"""为一次蒙版示例排版独占子进程，取消时一并回收进程和通信管道。"""

import logging
from collections.abc import Callable
from concurrent.futures import CancelledError
from multiprocessing import get_context
from multiprocessing.connection import Connection
from threading import Event

from wordkeep.engines.cloud import GlyphRenderer
from wordkeep.infrastructure.system import watch_parent_exit

type Build = Callable[[], GlyphRenderer | None]


class _PreviewLog(logging.Handler):
    """由父进程统一写日志，保留子进程内测量的排版和字形耗时。"""

    def __init__(self, output: Connection) -> None:
        """绑定本次预览专用的输出端。"""
        super().__init__()
        self.output = output

    def emit(self, record: logging.LogRecord) -> None:
        """只传递可序列化的日志字段。"""
        self.output.send((record.name, record.levelno, self.format(record)))


def _worker(output: Connection, build: Build) -> None:
    """只读取本次输入，返回准备好换色的字形，不接触窗口或共享缓存。"""
    watch_parent_exit()
    with output:
        logger = logging.getLogger("wordkeep")
        logger.setLevel(logging.INFO)
        logger.propagate = False
        logger.addHandler(_PreviewLog(output))
        try:
            output.send(build())
        except Exception:
            logger.exception("蒙版示例排版失败")
            raise


def prepare_in_process(build: Build, cancelled: Event) -> GlyphRenderer | None:
    """在后台线程启动和回收一次排版。每次调用独享管道，终止互不影响。"""
    if cancelled.is_set():
        raise CancelledError
    context = get_context("spawn")
    reader, writer = context.Pipe(duplex=False)
    with reader, writer:
        process = context.Process(target=_worker, args=(writer, build))
        try:
            process.start()
            # 父端释放写口，子进程异常退出时接收端也能读到 EOF。
            writer.close()
            while not cancelled.is_set():
                if not reader.poll(0.02):
                    continue
                message = reader.recv()
                if message is None or isinstance(message, GlyphRenderer):
                    return message
                name, level, text = message
                logging.getLogger(name).log(level, "%s", text)
            raise CancelledError
        except EOFError as exc:
            raise RuntimeError("蒙版示例排版进程意外退出") from exc
        finally:
            if process.pid is not None:
                if cancelled.is_set() and process.is_alive():
                    process.terminate()
                process.join(timeout=1)
                if process.is_alive():
                    process.kill()
                    process.join()
            process.close()
