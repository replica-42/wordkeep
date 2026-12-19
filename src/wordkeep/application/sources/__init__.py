"""导入日期可选的记录和普通文章，处理追加、替换和移除。

validate_paths(paths) 校验所选文件或文件夹。记录文件直接选择，目录和 ZIP 递归
读取普通文章。read_records(path) 按行构造原文。解析器提供 SourceTime 时，
应用层将其转换为 DocumentTime，保留原始时间与精度。
read_batch(paths, current, cancel, progress) 对照所有已有原文返回 Batch，
按当前文件序号和总数报告进度。每份记录文件占一项，确认时展开为多篇原文。
普通文章每批累计读取上限为 128 MiB，容量按字节计量，篇数与字数无需另设上限。
SourceCommands.load 返回 Operation。需要选择文件时由 ImportReview 提供
清单和追加方式，确认后按原任务号及来源版本提交。传 confirmed=True 时，
读取完成后核对版本并提交全部可用项。on_batch 在所属线程接收本批扫描结果。

普通文章按实际路径与 ZIP 成员名识别来源，正文相同只保留首篇。追加记录时按实际
路径和行号跳过工作区已有的行，保留其他行中相同的正文。每篇新原文独立分配 Post.id，
外部标识可重复或缺省。追加和筛选保留已有标识，移除后重新导入会获得新标识。

DocumentScope.search 返回 DocumentPage，documents 中的 DocumentHit 含片段与标识。
标题和日期独立可选。read 按标识返回 DocumentText 或 None。
literal_pattern 按字面编译查询，窗口与外部查询的正文匹配都忽略大小写。
term_documents 复用分词命中关系，excerpt 截取原文片段，供窗口与外部查询共同使用。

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
    literal_pattern,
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
    "literal_pattern",
    "validate_paths",
    "read_batch",
    "read_records",
    "term_documents",
]
