"""统一管理一个工作台的素材、分析结果、排版与成图。"""

from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path
from time import monotonic

from wordkeep.engines.analysis import AnalysisResult, Term
from wordkeep.engines.cloud import WordCloudResult

from .analysis import (
    AnalysisDiff,
    AnalysisDisplay,
    AnalysisInputs,
    AnalysisRequest,
    AnalysisScope,
    StaleReason,
)
from .analysis_cache import AnalysisCache
from .articles import Article, merge_articles
from .cloud import CloudOutput, Layout, OutputStatus, TextMaskSettings
from .records import Record
from .timeline import AnalysisRange, AnnualSummary, Timeline
from .wordlists import WordEdits


@dataclass(frozen=True, slots=True)
class Revision:
    """标识一次工作台操作依赖的原文、范围、分析、排版和成图版本。"""

    source: int
    period: AnalysisRange | None
    analysis: int
    layout: int
    image: int


class Workspace:
    """每个打开的工作台只维护一份可写状态，通过不可变值向外提供数据。"""

    def __init__(
        self,
        *,
        layout: Layout | None = None,
        text_mask: TextMaskSettings | None = None,
        zoom: str = "fit",
        clock: Callable[[], float] = monotonic,
    ) -> None:
        """创建独享的分析缓存，按恢复的排版偏好初始化空白工作区。"""
        self._cache = AnalysisCache()
        self._timeline: Timeline | None = None
        self._records_path: Path | None = None
        self._articles: tuple[Article, ...] = ()
        self._removed: tuple[Article, ...] = ()
        self._clock = clock
        self._undo_until = 0.0
        self._source_version = 0
        self._inputs: AnalysisInputs | None = None
        self._display: AnalysisDisplay | None = None
        self._review_result: AnalysisResult | None = None
        self._analysis_version = 0
        self._generation = 0
        self.edits = WordEdits()
        self._layout = layout or Layout()
        self._layout_version = 0
        self.text_mask = text_mask
        self.zoom = zoom
        self._image_version = 0
        self._output: CloudOutput | None = None
        self._previous: CloudOutput | None = None

    @property
    def revision(self) -> Revision:
        """获取可在后台工作完成或导出前再次比对的版本。"""
        return Revision(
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
    def articles(self) -> tuple[Article, ...]:
        """按导入顺序提供普通文章。"""
        return self._articles

    def _reset_source(self) -> None:
        self._source_version += 1
        self._timeline = None
        self._records_path = None
        self._articles = self._removed = ()
        self._display = None
        self._invalidate_analysis()
        self.edits = WordEdits()
        self._clear_output(keep=False)

    def load_records(self, path: Path, records: tuple[Record, ...]) -> None:
        """确认替换后载入带日期记录，重置筛选、年度、词表草稿和结果。"""
        timeline = Timeline.start(records)
        self._reset_source()
        self._records_path = path
        self._timeline = timeline

    def replace_articles(self, articles: tuple[Article, ...]) -> None:
        """接受整批替换。删除最后一篇并确认后用空元组回到首页。"""
        items = merge_articles((), articles)
        self._reset_source()
        self._articles = items

    def append_articles(self, changes: tuple[Article, ...]) -> None:
        """按标识更新或追加文章，单独修改标题保留分析结果与成图。"""
        if not changes:
            return
        if self._timeline:
            raise ValueError("记录与文章不能混合追加")
        if not self._articles:
            self.replace_articles(changes)
            return
        updated = merge_articles(self._articles, changes)
        if tuple(a.post for a in updated) == tuple(a.post for a in self._articles):
            self._articles = updated
            self.clear_undo()
            return
        self._change_articles(updated)

    def _change_articles(self, updated: tuple[Article, ...]) -> None:
        self._articles = updated
        self.clear_undo()
        self._source_version += 1
        self._display = None
        self._invalidate_analysis()
        self._clear_output(keep=True)

    def remove_article(self, key: str) -> None:
        """移除文章并保留一次撤销机会。最后一篇通过确认替换流程清空。"""
        updated = tuple(a for a in self._articles if a.post.id != key)
        if len(updated) == len(self._articles):
            return
        if not updated:
            raise ValueError("移除最后一篇文章需要确认")
        previous = self._articles
        self._change_articles(updated)
        self._removed = previous
        self._undo_until = self._clock() + 8

    @property
    def can_undo(self) -> bool:
        """最近一次移除后八秒内可以撤销，时钟由调用方按需注入。"""
        return bool(self._removed) and self._clock() < self._undo_until

    def undo_remove(self) -> None:
        """按原位置恢复刚移除的文章，集合版本继续递增。"""
        if self.can_undo:
            self._change_articles(self._removed)
        else:
            self.clear_undo()

    def clear_undo(self) -> None:
        """在操作超时或后续操作生效时结束撤销机会。"""
        self._removed = ()

    def _require_timeline(self) -> Timeline:
        if self._timeline is None:
            raise ValueError("当前没有带日期的记录")
        return self._timeline

    def set_dates(self, start: date, end: date) -> None:
        """按完整的起止日期筛选，清除先前的图表选择。"""
        self._timeline = replace(
            self._require_timeline(), period=AnalysisRange(start, end), selection=None
        )

    def set_year(self, year: int | None) -> None:
        """选择分析年份，传入 None 恢复整份文件。"""
        self._timeline = self._require_timeline().set_year(year)

    def set_review_year(self, year: int) -> None:
        """只切换回顾年份，保持当前分析时段和主词频表。"""
        timeline = self._require_timeline()
        if year != timeline.review.year:
            self._timeline = replace(
                timeline, review=AnnualSummary.for_year(year, timeline.records)
            )
            self._review_result = None

    def set_period(self, kind: str, key: str) -> None:
        """将分析范围设为当前回顾年份的月份、日期或小时。"""
        self._timeline = self._require_timeline().select(kind, key)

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
        """同步配置，传入 None 标记读取失败，保留上次结果供对照。"""
        if self._inputs != inputs:
            self._inputs = inputs
            self._invalidate_analysis()

    def _invalidate_analysis(self) -> None:
        # 输入代次只在配置或来源变化时递增。切换范围允许复用此前的计算。
        self._generation += 1
        self._analysis_version += 1
        self._review_result = None
        self.clear_cache()

    def clear_cache(self) -> None:
        """释放分析缓存，保留正在展示的词频和成图。"""
        self._cache.clear()

    @property
    def display(self) -> AnalysisDisplay | None:
        """返回上一次展示的分析及其输入，供比较变化。"""
        return self._display

    @property
    def stale_reason(self) -> StaleReason | None:
        """返回主词频表过期原因，尚未分析时为空。"""
        if self._display is None:
            return None
        return self._display.stale_reason(self._inputs, self._generation, self.scope)

    @property
    def current_analysis(self) -> AnalysisResult | None:
        """只有输入和范围都有效时才向成图流程提供词频。"""
        if self._display is not None and self.stale_reason is None:
            return self._display.result
        return None

    @property
    def review_result(self) -> AnalysisResult | None:
        """返回所选回顾年份的分析，与主词频表的显示范围独立。"""
        return self._review_result

    @property
    def keywords(self) -> tuple[Term, ...]:
        """年度回顾最多使用前 24 个关键词。"""
        return self._review_result.terms[:24] if self._review_result else ()

    def request(self, *, annual: bool = False) -> AnalysisRequest:
        """捕获本次分析需要的有序正文、配置和范围。"""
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

    def _check_request(self, request: AnalysisRequest) -> None:
        if request != self.request(annual=request.annual):
            raise ValueError("分析输入已变化")

    def lookup(self, request: AnalysisRequest) -> AnalysisResult | None:
        """用实际有序输入匹配缓存，允许全年和日期范围复用同一结果。"""
        self._check_request(request)
        return self._cache.lookup(request.posts)

    def accept_analysis(
        self, request: AnalysisRequest, result: AnalysisResult
    ) -> AnalysisDiff | None:
        """校验输入后提交结果。年度分析只更新回顾，主分析保留上次成图。"""
        self._check_request(request)
        self._cache.remember(request.posts, result)
        if request.annual:
            self._review_result = result
            return None
        previous = self._display
        self._display = AnalysisDisplay(request, result)
        self._analysis_version += 1
        self.edits.rebase(request.inputs.lists)
        self.clear_undo()
        self._clear_output(keep=True)
        if (
            self._review_result is not None
            and self._timeline
            and request.posts == tuple(r.post for r in self._timeline.review.records)
        ):
            self._review_result = result
        if previous and previous.request.posts == request.posts:
            return AnalysisDiff.between(previous.result, result)
        return None

    @property
    def layout(self) -> Layout:
        """返回当前排版和已应用蒙版。"""
        return self._layout

    def mask_defaults(self) -> TextMaskSettings:
        """优先恢复上次编辑的文字，否则沿用当前字体和有效画布大小。"""
        if self.text_mask is not None:
            return self.text_mask
        width, height = self._layout.canvas
        return TextMaskSettings(
            font_path=self._layout.settings.font_path, width=width, height=height
        )

    def set_layout(self, layout: Layout) -> None:
        """仅当排版值真正改变时递增版本。"""
        if layout != self._layout:
            self._layout = layout
            self._layout_version += 1

    def _clear_output(self, *, keep: bool) -> None:
        if not keep:
            self._previous = None
        elif self._output is not None:
            self._previous = self._output
        self._output = None
        self._image_version += 1

    @property
    def output(self) -> CloudOutput | None:
        """返回本次分析生成的图片和排版依据。"""
        return self._output

    @property
    def output_status(self) -> OutputStatus:
        """判断可导出性，优先报告分析失效。"""
        if self._output is None:
            return OutputStatus.EMPTY
        if self.current_analysis is None:
            return OutputStatus.ANALYSIS
        return self._output.status(self._layout)

    @property
    def previous(self) -> CloudOutput | None:
        """分析或排版过期时展示旧图，重新分析后继续保留至生成新图。"""
        if self._output:
            return None if self.output_status == OutputStatus.CURRENT else self._output
        return self._previous

    @property
    def can_recolor(self) -> bool:
        """判断当前分析能否直接对原布局换色。"""
        return bool(
            self.current_analysis
            and self._output
            and self._output.can_recolor(self._layout)
        )

    def accept_output(self, revision: Revision, result: WordCloudResult) -> None:
        """只接受与开始生成时版本相同的成图，成功后更新导出版本。"""
        analysis = self.current_analysis
        if self.revision != revision or not analysis or not analysis.terms:
            raise ValueError("成图输入已变化")
        self._output = CloudOutput(
            result, self._layout.config(), self._layout.mask, analysis.post_count
        )
        self._previous = None
        self._image_version += 1

    @property
    def export_png(self) -> bytes | None:
        """仅提供与当前分析、排版均匹配的 PNG 字节。"""
        if self._output and self.output_status == OutputStatus.CURRENT:
            return self._output.result.png
        return None
