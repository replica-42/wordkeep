"""导入日期可选的记录和普通文章，处理追加、替换和移除。

validate_paths(paths) 校验所选文件或文件夹。read_records(path) 按行分配独立标识。
记录日期由各行提供。普通文章优先使用 Markdown 顶层 date，其次读取文件名日期。
read_batch(paths, current, cancel, progress) 对照所有已有原文返回 Batch，
按当前文件序号和总数报告进度。每份记录文件占一项，确认时展开为多篇原文。
SourceCommands.load 返回 Operation。需要选择文件时由 ImportReview 提供
清单和追加方式，确认后按原任务号及来源版本提交。
普通文章按来源和正文去重，清单标明跳过原因。追加记录时按实际路径和行号
跳过工作区已有的行，保留其他行中相同的正文。

DocumentScope.search 返回 DocumentPage，documents 中的 DocumentHit 含片段与标识。
read 按标识返回 DocumentText 或 None。term_documents 复用分词命中关系，
excerpt 截取原文片段，供窗口与外部查询共同使用。

>>> from pathlib import Path
>>> validate_paths([Path("记录.jsonl"), Path("随笔.md"), Path("摘录.docx")])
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
    read_batch,
    read_records,
    validate_paths,
)

__all__ = [
    "DocumentHit",
    "DocumentPage",
    "DocumentScope",
    "DocumentText",
    "ImportReview",
    "SourceCommands",
    "excerpt",
    "validate_paths",
    "read_batch",
    "read_records",
    "term_documents",
]
