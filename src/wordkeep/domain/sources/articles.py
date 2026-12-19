"""定义普通文章的清单和重复判定规则。"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from types import MappingProxyType

from wordkeep.domain.sources.document import Document, DocumentOrigin


def normalize(text: str) -> str:
    r"""统一换行，保留原文缩进和段落，拒绝空白或二进制正文。

    >>> normalize("  一\r\n二\r三")
    '  一\n二\n三'
    """
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if not text.strip():
        raise ValueError("正文为空")
    if "\x00" in text:
        raise ValueError("正文包含二进制数据")
    return text


class ImportKind(StrEnum):
    """标记导入候选项的来源关系，供调用方决定默认选择和提示。"""

    NEW = "new"
    DUPLICATE = "duplicate"
    EXISTING = "existing"
    ERROR = "error"


@dataclass(frozen=True, slots=True)
class Candidate:
    """导入清单中的一行。只有来源和正文均为新增的行可以选择。"""

    title: str
    location: str
    article: Document | None
    kind: ImportKind
    detail: str = ""

    @classmethod
    def existing(cls, title: str, location: str) -> Candidate:
        """已导入的来源仅供核对，清单中没有可覆盖原文的候选项。"""
        return cls(title, location, None, ImportKind.EXISTING, "文件已在列表中")


@dataclass(frozen=True, slots=True)
class Batch:
    """扫描结果与跳过项统计。确认前不改变工作区。"""

    rows: tuple[Candidate, ...]
    skipped: Mapping[str, int]

    def __post_init__(self) -> None:
        """冻结扫描期间累积的跳过项统计。"""
        object.__setattr__(self, "skipped", MappingProxyType(dict(self.skipped)))

    @property
    def selected(self) -> frozenset[int]:
        """返回可导入的新文章行号，跳过重复来源、相同正文和错误项。"""
        return frozenset(
            i for i, row in enumerate(self.rows) if row.article is not None
        )

    def pick(self, selected: Iterable[int]) -> tuple[Document, ...]:
        """按扫描顺序取出本次选中的可用文章，提交时由工作区复核重复项。"""
        indices = set(selected)
        return tuple(
            row.article
            for i, row in enumerate(self.rows)
            if i in indices and row.article is not None
        )


class ArticleIndex:
    """在一次扫描内区分已有来源和不同来源的重复正文。"""

    def __init__(self, current: tuple[Document, ...]) -> None:
        """追加时索引现有文章，替换时从空集合开始。"""
        self._sources: set[tuple[Path, str]] = set()
        self._titles: dict[str, str] = {}
        for item in current:
            if item.origin.line is None:
                self._sources.add(item.origin.file_key)
                self._titles[item.post.text] = item.label

    def __contains__(self, source: DocumentOrigin) -> bool:
        """读取文件前检查路径和 ZIP 成员名，跳过已导入的来源。"""
        return source.file_key in self._sources

    def classify(self, article: Document) -> Candidate:
        """记录本次扫描的文件，标明正文相同的另一份文件名。"""
        if article.origin in self:
            return Candidate.existing(article.label, article.location)
        self._sources.add(article.origin.file_key)
        match = self._titles.get(article.post.text)
        if match is not None:
            return Candidate(
                article.label,
                article.location,
                None,
                ImportKind.DUPLICATE,
                f"正文与「{match}」相同",
            )
        self._titles[article.post.text] = article.label
        return Candidate(article.label, article.location, article, ImportKind.NEW)
