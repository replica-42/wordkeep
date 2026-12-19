"""逐行解析 JSONL 和 NDJSON，保留原始时间和文件行号。"""

import json
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from wordkeep.infrastructure.imports.dates import SourceTime, parse_time


@dataclass(frozen=True, slots=True)
class RecordFields:
    """单行记录的原始标识、正文、可选时间和原始行号。"""

    line: int
    identifier: object
    text: str
    timestamp: SourceTime | None


def iter_records(path: Path) -> Iterator[RecordFields]:
    """按文件顺序逐行解析 UTF-8 记录，错误信息标明原始行号。

    省略两个日期字段时保留为无日期。日期和小时采用原文所在时区的当地时间。

    >>> from tempfile import TemporaryDirectory
    >>> with TemporaryDirectory() as folder:
    ...     path = Path(folder) / "记录.jsonl"
    ...     row = {"create_at": "2025-04-01T00:15+08:00", "content": "夜读"}
    ...     _ = path.write_text(json.dumps(row), encoding="utf-8")
    ...     (entry,) = iter_records(path)
    ...     stamp = entry.timestamp
    ...     entry.line, entry.identifier, stamp.raw, stamp.local_time.hour
    (1, None, '2025-04-01T00:15+08:00', 0)
    """
    with path.open(encoding="utf-8-sig") as stream:
        try:
            for line_number, line in enumerate(stream, 1):
                try:
                    fields = _parse_record(line, line_number)
                except ValueError as error:
                    raise ValueError(f"第 {line_number} 行：{error}") from error
                yield fields
        except UnicodeError as error:
            raise ValueError("文件不是有效的 UTF-8 文本。") from error


def _parse_record(line: str, line_number: int) -> RecordFields:
    """从单行 JSON 选择有效正文和时间字段，保留可选的原始标识。"""
    if not line.strip():
        raise ValueError("请删除空行，每行保留一条记录。")
    try:
        row = json.loads(line)
    except json.JSONDecodeError as error:
        raise ValueError("JSON 格式无效。") from error
    if not isinstance(row, dict):
        raise ValueError("需要一个 JSON 对象。")
    for text in (row.get("text"), row.get("content")):
        if isinstance(text, str) and text.strip():
            break
    else:
        raise ValueError("正文 text / content 必须是非空字符串。")
    return RecordFields(line_number, row.get("id"), text, _record_time(row))


def _record_time(row: dict[str, object]) -> SourceTime | None:
    """保留别名兼容性。优先采用有效的 created_at，其次采用有效的 create_at。"""
    if "created_at" not in row and "create_at" not in row:
        return None
    for key in ("created_at", "create_at"):
        if key in row:
            try:
                return parse_time(row[key])
            except ValueError:
                continue
    raise ValueError(
        "日期 created_at / create_at 无效，请使用 YYYY-MM-DD 或 ISO 日期时间。"
        "没有日期时请省略日期字段。"
    )
