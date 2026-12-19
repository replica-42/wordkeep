"""选择导入方式，按领域规则将文件内容组装成记录或待确认的文章清单。"""

from collections.abc import Callable, Sequence
from concurrent.futures import CancelledError
from contextlib import closing
from pathlib import Path
from threading import Event
from typing import Literal
from uuid import uuid4

from wordkeep.domain.sources import (
    ArticleIndex,
    Batch,
    Candidate,
    Document,
    DocumentOrigin,
    DocumentTime,
    ImportKind,
    external_id,
    normalize,
    ordered_records,
    record_id,
)
from wordkeep.engines.analysis import Post
from wordkeep.infrastructure.imports import (
    FORMATS,
    DocumentReader,
    iter_records,
    scan_files,
)

MAX_BATCH = 128 * 1024 * 1024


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


def read_records(path: Path) -> tuple[Document, ...]:
    """按原文件行号确定唯一标识，再按本地时间稳定倒序排列。"""
    records = []
    source = path.resolve()
    used: set[str] = set()
    for row in iter_records(path):
        identifier = external_id(row.identifier)
        key = record_id(identifier, row.line, used)
        used.add(key)
        records.append(
            Document(
                Post(key, row.text),
                DocumentOrigin(source, line=row.line, external_id=identifier),
                timestamp=DocumentTime(row.day, row.local_time, row.created_at),
            )
        )
    if not records:
        raise ValueError("文件中没有记录。")
    return ordered_records(tuple(records))


def read_articles(
    paths: Sequence[Path],
    current: tuple[Document, ...],
    cancel: Event,
    progress: Callable[[int, int], None],
) -> Batch:
    """返回供确认的清单。单篇错误记入对应行，取消或超限时放弃整次扫描。"""
    files, skipped = scan_files(paths, cancel)
    index = ArticleIndex(current)
    rows = []
    with closing(DocumentReader()) as reader:
        for i, entry in enumerate(files, 1):
            if cancel.is_set():
                raise CancelledError
            if i == 1 or i == len(files) or i % max(1, len(files) // 100) == 0:
                progress(i, len(files))
                if cancel.is_set():
                    raise CancelledError
            source = DocumentOrigin(*entry.source)
            if source in index:
                rows.append(Candidate.existing(entry.name, entry.location))
                continue
            try:
                body = normalize(reader.read(entry))
            except ValueError as error:
                rows.append(
                    Candidate(
                        entry.name, entry.location, None, ImportKind.ERROR, str(error)
                    )
                )
            else:
                article = Document(
                    Post(uuid4().hex, body),
                    source,
                    title=entry.name,
                    location=entry.location,
                )
                rows.append(index.classify(article))
            if reader.bytes_read > MAX_BATCH:
                raise ValueError("本次读取超过 128 MiB，请分批导入。")
    if cancel.is_set():
        raise CancelledError
    return Batch(tuple(rows), skipped)
