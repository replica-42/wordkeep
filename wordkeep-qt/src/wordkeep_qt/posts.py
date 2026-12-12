"""Read Wordkeep's JSONL import format and retain the date written by the author."""

import json
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from wordkeep_backend import Post

_TIMESTAMP = re.compile(
    r"(?P<date>\d{4}-\d{2}-\d{2})(?:[ T](?:[01]\d|2[0-3]):[0-5]\d"
    r"(?::[0-5]\d(?:\.\d+)?)?(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)?)?",
    re.ASCII,
)


@dataclass(frozen=True, slots=True)
class BlogPost:
    post: Post
    created_at: str
    day: date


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
                    entry = _parse_record(line)
                    if entry.post.id in ids:
                        raise ValueError(f"博文 id「{entry.post.id}」重复。")
                except ValueError as error:
                    raise ValueError(f"第 {line_number} 行：{error}") from error
                ids.add(entry.post.id)
                posts.append(entry)
    except UnicodeError as error:
        raise ValueError("文件不是有效的 UTF-8 文本。") from error
    if not posts:
        raise ValueError("文件中没有博文。")
    return tuple(sorted(posts, key=lambda post: post.created_at, reverse=True))


def _parse_record(line: str) -> BlogPost:
    if not line.strip():
        raise ValueError("空行不是有效的博文记录。")
    try:
        row = json.loads(line)
    except json.JSONDecodeError as error:
        raise ValueError("JSON 格式无效。") from error
    if not isinstance(row, dict):
        raise ValueError("需要一个 JSON 对象。")
    post_id = row.get("id")
    if type(post_id) in (int, float) and abs(post_id) <= 2**53 - 1:
        if post_id == int(post_id):
            post_id = str(int(post_id))
    if not isinstance(post_id, str) or not post_id.strip():
        raise ValueError("id 必须是非空字符串或安全整数。")
    text = row.get("text", row.get("content"))
    if not isinstance(text, str) or not text.strip():
        raise ValueError("正文 text / content 不能为空。")
    created_at = row.get("created_at", row.get("create_at"))
    match = _TIMESTAMP.fullmatch(created_at) if isinstance(created_at, str) else None
    if match is None:
        raise ValueError("日期无效，请使用 YYYY-MM-DD 或 ISO 日期时间。")
    try:
        day = date.fromisoformat(match["date"])
    except ValueError as error:
        raise ValueError("日期无效，请检查年月日。") from error
    return BlogPost(Post(post_id, text), created_at, day)
