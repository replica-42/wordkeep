"""用户配置与词表共用的文件锁和原子写入。"""

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile

from filelock import SoftFileLock, Timeout


@contextmanager
def file_lock(path: Path, *, timeout: float = 1.0) -> Iterator[None]:
    """独占指定锁文件，等待超时后向调用方报告文件正忙。"""
    lock = SoftFileLock(path)
    try:
        lock.acquire(timeout=timeout)
    except Timeout as exc:
        raise OSError(f"文件正在使用中：{path}") from exc
    try:
        yield
    finally:
        lock.release()


def atomic_write(path: Path, text: str) -> None:
    """在目标目录完成 UTF-8 写入后再替换原文件，逐字保留换行。"""
    stream = NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="", dir=path.parent, delete=False
    )
    pending = Path(stream.name)
    try:
        with stream:
            stream.write(text)
        pending.replace(path)
    finally:
        pending.unlink(missing_ok=True)
