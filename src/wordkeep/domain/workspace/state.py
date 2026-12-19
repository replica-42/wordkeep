"""统一管理一个工作台的素材、分析结果、排版与成图。"""

from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path
from uuid import uuid4

from wordkeep.domain.analysis import (
    AnalysisCache,
    AnalysisInputs,
    AnalysisRequest,
    AnalysisScope,
    StaleReason,
)
from wordkeep.domain.cloud import Layout, TextMaskSettings
from wordkeep.domain.sources import (
    AnalysisRange,
    AnnualSummary,
    Document,
    Timeline,
    merge_articles,
)
from wordkeep.engines.analysis import AnalysisResult, Term
from wordkeep.engines.cloud import WordCloudResult


@dataclass(frozen=True, slots=True)
class Revision:
    """标识工作台实例及其原文、范围、分析、排版和成图版本。"""

    workspace_id: str
    source: int
    period: AnalysisRange | None
    analysis: int
    layout: int
    image: int


class Workspace:
    """每个打开的工作台只维护一份可写状态，通过不可变值向外提供数据。"""

    def __init__(self, *, layout: Layout | None = None) -> None:
        """创建独享的分析缓存，按恢复的排版偏好初始化空白工作区。"""
        self._id = uuid4().hex
        self._cache = AnalysisCache()
        self._timeline: Timeline | None = None
        self._records_path: Path | None = None
        self._articles: tuple[Document, ...] = ()
        self._source_version = 0
        self._inputs: AnalysisInputs | None = None
        self._analysis: AnalysisResult | None = None
        self._stale_reason: StaleReason | None = None
        self._review_result: AnalysisResult | None = None
        self._analysis_version = 0
        self._generation = 0
        self._layout = layout or Layout()
        self._layout_version = 0
        self._image_version = 0
        self._output: WordCloudResult | None = None

    @property
    def revision(self) -> Revision:
        """获取可在后台工作完成或导出前再次比对的版本。"""
        return Revision(
            self._id,
            self._source_version,
            self._timeline.period if self._timeline else None,
            self._analysis_version,
            self._layout_version,
            self._image_version,
        )

    @property
    def timeline(self) -> Timeline | None:
        """仅带日期的记录具有时间线。"""
        return self._timeline

    @property
    def records_path(self) -> Path | None:
        """返回当前记录文件的路径，普通文章各自保留来源。"""
        return self._records_path

    @property
    def articles(self) -> tuple[Document, ...]:
        """按导入顺序提供普通文章。"""
        return self._articles

    def _reset_source(self) -> None:
        """切换来源前递增来源版本，清空时间线、文章和派生结果。"""
        self._source_version += 1
        self._timeline = None
        self._records_path = None
        self._articles = ()
        self._invalidate_analysis()

    def load_records(self, path: Path, records: tuple[Document, ...]) -> None:
        """确认替换后载入带日期记录，重置筛选、年度和结果。"""
        timeline = Timeline.start(records)
        self._reset_source()
        self._records_path = path
        self._timeline = timeline

    def replace_articles(self, articles: tuple[Document, ...]) -> None:
        """接受整批替换。删除最后一篇并确认后用空元组回到首页。"""
        items = merge_articles((), articles)
        self._reset_source()
        self._articles = items

    def append_articles(self, articles: tuple[Document, ...]) -> None:
        """追加新文件，保留已有文章的标识、内容和顺序。"""
        if not articles:
            return
        if self._timeline:
            raise ValueError("记录与文章不能混合追加")
        if not self._articles:
            self.replace_articles(articles)
            return
        self._change_articles(merge_articles(self._articles, articles))

    def _change_articles(self, updated: tuple[Document, ...]) -> None:
        """更新文章集合及其版本，同时使先前的分析失效。"""
        self._articles = updated
        self._source_version += 1
        self._invalidate_analysis()

    def remove_article(self, key: str) -> None:
        """从本次分析中移除文件。最后一篇通过确认替换流程清空。"""
        updated = tuple(a for a in self._articles if a.post.id != key)
        if len(updated) == len(self._articles):
            return
        if not updated:
            raise ValueError("移除最后一篇文章需要确认")
        self._change_articles(updated)

    def _require_timeline(self) -> Timeline:
        """返回当前记录时间线，缺少带日期的来源时抛出 ValueError。"""
        if self._timeline is None:
            raise ValueError("当前没有带日期的记录")
        return self._timeline

    def _set_range(self, updated: Timeline) -> None:
        """选择方式改变但日期范围相同时，仍可使用当前词频和成图。"""
        previous = self._require_timeline()
        if previous.review.year != updated.review.year:
            self._review_result = None
        if previous.period != updated.period:
            self._clear_analysis(StaleReason.PERIOD)
        self._timeline = updated

    def set_dates(self, start: date, end: date) -> None:
        """按完整的起止日期筛选，清除先前的图表选择。"""
        self._set_range(
            replace(
                self._require_timeline(),
                period=AnalysisRange(start, end),
                selection=None,
            )
        )

    def set_year(self, year: int | None) -> None:
        """选择分析年份，传入 None 恢复整份文件。"""
        self._set_range(self._require_timeline().set_year(year))

    def set_review_year(self, year: int) -> None:
        """只切换回顾年份，保持当前分析时段和主词频表。"""
        timeline = self._require_timeline()
        if year != timeline.review.year:
            review = AnnualSummary.for_year(year, timeline.records)
            self._set_range(replace(timeline, review=review))

    def set_period(self, kind: str, key: str, *, year: int | None = None) -> None:
        """一次切换回顾年份和分析时段，校验失败时保留原来的时间线和结果。"""
        self._set_range(self._require_timeline().select(kind, key, year=year))

    def clear_period(self) -> None:
        """清除图表选择，回到选中时段所属的全年。"""
        timeline = self._require_timeline()
        if timeline.selection:
            self.set_year(timeline.selection.period.start.year)

    @property
    def scope(self) -> AnalysisScope | None:
        """返回当前分析范围或普通文章集合版本。"""
        if self._timeline:
            return self._timeline.period
        return self._source_version if self._articles else None

    @property
    def inputs(self) -> AnalysisInputs | None:
        """当前生效的设置和词表，读取失败时为空。"""
        return self._inputs

    def configure(self, inputs: AnalysisInputs | None) -> None:
        """同步最新文件原文，只有生效的分析条件变化时才清除结果。"""
        before = self._inputs
        if before == inputs:
            return
        self._inputs = inputs
        reason = before.change_reason(inputs) if before else StaleReason.SETTINGS
        if reason is not None:
            self._invalidate_analysis(reason)

    def _invalidate_analysis(self, reason: StaleReason | None = None) -> None:
        """来源或条件改变后，年度结果和所有时段的缓存一起失效。"""
        self._generation += 1
        self._review_result = None
        self.clear_cache()
        self._clear_analysis(reason)

    def _clear_analysis(self, reason: StaleReason | None) -> None:
        """清空主词频和成图，只在已有结果或失效提示时记录原因。"""
        if self._analysis is not None or self._stale_reason is not None:
            self._stale_reason = reason
        self._analysis = None
        self._analysis_version += 1
        self._clear_output()

    def clear_cache(self) -> None:
        """释放分析缓存，保留正在展示的词频和成图。"""
        self._cache.clear()

    @property
    def stale_reason(self) -> StaleReason | None:
        """需要重新分析时给出原因，首次分析前为空。"""
        return self._stale_reason

    @property
    def current_analysis(self) -> AnalysisResult | None:
        """提供当前输入和范围下的主词频。"""
        return self._analysis

    @property
    def review_result(self) -> AnalysisResult | None:
        """返回所选回顾年份的分析，与主词频表的显示范围独立。"""
        return self._review_result

    @property
    def keywords(self) -> tuple[Term, ...]:
        """年度回顾最多使用前 24 个关键词。"""
        return self._review_result.terms[:24] if self._review_result else ()

    def request(self, *, annual: bool = False) -> AnalysisRequest:
        """捕获本次分析需要的有序正文、配置和范围，返回 AnalysisRequest。

        annual=True 时按回顾年份取全年记录。缺少分析设置、范围内没有原文，
        或对普通文章请求年度分析时抛出 ValueError。
        """
        if self._inputs is None:
            raise ValueError("未读取分析设置或词表")
        scope = self.scope
        if annual:
            summary = self._require_timeline().review
            scope = AnalysisRange.year(summary.year)
            posts = tuple(r.post for r in summary.records)
        elif self._timeline:
            posts = tuple(r.post for r in self._timeline.visible)
        else:
            posts = tuple(a.post for a in self._articles)
        if scope is None or not posts:
            raise ValueError("当前范围没有原文")
        return AnalysisRequest(self._generation, scope, self._inputs, posts, annual)

    def matches(self, request: AnalysisRequest) -> bool:
        """检查输入版本、生效的分析条件、范围和有序原文是否仍与请求一致。

        切换到某个月份会改变主分析范围，年度请求仍对应同一回顾年份。

        >>> from wordkeep.engines.analysis import Post
        >>> work = Workspace()
        >>> work.configure(AnalysisInputs())
        >>> from wordkeep.domain.sources import DocumentOrigin, DocumentTime
        >>> path = Path("记录.jsonl")
        >>> march = Document(
        ...     Post("1", "踏青"),
        ...     DocumentOrigin(path, line=1),
        ...     timestamp=DocumentTime(date(2025, 3, 1)),
        ... )
        >>> june = Document(
        ...     Post("2", "看海"),
        ...     DocumentOrigin(path, line=2),
        ...     timestamp=DocumentTime(date(2025, 6, 1)),
        ... )
        >>> work.load_records(path, (march, june))
        >>> main, review = work.request(), work.request(annual=True)
        >>> work.set_period("month", "3")
        >>> work.matches(main), work.matches(review)
        (False, True)
        """
        if (
            request.version != self._generation
            or request.inputs.change_reason(self._inputs) is not None
        ):
            return False
        if request.annual:
            if not self._timeline:
                return False
            scope: AnalysisScope | None = AnalysisRange.year(self._timeline.review.year)
        else:
            scope = self.scope
        return (
            scope == request.scope
            and request.posts == self.request(annual=request.annual).posts
        )

    def _check_request(self, request: AnalysisRequest) -> None:
        """拒绝接收属于其他输入代次或分析范围的请求。"""
        if not self.matches(request):
            raise ValueError("分析输入已变化")

    def lookup(self, request: AnalysisRequest) -> AnalysisResult | None:
        """用实际有序输入匹配缓存，允许全年和日期范围复用同一结果。"""
        self._check_request(request)
        return self._cache.lookup(request.posts)

    def accept_analysis(self, request: AnalysisRequest, result: AnalysisResult) -> None:
        """校验输入后提交结果。年度分析只更新回顾，主分析同时清空成图。"""
        self._check_request(request)
        self._cache.remember(request.posts, result)
        if request.annual:
            self._review_result = result
            return
        self._analysis = result
        self._stale_reason = None
        self._analysis_version += 1
        self._clear_output()
        if (
            self._review_result is not None
            and self._timeline
            and request.posts == tuple(r.post for r in self._timeline.review.records)
        ):
            self._review_result = result

    @property
    def layout(self) -> Layout:
        """返回当前排版和已应用蒙版。"""
        return self._layout

    def mask_defaults(self) -> TextMaskSettings:
        """编辑时沿用已应用的文字蒙版，新建时使用当前字体和画布尺寸。"""
        mask = self._layout.mask
        if mask and mask.recipe:
            return mask.recipe
        width, height = self._layout.canvas
        return TextMaskSettings(
            font_path=self._layout.settings.font_path, width=width, height=height
        )

    def set_layout(self, layout: Layout) -> None:
        """更新排版，清除已失效的成图。蒙版会覆盖普通画布的宽高。"""
        if layout == self._layout:
            return
        if self._output is not None and (
            layout.mask != self._layout.mask
            or layout.settings.font_path is None
            or layout.config() != self._layout.config()
        ):
            self._clear_output()
        self._layout = layout
        self._layout_version += 1

    def _clear_output(self) -> None:
        """仅在实际移除成图时递增图片版本。"""
        if self._output is not None:
            self._output = None
            self._image_version += 1

    @property
    def output(self) -> WordCloudResult | None:
        """返回当前成图及其可复用的词语布局。"""
        return self._output

    def accept_output(self, revision: Revision, result: WordCloudResult) -> None:
        """只接受与开始生成时版本相同的成图，成功后更新导出版本。"""
        if (
            self.revision != revision
            or not self._analysis
            or not self._analysis.terms
            or self._layout.settings.font_path is None
        ):
            raise ValueError("成图输入已变化")
        self._output = result
        self._image_version += 1

    @property
    def export_png(self) -> bytes | None:
        """仅提供与当前分析、排版均匹配的 PNG 字节。"""
        return self._output.png if self._output else None
