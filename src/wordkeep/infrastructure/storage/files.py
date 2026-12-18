"""本地文件的 UTF-8 原文读取、独占访问和原子写入。"""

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


def atomic_write(path: Path, text: str | bytes) -> None:
    """在同目录写完再替换原文件，文本按 UTF-8 编码，图片及压缩包按原字节写入。"""
    stream = NamedTemporaryFile(mode="wb", dir=path.parent, delete=False)
    pending = Path(stream.name)
    try:
        with stream:
            stream.write(text.encode("utf-8") if isinstance(text, str) else text)
        pending.replace(path)
    finally:
        pending.unlink(missing_ok=True)


def read_text(path: Path) -> str:
    """直接解码原始字节，保留 BOM 和换行符以识别外部修改。"""
    return path.read_bytes().decode("utf-8")
