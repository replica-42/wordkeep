"""按文件读取原文，把普通文章与逐行记录放入同一份导入清单。"""

from collections.abc import Callable, Sequence
from concurrent.futures import CancelledError
from contextlib import closing
from pathlib import Path
from threading import Event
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
)
from wordkeep.engines.analysis import Post
from wordkeep.infrastructure.imports import (
    FORMATS,
    DocumentFile,
    DocumentReader,
    SourceTime,
    iter_records,
    scan_files,
)

MAX_BATCH = 128 * 1024 * 1024
RECORD_FORMATS = {".jsonl", ".ndjson"}
IMPORT_FORMATS = FORMATS | RECORD_FORMATS | {".zip"}


def validate_paths(paths: Sequence[Path]) -> None:
    """直接选择的文件可混合使用所有支持的格式，目录按普通文档扫描。"""
    if not paths:
        raise ValueError("请选择本地文件或文件夹。")
    for path in paths:
        if not path.is_dir() and path.suffix.lower() not in IMPORT_FORMATS:
            raise ValueError(f"不支持的文件格式：{path.name}")


def _document_time(stamp: SourceTime | None) -> DocumentTime | None:
    """将外部日期转换为领域时间，保留原始日期精度。"""
    return DocumentTime(stamp.day, stamp.local_time, stamp.raw) if stamp else None


def read_records(
    path: Path, *, cancel: Event | None = None, existing: set[int] | None = None
) -> tuple[Document, ...]:
    """按文件行序读取记录，追加时跳过同一文件中仍在工作区的行。"""
    records = []
    source = path.resolve()
    count = 0
    for row in iter_records(path):
        if cancel and cancel.is_set():
            raise CancelledError
        count += 1
        if existing and row.line in existing:
            continue
        records.append(
            Document(
                Post(uuid4().hex, row.text),
                DocumentOrigin(
                    source, line=row.line, external_id=external_id(row.identifier)
                ),
                timestamp=_document_time(row.timestamp),
            )
        )
    if not count:
        raise ValueError("文件中没有记录。")
    return tuple(records)


def read_batch(
    paths: Sequence[Path],
    current: tuple[Document, ...],
    cancel: Event,
    progress: Callable[[int, int], None],
) -> Batch:
    """每个直接选中的记录文件作为一项。单项错误留在清单，取消时放弃整批。"""
    files, skipped = scan_files(paths, cancel)
    index = ArticleIndex(current)
    existing: dict[Path, set[int]] = {}
    for item in current:
        if item.origin.line is not None:
            existing.setdefault(item.origin.path, set()).add(item.origin.line)
    seen: set[Path] = set()

    def candidate(entry: DocumentFile, reader: DocumentReader) -> Candidate:
        """记录按文件与行号检查来源，普通文章额外检查正文。"""
        if entry.error:
            raise ValueError(entry.error)
        if entry.info is None and entry.path.suffix.lower() not in IMPORT_FORMATS:
            raise ValueError("不支持的文件格式")
        source = DocumentOrigin(*entry.source)
        if entry.path.suffix.lower() in RECORD_FORMATS and entry.info is None:
            if source.path in seen:
                return Candidate.existing(entry.name, entry.location)
            records = read_records(
                entry.path, cancel=cancel, existing=existing.get(source.path)
            )
            seen.add(source.path)
            if not records:
                return Candidate.existing(entry.name, entry.location)
            return Candidate(entry.name, entry.location, records, ImportKind.NEW)
        if source in index:
            return Candidate.existing(entry.name, entry.location)
        body, stamp = reader.read_fields(entry)
        article = Document(
            Post(uuid4().hex, normalize(body)),
            source,
            title=entry.name,
            timestamp=_document_time(stamp),
            location=entry.location,
        )
        return index.classify(article)

    rows = []
    with closing(DocumentReader()) as reader:
        for i, entry in enumerate(files, 1):
            if cancel.is_set():
                raise CancelledError
            if i == 1 or i == len(files) or i % max(1, len(files) // 100) == 0:
                progress(i, len(files))
                if cancel.is_set():
                    raise CancelledError
            try:
                rows.append(candidate(entry, reader))
            except (ValueError, OSError) as error:
                rows.append(
                    Candidate(
                        entry.name, entry.location, (), ImportKind.ERROR, str(error)
                    )
                )
            if reader.bytes_read > MAX_BATCH:
                raise ValueError("本次读取超过 128 MiB，请分批导入。")
    if cancel.is_set():
        raise CancelledError
    return Batch(tuple(rows), skipped)
