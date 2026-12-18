"""按分区读取和合并用户配置。"""

import json
from pathlib import Path
from typing import Any

from wordkeep.infrastructure.storage.files import atomic_write, file_lock


def read_config(path: Path) -> dict[str, Any]:
    """读取整个配置文件，校验已知分区的结构，保留其他字段。"""
    try:
        value = json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return {}
    if not isinstance(value, dict) or any(
        not isinstance(value.get(key, {}), dict) for key in ("analysis", "runtime")
    ):
        raise ValueError(f"应用配置格式无效：{path}")
    return value


def update_config(path: Path, section: str, changes: dict[str, object]) -> None:
    """锁内重读并合并指定分区，最后原子替换原文件。

    >>> from tempfile import TemporaryDirectory
    >>> with TemporaryDirectory() as folder:
    ...     path = Path(folder) / "config.json"
    ...     update_config(path, "analysis", {"min_occurrences": 3})
    ...     update_config(path, "runtime", {"log_level": "INFO"})
    ...     read_config(path)["analysis"]
    {'min_occurrences': 3}
    """
    with file_lock(path.with_suffix(".lock")):
        config = read_config(path)
        target = config.setdefault(section, {})
        target.update(changes)
        if section == "analysis":
            target.pop("batch_size", None)
            target.pop("dictionary_path", None)
            target.pop("stopwords_path", None)
        atomic_write(
            path,
            json.dumps(config, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        )
