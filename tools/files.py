"""定位项目根目录，校验模型与许可文件的路径和内容。"""

import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def digest(path: Path) -> str:
    """计算文件内容的 SHA-256，返回与资源清单同格式的十六进制摘要。

    >>> path = Path(__file__)
    >>> digest(path) == hashlib.sha256(path.read_bytes()).hexdigest()
    True
    """
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def checked_path(root: Path, name: str) -> Path:
    """拼接资源路径，解析符号链接后若目标超出 root 则抛出 ValueError。

    >>> checked_path(ROOT, "tools/files.py").name
    'files.py'
    >>> checked_path(ROOT, "../outside.txt")
    Traceback (most recent call last):
        ...
    ValueError: resource escapes its directory: ../outside.txt
    """
    target = root / name
    if not target.resolve().is_relative_to(root.resolve()):
        raise ValueError(f"resource escapes its directory: {name}")
    return target
