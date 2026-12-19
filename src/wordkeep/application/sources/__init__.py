"""导入带日期的记录和普通文章，处理追加、替换和移除。

import_kind(paths) 区分单份记录和普通文章。read_records(path) 为每行分配
独立的内部标识，按文件行序返回 Document 元组。read_articles(paths, current, cancel,
progress) 对照已有文章返回 Batch，按当前文件序号和总数报告进度。
两者都使用 Document 存放正文与来源，普通文件导入时 timestamp 为空。
SourceCommands.load 返回 Operation。需要选择文章时由 ImportReview 提供
清单和追加方式，确认后按原任务号及来源版本提交。
追加时跳过已在列表中的文件。正文相同的文章只保留第一篇，清单标明跳过原因。
要使用修改后的文件，先移除该文章再重新导入。

DocumentScope.search 返回 DocumentPage，documents 中的 DocumentHit 含片段与标识。
read 按标识返回 DocumentText 或 None。term_documents 复用分词命中关系，
excerpt 截取原文片段，供窗口与外部查询共同使用。

>>> from pathlib import Path
>>> import_kind([Path("记录.jsonl")])
'records'
>>> import_kind([Path("随笔.md"), Path("摘录.docx")])
'articles'
"""

from wordkeep.application.sources.commands import SourceCommands
from wordkeep.application.sources.confirmation import ImportReview
from wordkeep.application.sources.documents import (
    DocumentHit,
    DocumentPage,
    DocumentScope,
    DocumentText,
    excerpt,
    term_documents,
)
from wordkeep.application.sources.imports import (
    import_kind,
    read_articles,
    read_records,
)

__all__ = [
    "DocumentHit",
    "DocumentPage",
    "DocumentScope",
    "DocumentText",
    "ImportReview",
    "SourceCommands",
    "excerpt",
    "import_kind",
    "read_articles",
    "read_records",
    "term_documents",
]
