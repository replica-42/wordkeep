"""在当前分析范围内查询导入时的原文，共用词频命中关系和片段截取规则。"""

import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass

from wordkeep.domain.sources import Article, Record
from wordkeep.engines.analysis import Term

type Document = Article | Record


def term_documents[T: Document](entries: Sequence[T], term: Term) -> Iterator[T]:
    """按原文顺序逐篇返回分词命中的文档，同篇多次出现只返回一次。"""
    return (entry for entry in entries if entry.post.id in term.post_ids)


def excerpt(text: str, position: int, *, before: int = 32, size: int = 96) -> str:
    """截取首次命中附近的原文。没有字面位置的分词结果从开头展示。

    >>> excerpt("去书店看书", 3, before=1, size=3)
    '店看书'
    """
    start = max(0, position - before)
    return text[start : start + size]


@dataclass(frozen=True, slots=True)
class DocumentInfo:
    """文章提供标题，带日期记录提供本地日期和可选时间。长度按字符计算。"""

    document_id: str
    title: str | None
    date: str | None
    time: str | None
    total_length: int


@dataclass(frozen=True, slots=True)
class DocumentHit(DocumentInfo):
    """搜索结果中的单篇文档及其原文片段。"""

    excerpt: str


@dataclass(frozen=True, slots=True)
class DocumentPage:
    """一页命中文档，total 为匹配篇数，末页 next_offset 为空。"""

    documents: tuple[DocumentHit, ...]
    total: int
    offset: int
    next_offset: int | None


@dataclass(frozen=True, slots=True)
class DocumentText(DocumentInfo):
    """从 offset 开始的原文，传回 next_offset 可以接着读。"""

    text: str
    offset: int
    next_offset: int | None


@dataclass(frozen=True, slots=True)
class DocumentScope:
    """一次查询使用的不可变原文和词频引用，可交给后台线程搜索。"""

    entries: tuple[Record, ...] | tuple[Article, ...]
    terms: tuple[Term, ...]
    record_prefix: str

    def _id(self, entry: Document) -> str:
        """文章沿用导入时的唯一标识，记录的行号和外部标识限定在本次导入内。"""
        if isinstance(entry, Article):
            return entry.post.id
        return self.record_prefix + entry.post.id

    def _info(
        self, entry: Document
    ) -> tuple[str, str | None, str | None, str | None, int]:
        """提取搜索和阅读共用的展示字段，保留正文中的换行。"""
        length = len(entry.post.text)
        if isinstance(entry, Article):
            return self._id(entry), entry.title, None, None, length
        clock = entry.local_time.isoformat() if entry.local_time else None
        return self._id(entry), None, entry.day.isoformat(), clock, length

    def _matches(self, query: str, term: str | None) -> Iterator[tuple[Document, int]]:
        """正文搜索按字面匹配，精确词语查询只使用分词结果里的文档标识。"""
        if term is not None:
            if query or not term.strip():
                raise ValueError("请选择正文关键词或词频表中的一个词")
            match = next((t for t in self.terms if t.text == term), None)
            if match:
                for entry in term_documents(self.entries, match):
                    yield entry, entry.post.text.find(term)
            return
        pattern = re.compile(re.escape(query), re.IGNORECASE) if query else None
        for entry in self.entries:
            if pattern is None:
                yield entry, 0
            elif found := pattern.search(entry.post.text):
                yield entry, found.start()

    def search(
        self,
        query: str = "",
        *,
        term: str | None = None,
        offset: int = 0,
        limit: int = 20,
    ) -> DocumentPage:
        """按正文子串或词频表原词查找，省略条件时按界面顺序浏览当前范围。"""
        if offset < 0 or limit < 1:
            raise ValueError("偏移量须非负，每页至少一篇")
        hits = []
        total = 0
        for entry, position in self._matches(query.strip(), term):
            if offset <= total < offset + limit:
                snippet = excerpt(entry.post.text, position)
                hits.append(DocumentHit(*self._info(entry), snippet))
            total += 1
        end = offset + len(hits)
        return DocumentPage(tuple(hits), total, offset, end if end < total else None)

    def read(
        self, document_id: str, *, offset: int = 0, length: int = 4000
    ) -> DocumentText | None:
        """从指定字符位置读取原文。当前范围没有该标识时返回 None。"""
        if offset < 0 or length < 1:
            raise ValueError("偏移量须非负，长度至少一个字符")
        for entry in self.entries:
            if self._id(entry) == document_id:
                text = entry.post.text
                end = offset + length
                return DocumentText(
                    *self._info(entry),
                    text[offset:end],
                    offset,
                    end if end < len(text) else None,
                )
        return None
