"""定义普通文章的来源、重复判定和合并规则。"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from enum import StrEnum
from pathlib import Path
from types import MappingProxyType
from uuid import uuid4

from wordkeep.engines.analysis import Post

MAX_FILES = 2_000
MAX_TEXT = 8_000_000
MAX_ARTICLE = 1_000_000

# 普通文件的成员名为空，ZIP 内同名但目录不同的文章各有独立来源。
type FileSource = tuple[Path, str]


@dataclass(frozen=True, slots=True)
class Article:
    """保留标题和来源，分词时仅传递 post。粘贴的文章没有文件来源。"""

    post: Post
    title: str
    location: str = ""
    source: FileSource | None = None
    custom_title: str = ""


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


def pasted(title: str, text: str, original: Article | None = None) -> Article:
    r"""创建或修改粘贴文章，未填写标题时取首个非空行的前 80 个字。

    >>> page = pasted("", "  清晨\n读书")
    >>> page.title, pasted("随笔", page.post.text, page).post == page.post
    ('清晨', True)
    """
    if original is not None and original.source is not None:
        raise ValueError("文件文章请从原文件更新")
    text = normalize(text)
    title = title.strip()
    name = title or text.lstrip().split("\n", 1)[0][:80].strip()
    key = original.post.id if original else uuid4().hex
    return Article(Post(key, text), name, custom_title=title)


def merge_articles(
    current: tuple[Article, ...], changes: Iterable[Article]
) -> tuple[Article, ...]:
    """按标识原位更新，新增文章依次追加，整批通过容量校验后返回。"""
    items = {item.post.id: item for item in current}
    items.update((item.post.id, item) for item in changes)
    result = tuple(items.values())
    if len(result) > MAX_FILES or sum(len(a.post.text) for a in result) > MAX_TEXT:
        raise ValueError("工作区最多容纳 2,000 篇、共 800 万字，请减少选择。")
    return result


class ImportKind(StrEnum):
    """标记导入候选项的来源关系，供调用方决定默认选择和提示。"""

    NEW = "new"
    DUPLICATE = "duplicate"
    UPDATE = "update"
    UNCHANGED = "unchanged"
    ERROR = "error"


@dataclass(frozen=True, slots=True)
class Candidate:
    """导入清单中的一行。已导入且未修改的来源和读取失败的项不可选择。"""

    title: str
    location: str
    article: Article | None
    kind: ImportKind
    detail: str = ""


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
        """默认仅选择新内容，同源更新和重复正文需要显式选择。"""
        return frozenset(
            i for i, row in enumerate(self.rows) if row.kind == ImportKind.NEW
        )

    def merge(
        self, current: tuple[Article, ...], selected: Iterable[int]
    ) -> tuple[Article, ...]:
        """按扫描顺序合并可用的选中项，替换导入时 current 传空元组。"""
        indices = set(selected)
        return merge_articles(
            current,
            (
                row.article
                for i, row in enumerate(self.rows)
                if i in indices and row.article is not None
            ),
        )


class ArticleIndex:
    """在一次扫描内按文件来源和规范化后的正文识别重复项。"""

    def __init__(self, current: tuple[Article, ...]) -> None:
        """追加时索引现有文章，替换时从空集合开始。"""
        self._sources = {a.source: a for a in current if a.source}
        self._pasted = {a.post.id: a for a in current if not a.source}
        self._texts = {a.post.text: a for a in current}

    def classify(self, article: Article) -> Candidate:
        """同源变更沿用原标识，异源同文保留独立标识及匹配标题。"""
        if article.source is None:
            # 改标题时允许保留自己的正文。改为另一篇已有正文时需要确认。
            prior = self._pasted.get(article.post.id)
            match = self._texts.get(article.post.text)
            if match and (prior is None or prior.post != article.post):
                return Candidate(
                    article.title,
                    article.location,
                    article,
                    ImportKind.DUPLICATE,
                    match.title,
                )
            return Candidate(
                article.title,
                article.location,
                article,
                ImportKind.UPDATE if prior else ImportKind.NEW,
            )
        original = self._sources.get(article.source)
        kind, detail = ImportKind.NEW, ""
        if original:
            if original.post.text == article.post.text:
                return Candidate(
                    article.title, article.location, None, ImportKind.UNCHANGED
                )
            kind = ImportKind.UPDATE
            article = replace(article, post=Post(original.post.id, article.post.text))
        elif match := self._texts.get(article.post.text):
            kind, detail = ImportKind.DUPLICATE, match.title
        self._texts.setdefault(article.post.text, article)
        return Candidate(article.title, article.location, article, kind, detail)
