"""Read Wordkeep's JSONL import format and retain the date written by the author."""

import json
import re
from dataclasses import dataclass
from datetime import date, datetime, time
from pathlib import Path

from wordkeep_backend import Post

_TIMESTAMP = re.compile(
    r"\d{4}-\d{2}-\d{2}(?:[ T](?:[01]\d|2[0-3]):[0-5]\d"
    r"(?::[0-5]\d(?:\.\d+)?)?(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)?)?",
    re.ASCII,
)


@dataclass(frozen=True, slots=True)
class BlogPost:
    post: Post
    created_at: str
    day: date
    local_time: time | None = None


@dataclass(frozen=True, slots=True)
class AnalysisRange:
    start: date
    end: date
    hour: int | None = None


def read_posts(path: Path) -> tuple[BlogPost, ...]:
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
    # Keep the author's local day and clock. Equal timestamps retain file order.
    posts.sort(key=lambda p: (p.day, p.local_time or time.min), reverse=True)
    return tuple(posts)


def _post_id(value: object, line_number: int, used: set[str]) -> str:
    """Keep existing references when available and give every row its own key."""
    if type(value) is int or isinstance(value, float) and value.is_integer():
        value = str(int(value))
    if isinstance(value, str) and value.strip() and value not in used:
        return value
    key = f"line:{line_number}"
    while key in used:
        key = "_" + key
    return key


def _parse_record(line: str, line_number: int, used: set[str]) -> BlogPost:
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
        post_id = _post_id(row.get("id"), line_number, used)
        return BlogPost(Post(post_id, text), created_at, local.date(), clock)
    raise ValueError(
        "日期 created_at / create_at 无效，请使用 YYYY-MM-DD 或 ISO 日期时间。"
    )
