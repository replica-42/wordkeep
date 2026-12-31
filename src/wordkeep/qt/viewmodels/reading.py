"""工作台的阅读视图，集中维护分页、词频选择与年度阅读位置。"""

from typing import Any

from PySide6.QtCore import Property, QObject, Signal, Slot

from wordkeep.agent.tools import Focus
from wordkeep.application import Status, WorkbenchAPI
from wordkeep.domain.wordlists import Membership
from wordkeep.qt.adapters import calendar, keyword_layout, narrative
from wordkeep.qt.viewmodels.documents import Documents
from wordkeep.qt.viewmodels.imports import Imports
from wordkeep.qt.viewmodels.tables import DetailModels


class Reading(QObject):
    """主窗口共用的阅读属性和槽，原文与分析结果来自同一个工作台。"""

    termPageChanged = Signal()
    termChanged = Signal()
    termSelectionChanged = Signal()
    calendarChanged = Signal()
    annualChanged = Signal()

    def __init__(self, api: WorkbenchAPI) -> None:
        """初始化阅读位置与图表展示数据。"""
        super().__init__()
        self.api = api
        self._imports = Imports(api)
        self._documents = Documents(api)
        self._documents.keywordChanged.connect(self.annualChanged)
        self.details = DetailModels(api)
        self.detail_index = 1
        self._checked: tuple[str, ...] | None = None
        self._calendar: dict[str, Any] = {}
        self._layout = keyword_layout(())

        self.refresh_annual(True)

    def focus(self) -> Focus:
        """只读取左栏当前显示的对象，回查词优先于词频表保留的选中行。"""
        reader = self._documents
        if self._imports.review or reader.keyword:
            return Focus()
        if reader.opened or reader.term or self.detail_index == 1:
            item = reader.current
            # 文件页可以浏览全部日期，MCP 的 read_document 只接收当前范围内的标识。
            if reader.file and item not in self.api.workspace.visible_documents:
                return Focus()
            return Focus(
                document_id=item.post.id if item else None,
                words=(reader.term.text,) if reader.term else (),
            )
        if self.detail_index != 0:
            return Focus()
        if self._checked is not None:
            return Focus(words=self._checked)
        word = self.details.selected
        return Focus(words=(word,) if word else ())

    @Property(dict, notify=termSelectionChanged)
    def termSelection(self) -> dict[str, Any]:
        """多选模式与勾选词共用一个来源，空选区别于普通单选。"""
        return dict(picking=self._checked is not None, words=list(self._checked or ()))

    @Slot(bool)
    def setPicking(self, active: bool) -> None:
        """切换词频多选时清空勾选。"""
        if active != (self._checked is not None):
            self._checked = () if active else None
            self.termSelectionChanged.emit()

    @Slot(str)
    def toggleTerm(self, word: str) -> None:
        """按照勾选顺序保留跨页选择。"""
        words = self._checked
        if words is None:
            return
        self._checked = (
            tuple(w for w in words if w != word) if word in words else (*words, word)
        )
        self.termSelectionChanged.emit()

    def refresh_annual(self, calendar_changed: bool) -> None:
        """按当前回顾年份更新日历和关键词布局。"""
        work = self.api.workspace
        if calendar_changed:
            self._calendar = (
                calendar(work.timeline.review)
                if work.timeline
                else dict(colors=[], days=[], months=[], hours=[], weeks=0, peak=None)
            )
            self.calendarChanged.emit()
        if self._documents.keyword and self._documents.keyword not in work.keywords:
            self.closeReader()
        self._layout = keyword_layout(work.keywords)
        self.annualChanged.emit()

    @Property(QObject, constant=True)
    def imports(self) -> Imports:
        """返回文件选择与确认面板。"""
        return self._imports

    @Property(QObject, constant=True)
    def documents(self) -> Documents:
        """返回原文、词频命中和年度关键词共用的阅读视图。"""
        return self._documents

    @Property(dict, notify=termPageChanged)
    def termPage(self) -> dict[str, Any]:
        """返回词频页及排序、搜索和空结果提示。"""
        return self.details.term_page()

    @Property(dict, notify=termChanged)
    def termDetail(self) -> dict[str, Any]:
        """返回选中词的统计和原文片段。"""
        return self.details.current_detail()

    @Property(dict, notify=calendarChanged)
    def calendarData(self) -> dict[str, Any]:
        """返回日历和小时图使用的坐标与计数。"""
        return self._calendar

    @Property(dict, notify=annualChanged)
    def annual(self) -> dict[str, Any]:
        """返回年度回顾文案、关键词布局和当前阅读词。"""
        w = self.api.workspace
        review = w.timeline.review if w.timeline else None
        terms = w.keywords
        keyword = self._documents.keyword
        return dict(
            year=review.year if review else 0,
            hasPosts=bool(review and review.records),
            attempted=w.review_result is not None,
            story=narrative(review, "你", terms[0] if terms else None)
            if review
            else "",
            layout=self._layout,
            word=keyword.text if keyword else "",
            docs=keyword.document_count if keyword else 0,
        )

    @Slot("QVariantList", str, result=bool)
    def setMembership(self, words: list[str], target: str) -> bool:
        """一次保存单个或多个词的目标归属，返回是否成功。"""
        return (
            self.api.set_word_membership(words, Membership(target)).status
            == Status.SUCCEEDED
        )

    @Slot(int)
    def turnTerms(self, step: int) -> None:
        """翻动词频表。"""
        self.details.terms.turn(step)
        self.termPageChanged.emit()

    @Slot(str)
    def searchTerms(self, text: str) -> None:
        """用当前排序重新查询并显示首个匹配页。"""
        self.details.query = text
        self.details.filter()
        self.termPageChanged.emit()
        self.termChanged.emit()

    @Slot(int)
    def sortTerms(self, column: int) -> None:
        """点击列头切换排序，重复点击反转方向。"""
        if not 0 <= column < 3:
            return
        self.details.ascending = (
            not self.details.ascending if self.details.column == column else column == 0
        )
        self.details.column = column
        self.details.filter()
        self.termPageChanged.emit()

    @Slot(str)
    def selectTerm(self, text: str) -> None:
        """在词频表中选择要查看的词。"""
        self.details.selected = text
        self.termChanged.emit()

    @Slot(str)
    def selectKeyword(self, text: str) -> None:
        """点击年度关键词阅读原文，再次点击关闭阅读。"""
        work = self.api.workspace
        term = next((t for t in work.keywords if t.text == text), None)
        if term is None or self._documents.keyword == term or not work.timeline:
            self.closeReader()
            return
        self._documents.read_term(term, annual=True)

    @Slot(str)
    def readTerm(self, word: str) -> None:
        """按当前主分析范围阅读命中原文。"""
        result = self.api.workspace.current_analysis
        if result:
            term = next((t for t in result.terms if t.text == word), None)
            if term:
                self._documents.read_term(term)

    @Slot()
    def closeReader(self) -> None:
        """退出阅读，保留原文和词频列表的分页位置。"""
        self._documents.close_reader()
