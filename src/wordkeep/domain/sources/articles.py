"""定义普通文章的来源、重复判定和合并规则。"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from types import MappingProxyType

from wordkeep.engines.analysis import Post

MAX_FILES = 2_000
MAX_TEXT = 8_000_000
MAX_ARTICLE = 1_000_000

# 普通文件的成员名为空，ZIP 内同名但目录不同的文章各有独立来源。
type FileSource = tuple[Path, str]


@dataclass(frozen=True, slots=True)
class Article:
    """保存导入时的正文、文件名、展示路径和文件来源。分词只使用 post。"""

    post: Post
    title: str
    location: str
    source: FileSource


def normalize(text: str) -> str:
    r"""统一换行，保留原文缩进和段落，拒绝空白、二进制和超长正文。

    >>> normalize("  一\r\n二\r三")
    '  一\n二\n三'
    """
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if not text.strip():
        raise ValueError("正文为空")
    if "\x00" in text:
        raise ValueError("正文包含二进制数据")
    if len(text) > MAX_ARTICLE:
        raise ValueError("单篇正文超过 100 万字")
    return text


def merge_articles(
    current: tuple[Article, ...], additions: Iterable[Article]
) -> tuple[Article, ...]:
    """按原顺序追加文件，整批校验容量、原文标识、文件来源和正文。"""
    result = (*current, *additions)
    if len(result) > MAX_FILES or sum(len(a.post.text) for a in result) > MAX_TEXT:
        raise ValueError("工作区最多容纳 2,000 篇、共 800 万字，请减少选择。")
    if len({a.source for a in result}) != len(result):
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
    article: Article | None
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

    def pick(self, selected: Iterable[int]) -> tuple[Article, ...]:
        """按扫描顺序取出本次选中的可用文章，工作区负责校验合计容量。"""
        indices = set(selected)
        return tuple(
            row.article
            for i, row in enumerate(self.rows)
            if i in indices and row.article is not None
        )


class ArticleIndex:
    """在一次扫描内区分已有来源和不同来源的重复正文。"""

    def __init__(self, current: tuple[Article, ...]) -> None:
        """追加时索引现有文章，替换时从空集合开始。"""
        self._sources = {a.source for a in current}
        self._titles = {a.post.text: a.title for a in current}

    def __contains__(self, source: FileSource) -> bool:
        """读取文件前检查路径和 ZIP 成员名，跳过已导入的来源。"""
        return source in self._sources

    def classify(self, article: Article) -> Candidate:
        """记录本次扫描的文件，标明正文相同的另一份文件名。"""
        if article.source in self:
            return Candidate.existing(article.title, article.location)
        self._sources.add(article.source)
        match = self._titles.get(article.post.text)
        if match is not None:
            return Candidate(
                article.title,
                article.location,
                None,
                ImportKind.DUPLICATE,
                f"正文与「{match}」相同",
            )
        self._titles[article.post.text] = article.title
        return Candidate(article.title, article.location, article, ImportKind.NEW)
