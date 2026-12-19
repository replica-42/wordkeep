"""让普通文章和逐行记录共用原文列表、命中列表与全文阅读位置。"""

from typing import Any

from PySide6.QtCore import Property, QObject, Signal, Slot

from wordkeep.application import WorkbenchAPI
from wordkeep.application.sources import excerpt, term_documents
from wordkeep.domain.sources import Document
from wordkeep.engines.analysis import Term
from wordkeep.qt.viewmodels.presentation import single_document
from wordkeep.qt.viewmodels.tables import Page, highlight


def caption(item: Document) -> tuple[str, str]:
    """以文件名或原始当地时间为标题，同时给出来源位置。"""
    stamp = item.timestamp
    when = stamp.display.replace("T", " ") if stamp else ""
    if item.origin.line is not None:
        location = f"{item.origin.path.name} · 第 {item.origin.line:,} 行"
        return when or "无日期", location
    # 元数据给出不同日期或额外时刻时，单独标明统计时间。
    if when and not item.label.startswith(when):
        location = f"文档日期 {when}"
        if item.location:
            location += f" · {item.location}"
        return item.label, location
    return item.label, item.location


class Documents(QObject):
    """维护阅读位置和搜索文本，原文范围与命中关系由工作台提供。"""

    changed = Signal()
    pageChanged = Signal()
    documentChanged = Signal()
    keywordChanged = Signal()

    def __init__(self, api: WorkbenchAPI) -> None:
        """分别保存普通列表和命中列表页码，返回时沿用原位置。"""
        super().__init__()
        self.api = api
        self.listing = Page[Document]()
        self.matches = Page[Document]()
        self.term: Term | None = None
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
        return self.matches if self.term else self.listing

    @property
    def _unit(self) -> str:
        """年度阅读和纯记录列表用条计数，其余按篇计数。"""
        return (
            "条记录"
            if self._annual or self.api.workspace.source == "records"
            else "篇原文"
        )

    @Property(dict, notify=changed)
    def state(self) -> dict[str, Any]:
        """返回阅读层级与命中统计。"""
        term = self.term
        return dict(
            reading=bool(term or self.opened),
            word=term.text if term else "",
            annual=self._annual,
            showText=bool(self.opened or single_document(self.api.workspace)),
            countText=f"{term.occurrences:,} 次 · {term.document_count:,} {self._unit}"
            if term
            else "",
        )

    @Slot(str)
    def search(self, query: str) -> None:
        """按标题、日期和来源位置搜索当前范围，保留原始顺序。"""
        self.query = query
        key = query.strip().casefold()
        items = self.api.workspace.visible_documents
        if key:
            items = tuple(
                item for item in items if key in " ".join(caption(item)).casefold()
            )
        self.listing.replace(items)
        self.pageChanged.emit()

    @Slot(int)
    def turn(self, step: int) -> None:
        """翻动当前原文列表或命中列表。"""
        self._page.turn(step)
        self.pageChanged.emit()

    @Property(dict, notify=pageChanged)
    def page(self) -> dict[str, Any]:
        """每页只为可见行生成片段。完整正文在打开或复制时读取。"""
        page = self._page
        rows = []
        for item in page.visible():
            title, location = caption(item)
            text = item.post.text
            if self.term:
                word = self.term.text
                snippet = excerpt(text, text.find(word)).replace("\n", " ")
                preview = highlight(snippet, word)
            else:
                preview = (
                    text[:128].replace("\n", " ")
                    if item.origin.line is not None
                    else ""
                )
            rows.append(
                dict(key=item.post.id, title=title, location=location, excerpt=preview)
            )
        return dict(
            rows=rows,
            query=self.query,
            **page.navigation(),
            label=f"共 {len(page.rows):,} {self._unit}",
        )

    def _find(self, key: str) -> Document | None:
        """年度命中按回顾年份查询，其余阅读按主范围查询。"""
        return next((item for item in self._page.rows if item.post.id == key), None)

    @Slot(str, result=str)
    def text(self, key: str) -> str:
        """按列表标识读取用于复制的完整正文。"""
        item = self._find(key)
        return item.post.text if item else ""

    @Property(dict, notify=documentChanged)
    def document(self) -> dict[str, Any]:
        """普通阅读保留纯文本，命中阅读额外标出词语。"""
        item = self.opened
        if item is None and single_document(self.api.workspace):
            item = self.api.workspace.documents[0]
        title, location = caption(item) if item else ("", "")
        word = self.term.text if self.term else ""
        text = item.post.text if item else ""
        return dict(
            title=title,
            location=location,
            key=item.post.id if item else "",
            text=highlight(text, word) if word else "",
            plain=text if not word else "",
            word=word,
        )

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

    def read_term(self, term: Term, *, annual: bool = False) -> None:
        """按主分析或回顾年份的有序输入列出命中的原文。"""
        work = self.api.workspace
        if annual:
            if not work.timeline:
                return
            items = work.timeline.review.records
        else:
            items = work.visible_documents
        self.opened = None
        self.term = term
        self._annual = annual
        self.matches.replace(tuple(term_documents(items, term)))
        self.pageChanged.emit()
        self.documentChanged.emit()
        self.changed.emit()
        self.keywordChanged.emit()

    @Slot()
    def back(self) -> None:
        """从全文返回命中列表，或回到进入阅读前的页签。"""
        if self.opened and self.term:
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
        elif not self.term and not self.opened:
            return
        had_keyword = self.keyword is not None
        self.opened = self.term = None
        self._annual = False
        self.matches.replace(())
        self.pageChanged.emit()
        self.documentChanged.emit()
        self.changed.emit()
        if had_keyword:
            self.keywordChanged.emit()
