"""让普通文章和逐行记录共用原文列表、命中列表与全文阅读位置。"""

import re
from pathlib import Path
from typing import Any

from PySide6.QtCore import Property, QObject, Signal, Slot
from PySide6.QtGui import QColor, QTextBlockFormat, QTextCharFormat, QTextCursor
from PySide6.QtQuick import QQuickTextDocument

from wordkeep.application import WorkbenchAPI
from wordkeep.application.sources import excerpt, literal_pattern, term_documents
from wordkeep.domain.sources import Document
from wordkeep.engines.analysis import Term
from wordkeep.qt.viewmodels.presentation import single_document
from wordkeep.qt.viewmodels.tables import MATCH_BACKGROUND, MATCH_INK, Page, highlight


def _positions(text: str, pattern: re.Pattern[str]) -> list[int]:
    """返回 Qt 选区的 UTF-16 起点，每段原文只计数一次。

    >>> _positions("📚A&B <Read>📖read", literal_pattern("read"))
    [7, 14]
    """
    starts = []
    cursor = offset = 0
    for match in pattern.finditer(text):
        offset += len(text[cursor : match.start()].encode("utf-16-le")) // 2
        starts.append(offset)
        cursor = match.start()
    return starts


def caption(item: Document, *, in_file: bool = False) -> tuple[str, str]:
    """以文件名或原始当地时间为标题，文件内阅读只补充成员目录和日期。"""
    stamp = item.timestamp
    when = stamp.display.replace("T", " ") if stamp else ""
    if item.origin.line is not None:
        return when or "无日期", "" if in_file else item.origin.path.name
    location = item.location
    if in_file:
        location = item.origin.member.rpartition("/")[0]
    # 元数据给出不同日期或额外时刻时，单独标明统计时间。
    if when and not item.label.startswith(when):
        location = f"文档日期 {when}" + (f" · {location}" if location else "")
    return item.label, location


def _matches(item: Document, pattern: re.Pattern[str]) -> bool:
    """正文、标题、日期和来源任一命中即可，同篇只列一次。"""
    if pattern.search(item.post.text):
        return True
    title, location = caption(item)
    return any(
        pattern.search(field)
        for field in (title, location, str(item.origin.path), item.origin.member)
    )


_SENTENCE_END = re.compile(r"[。！？!?\r\n]|\.(?=\s)")


def _search_excerpt(match: re.Match[str]) -> str:
    """优先显示命中所在的句子，长句只截取附近的内容。

    >>> _search_excerpt(
    ...     literal_pattern("书店").search("下雨了。我去书店躲雨。雨停了。")
    ... )
    '我去书店躲雨。'
    """
    text = match.string
    start = max(0, match.start() - 24)
    end = match.end() + 32
    left = text[start : match.start()]
    right = text[match.end() : end]
    if _SENTENCE_END.search(left):
        left = _SENTENCE_END.split(left)[-1]
    elif start:
        left = "…" + left
    if stop := _SENTENCE_END.search(right):
        right = right[: stop.end()]
    elif end < len(text):
        right += "…"
    return (left + match[0] + right).strip()


def _preview(
    item: Document, pattern: re.Pattern[str] | None, *, by_term: bool
) -> tuple[str, bool]:
    """返回片段和富文本标记。正文未命中时保留记录开头或文章的标题与来源。"""
    text = item.post.text
    if pattern and (match := pattern.search(text)):
        snippet = excerpt(text, match.start()) if by_term else _search_excerpt(match)
        return highlight(snippet.replace("\n", " "), pattern), True
    if by_term:
        # 分词结果可能没有完全相同的字面片段。
        return excerpt(text, 0).replace("\n", " "), False
    if item.origin.line is not None:
        return text[:128].replace("\n", " "), False
    return "", False


