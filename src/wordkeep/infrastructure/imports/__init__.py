"""从用户选择的文件中提取记录字段、文档正文和图片数据。

逐行记录
    iter_records(path) 逐行读取 UTF-8 JSONL 或 NDJSON，产出 RecordFields。
    每行需要 text 或 content。id 和日期字段 created_at 或 create_at 均可省略。
    timestamp 为 SourceTime 或 None。raw 保留原始时间，day 与 local_time 沿用
    原文当地时间。只有日期时 local_time 为 None。标识分配和排序由调用方完成。

普通文档
    FORMATS 列出能直接提取正文的文档扩展名，使用带点的小写形式。
    scan_files(paths, cancel) 递归扫描目录与 ZIP，返回
    DocumentFile 列表和跳过原因计数。DocumentReader.read_fields(entry) 返回
    正文和可选的 SourceTime。Markdown 顶层 date 优先，其次采用文件名开头的
    YYYY-MM-DD。DocumentReader.read(entry) 只返回正文。
    bytes_read 记录累计字节数。使用 contextlib.closing 管理批次内的 ZIP。
    已有文件字节时可直接使用 extract(suffix, data)。

    >>> extract(".txt", "拾言".encode("utf-8-sig"))
    '拾言'

图片
    read_image(path) 校验 PNG、JPEG、BMP 或 WebP 图片并完整解码，
    按顺序返回像素宽度、像素高度和原始文件字节。
"""

from wordkeep.infrastructure.imports.articles import (
    FORMATS,
    DocumentFile,
    DocumentReader,
    extract,
    scan_files,
)
from wordkeep.infrastructure.imports.dates import SourceTime
from wordkeep.infrastructure.imports.images import read_image
from wordkeep.infrastructure.imports.records import RecordFields, iter_records

__all__ = [
    "FORMATS",
    "DocumentFile",
    "DocumentReader",
    "RecordFields",
    "SourceTime",
    "extract",
    "iter_records",
    "read_image",
    "scan_files",
]
