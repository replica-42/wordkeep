"""读写独立存放的 JSON 分区文件。"""

import json
from collections.abc import Mapping
from pathlib import Path

from wordkeep.infrastructure.storage.files import atomic_write


def read_section(path: Path) -> object:
    """解析一份兼容 UTF-8 BOM 的 JSON 分区。"""
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_sections(directory: Path, values: Mapping[str, object]) -> None:
    """先序列化全部分区，再按文件原子替换，避免编码失败导致部分写入。"""
    payloads = {}
    for name, value in values.items():
        if not name.isidentifier():
            raise ValueError(f"无效的分区名称：{name}")
        payloads[name] = json.dumps(value, ensure_ascii=False, allow_nan=False) + "\n"
    directory.mkdir(parents=True, exist_ok=True)
    for name, text in payloads.items():
        atomic_write(directory / f"{name}.json", text)
