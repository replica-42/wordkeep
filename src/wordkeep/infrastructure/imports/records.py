"""逐行解析 JSONL 和 NDJSON，保留原始时间和文件行号。"""

import json
import re
from datetime import datetime
from pathlib import Path

from wordkeep.domain.records import Record, ordered_records, record_id
from wordkeep.engines.analysis import Post

_TIMESTAMP = re.compile(
    r"\d{4}-\d{2}-\d{2}(?:[ T](?:[01]\d|2[0-3]):[0-5]\d"
    r"(?::[0-5]\d(?:\.\d+)?)?(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)?)?",
    re.ASCII,
)


def read_records(path: Path) -> tuple[Record, ...]:
    """读取 UTF-8 记录，逐行校验时间和正文，其他字段仅用于保留可用标识。"""
    posts = []
    ids: set[str] = set()
    try:
        with path.open(encoding="utf-8-sig") as stream:
            for line_number, line in enumerate(stream, 1):
                try:
                    entry = _parse_record(line, line_number, ids)
                except ValueError as error:
                    raise ValueError(f"第 {line_number} 行：{error}") from error
                ids.add(entry.post.id)
                posts.append(entry)
    except UnicodeError as error:
        raise ValueError("文件不是有效的 UTF-8 文本。") from error
    if not posts:
        raise ValueError("文件中没有记录。")
    return ordered_records(tuple(posts))


def _parse_record(line: str, line_number: int, used: set[str]) -> Record:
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
    for created_at in (row.get("created_at"), row.get("create_at")):
        if not isinstance(created_at, str) or not _TIMESTAMP.fullmatch(created_at):
            continue
        try:
            local = datetime.fromisoformat(created_at)
        except ValueError:
            continue
        clock = local.time() if len(created_at) > 10 else None
        post_id = record_id(row.get("id"), line_number, used)
        return Record(Post(post_id, text), created_at, local.date(), clock)
    raise ValueError(
        "日期 created_at / create_at 无效，请使用 YYYY-MM-DD 或 ISO 日期时间。"
    )
