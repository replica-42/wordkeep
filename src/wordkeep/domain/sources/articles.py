"""定义普通文章的来源、重复判定和合并规则。"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum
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


def merge_articles(
    current: tuple[Document, ...], additions: Iterable[Document]
) -> tuple[Document, ...]:
    """按原顺序追加文件，整批校验原文标识、文件来源和正文。"""
    result = (*current, *additions)
    if any(a.origin.line is not None for a in result):
        raise ValueError("逐行记录请通过记录文件导入。")
    if len({a.origin for a in result}) != len(result):
        raise ValueError("文件已导入，请先移除再添加。")
    if len({a.post.id for a in result}) != len(result):
        raise ValueError("文章标识重复。")
    if len({a.post.text for a in result}) != len(result):
        raise ValueError("文章正文重复。")
    return result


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
        """按扫描顺序取出本次选中的可用文章，工作区负责校验合计容量。"""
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
        self._sources = {a.origin for a in current}
        self._titles = {a.post.text: a.label for a in current}

    def __contains__(self, source: DocumentOrigin) -> bool:
        """读取文件前检查路径和 ZIP 成员名，跳过已导入的来源。"""
        return source in self._sources

    def classify(self, article: Document) -> Candidate:
        """记录本次扫描的文件，标明正文相同的另一份文件名。"""
        if article.origin in self:
            return Candidate.existing(article.label, article.location)
        self._sources.add(article.origin)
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
