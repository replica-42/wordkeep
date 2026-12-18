"""从本地文件读取带日期的记录或普通文章。"""

from collections.abc import Sequence
from pathlib import Path
from typing import Literal

from .articles import FORMATS, read_articles
from .records import read_records

__all__ = ["import_kind", "read_articles", "read_records"]


def import_kind(paths: Sequence[Path]) -> Literal["records", "articles"]:
    """按扩展名区分单份记录文件和可混合选择的文章、目录、压缩包。"""
    if not paths:
        raise ValueError("请选择本地文件或文件夹。")
    extensions = {p.suffix.lower() for p in paths if not p.is_dir()}
    if extensions & {".jsonl", ".ndjson"}:
        if len(paths) == 1:
            return "records"
        raise ValueError("每次打开一份 JSONL 或 NDJSON，普通文章请单独导入。")
    if not extensions <= FORMATS | {".zip"}:
        raise ValueError("不支持的文章格式。")
    return "articles"