class Documents(QObject):
    """维护阅读位置和搜索文本，原文范围与命中关系由工作台提供。"""

    changed = Signal()
    pageChanged = Signal()
    documentChanged = Signal()
    keywordChanged = Signal()

    def __init__(self, api: WorkbenchAPI) -> None:
        """文件和词语回查共用临时列表，返回时保留普通原文的查询与页码。"""
        super().__init__()
        self.api = api
        self.listing = Page[Document]()
        self.matches = Page[Document]()
        self.term: Term | None = None
        self.file: Path | None = None
        self._annual = False
        self.opened: Document | None = None
        self.query = ""

    @property
    def keyword(self) -> Term | None:
        """年度阅读和分享卡共用当前年度关键词。"""
        return self.term if self._annual else None

    @property
    def _page(self) -> Page[Document]:
        """使用当前阅读方式对应的列表。"""
        return self.matches if self.term or self.file else self.listing

    @property
    def _word(self) -> str:
        """从文件阅读时展示全部内容，普通原文页的查找词只在返回后生效。"""
        if self.file:
            return ""
        return self.term.text if self.term else self.query.strip()

    @property
    def _back_to_list(self) -> bool:
        """单篇文件直接返回文件页，多篇文件和词语回查先返回来源列表。"""
        return self.opened is not None and (
            self.term is not None
            or (self.file is not None and len(self.matches.rows) > 1)
        )

    @property
    def _unit(self) -> str:
        """年度回顾沿用记录口径，工作台按原文篇数统计。"""
        return "条记录" if self._annual else "篇原文"

    @Property(dict, notify=changed)
    def state(self) -> dict[str, Any]:
        """返回阅读层级与命中统计。"""
        term = self.term
        return dict(
            reading=bool(term or self.file or self.opened),
            fileName=self.file.name if self.file else "",
            backToList=self._back_to_list,
            word=term.text if term else "",
            annual=self._annual,
            showText=bool(self.opened or single_document(self.api.workspace)),
            countText=f"{term.occurrences:,} 次 · {term.document_count:,} {self._unit}"
            if term
            else "",
        )

    @Slot(str)
    def search(self, query: str) -> None:
        """按字面搜索当前范围，保留原始顺序和分析范围。"""
        self.query = query
        items = self.api.workspace.visible_documents
        if key := query.strip():
            pattern = literal_pattern(key)
            items = tuple(item for item in items if _matches(item, pattern))
        self.listing.replace(items)
        self.pageChanged.emit()
        if self.current and not self.term:
            self.documentChanged.emit()

    @Slot(int)
    def turn(self, step: int) -> None:
        """翻动当前原文列表或命中列表。"""
        self._page.turn(step)
        self.pageChanged.emit()

    @Property(dict, notify=pageChanged)
    def page(self) -> dict[str, Any]:
        """只为当前页截取首次命中附近的片段。仅标题或来源命中时沿用原摘要。"""
        page = self._page
        word = self._word
        pattern = (
            literal_pattern(word, case_sensitive=bool(self.term)) if word else None
        )
        rows = []
        for item in page.visible():
            title, location = caption(item, in_file=bool(self.file))
            preview, marked = _preview(item, pattern, by_term=bool(self.term))
            rows.append(
                dict(
                    key=item.post.id,
                    title=title,
                    location=location,
                    excerpt=preview,
                    marked=marked,
                )
            )
        return dict(
            rows=rows,
            query=self.query,
            **page.navigation(),
            label=f"找到 {len(page.rows):,} 篇原文"
            if not self.term and word
            else f"共 {len(page.rows):,} {self._unit}",
        )

    def _find(self, key: str) -> Document | None:
        """仅在当前阅读列表中按标识查找原文。"""
        return next((item for item in self._page.rows if item.post.id == key), None)

    @Slot(str, result=str)
    def text(self, key: str) -> str:
        """按列表标识读取用于复制的完整正文。"""
        item = self._find(key)
        return item.post.text if item else ""

    @property
    def current(self) -> Document | None:
        """全文页的原文，包含单篇无日期文章自动展开的情况。"""
        if self.opened is None and single_document(self.api.workspace):
            return self.api.workspace.documents[0]
        return self.opened

    @Property(dict, notify=documentChanged)
    def document(self) -> dict[str, Any]:
        """回查优先标出分析词，普通阅读仅在正文命中时标出查询词。"""
        item = self.current
        title, location = caption(item, in_file=bool(self.file)) if item else ("", "")
        word = self._word
        text = item.post.text if item else ""
        # Qt 将每个段落分隔符计为一个字符，查找和显示共用换行位置。
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        positions: list[int] = []
        if text and word:
            pattern = literal_pattern(word, case_sensitive=bool(self.term))
            positions = _positions(text, pattern)
        return dict(
            title=title,
            location=location,
            key=item.post.id if item else "",
            plain=text,
            word=word if positions else "",
            positions=positions,
        )

    @Slot(QQuickTextDocument, int, "QVariantList", int)
    def styleArticle(
        self,
        article: QQuickTextDocument,
        line_height: int,
        positions: list[int],
        length: int,
    ) -> None:
        """全文固定基线间距，每次查找先还原正文样式，再给命中处上色。"""
        document = article.textDocument()
        # 只读正文没有用户编辑，避免每次查找为每个命中保留格式历史。
        document.setUndoRedoEnabled(False)
        cursor = QTextCursor(document)
        cursor.beginEditBlock()
        cursor.select(QTextCursor.SelectionType.Document)
        block = QTextBlockFormat()
        block.setLineHeight(
            line_height, QTextBlockFormat.LineHeightTypes.FixedHeight.value
        )
        cursor.setBlockFormat(block)
        cursor.setCharFormat(QTextCharFormat())
        mark = QTextCharFormat()
        mark.setForeground(QColor(MATCH_INK))
        mark.setBackground(QColor(MATCH_BACKGROUND))
        for start in positions:
            cursor.setPosition(start)
            cursor.setPosition(start + length, QTextCursor.MoveMode.KeepAnchor)
            cursor.setCharFormat(mark)
        cursor.endEditBlock()

    @Slot(str)
    def read(self, key: str) -> None:
        """按当前列表内的标识打开全文。"""
        self.opened = self._find(key)
        self.documentChanged.emit()
        self.changed.emit()

    @Slot(str)
    def remove(self, key: str) -> None:
        """从当前范围移除原文，保留磁盘文件。"""
        self.api.remove_document(key)

    @Slot(str)
    def readFile(self, path: str) -> None:
        """浏览工作区中属于同一路径的全部原文，保留分析范围和原文页的查询。"""
        source = Path(path)
        items = tuple(
            item for item in self.api.workspace.documents if item.origin.path == source
        )
        if items:
            self._open_group(items, file=source)

    def read_term(self, term: Term, *, annual: bool = False) -> None:
        """按主分析或回顾年份的有序输入列出命中的原文。"""
        work = self.api.workspace
        if annual:
            if not work.timeline:
                return
            items = work.timeline.review.records
        else:
            items = work.visible_documents
        self._open_group(tuple(term_documents(items, term)), term=term, annual=annual)

    def _open_group(
        self,
        items: tuple[Document, ...],
        *,
        file: Path | None = None,
        term: Term | None = None,
        annual: bool = False,
    ) -> None:
        """文件与词语回查共用列表和全文，单篇文件直接进入全文。"""
        previous_keyword = self.keyword
        self.opened = items[0] if file and len(items) == 1 else None
        self.file = file
        self.term = term
        self._annual = annual
        self.matches.replace(items)
        self.pageChanged.emit()
        self.documentChanged.emit()
        self.changed.emit()
        if self.keyword != previous_keyword:
            self.keywordChanged.emit()

    @Slot()
    def back(self) -> None:
        """从全文返回命中列表，或回到进入阅读前的页签。"""
        if self._back_to_list:
            self.opened = None
            self.documentChanged.emit()
            self.changed.emit()
        else:
            self.close_reader()

    def close_reader(self, *, reset_list: bool = False) -> None:
        """退出阅读。原文或范围变化时，同时清空搜索并重建第一页。"""
        if reset_list:
            self.query = ""
            self.listing.replace(self.api.workspace.visible_documents)
        elif not self.term and not self.file and not self.opened:
            return
        had_keyword = self.keyword is not None
        self.opened = self.term = None
        self.file = None
        self._annual = False
        self.matches.replace(())
        self.pageChanged.emit()
        self.documentChanged.emit()
        self.changed.emit()
        if had_keyword:
            self.keywordChanged.emit()
