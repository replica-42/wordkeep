"""工作台的阅读视图，集中维护分页、词频选择与年度阅读位置。"""

from typing import Any

from PySide6.QtCore import Property, QObject, Signal, Slot

from wordkeep.application import Status, WorkbenchAPI
from wordkeep.domain.sources import Record
from wordkeep.domain.wordlists import Membership
from wordkeep.engines.analysis import Term
from wordkeep.qt.adapters import calendar, keyword_layout, narrative
from wordkeep.qt.viewmodels.articles import Articles
from wordkeep.qt.viewmodels.tables import DetailModels, Page


class Reading(QObject):
    """主窗口共用的阅读属性和槽，原文与分析结果来自同一个工作台。"""

    postPageChanged = Signal()
    readerChanged = Signal()
    termPageChanged = Signal()
    termChanged = Signal()
    calendarChanged = Signal()
    annualChanged = Signal()

    def __init__(self, api: WorkbenchAPI) -> None:
        """初始化阅读位置与图表展示数据。"""
        super().__init__()
        self.api = api
        self._articles = Articles(api)
        self.details = DetailModels(api)
        self.reading: Term | None = None
        self.keyword: Term | None = None
        self.matches = Page[Record]()
        self._calendar: dict[str, Any] = {}
        self._layout = keyword_layout(())

        self.refresh_annual(True)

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
        if self.keyword:
            self.closeReader()
        self._layout = keyword_layout(work.keywords)
        self.annualChanged.emit()

    @Property(QObject, constant=True)
    def articles(self) -> Articles:
        """返回文章清单和原文阅读对象。"""
        return self._articles

    @Property(dict, notify=postPageChanged)
    def postPage(self) -> dict[str, Any]:
        """返回当前分析范围内的一页记录。"""
        return self.details.post_page(self.details.posts)

    @Property(dict, notify=readerChanged)
    def reader(self) -> dict[str, Any]:
        """返回关键词命中的记录页和阅读标题。"""
        word = self.reading.text if self.reading else ""
        return dict(
            word=word,
            annual=self.keyword is not None,
            countText=(
                f"{self.reading.occurrences:,} 次 · "
                f"{self.reading.document_count:,} 条记录"
            )
            if self.reading
            else "",
            page=self.details.post_page(self.matches, word),
        )

    @Property(dict, notify=termPageChanged)
    def termPage(self) -> dict[str, Any]:
        """返回词频页及排序、搜索和空结果提示。"""
        return self.details.term_page()

    @Property(dict, notify=termChanged)
    def termDetail(self) -> dict[str, Any]:
        """返回选中词的统计、归属和原文片段。"""
        detail = self.details.current_detail()
        inputs = self.api.workspace.inputs
        word = detail["word"]
        return dict(
            **detail,
            dictionary=bool(inputs and word in inputs.lists.words.dictionary),
            stopwords=bool(inputs and word in inputs.lists.words.stopwords),
        )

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
        return dict(
            year=review.year if review else 0,
            hasPosts=bool(review and review.records),
            attempted=w.review_result is not None,
            story=narrative(review, "你", terms[0] if terms else None)
            if review
            else "",
            layout=self._layout,
            word=self.keyword.text if self.keyword else "",
            docs=self.keyword.document_count if self.keyword else 0,
        )

    @Slot("QVariantList", str, result=bool)
    def setMembership(self, words: list[str], target: str) -> bool:
        """一次保存单个或多个词的目标归属，返回是否成功。"""
        return (
            self.api.set_word_membership(words, Membership(target)).status
            == Status.SUCCEEDED
        )

    @Slot(bool, int)
    def turnPage(self, terms: bool, step: int) -> None:
        """向前或向后翻动词频表或原文列表。"""
        if terms:
            self.details.terms.turn(step)
            self.termPageChanged.emit()
        else:
            self.details.posts.turn(step)
            self.postPageChanged.emit()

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
        if term is None or self.keyword == term or not work.timeline:
            self.closeReader()
            return
        self.keyword = term
        self._read_posts(term, work.timeline.review.records)
        self.annualChanged.emit()

    @Slot(str)
    def readTerm(self, word: str) -> None:
        """根据命中标识打开对应的记录或文章。"""
        work = self.api.workspace
        result = work.current_analysis
        if not result:
            return
        term = next((t for t in result.terms if t.text == word), None)
        if term:
            if work.timeline:
                self._read_posts(term, work.timeline.visible)
            else:
                self._articles.read_term(term)

    def _read_posts(self, term: Term, posts: tuple[Record, ...]) -> None:
        """按命中标识过滤记录，保留原文顺序并刷新阅读视图。"""
        self.reading = term
        self.matches.replace(tuple(p for p in posts if p.post.id in term.post_ids))
        self.readerChanged.emit()

    @Slot(int)
    def turnReader(self, step: int) -> None:
        """翻动当前关键词的命中记录。"""
        self.matches.turn(step)
        self.readerChanged.emit()

    @Slot()
    def closeReader(self) -> None:
        """退出原文阅读并清除命中位置。"""
        self._articles.close_reader()
        if self.reading:
            self.reading = None
            self.matches.replace(())
            if self.keyword:
                self.keyword = None
                self.annualChanged.emit()
            self.readerChanged.emit()
