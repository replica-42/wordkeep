"""统一管理一个工作台的素材、分析结果、排版与成图。"""

from collections import Counter
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path
from typing import Literal
from uuid import uuid4

from wordkeep.domain.analysis import (
    AnalysisInputs,
    AnalysisRequest,
    AnalysisScope,
    StaleReason,
)
from wordkeep.domain.cloud import Layout, TextMaskSettings
from wordkeep.domain.sources import (
    AnalysisRange,
    Document,
    DocumentCollection,
    Scope,
    Selection,
    Timeline,
    select_period,
)
from wordkeep.engines.analysis import AnalysisResult, DocumentStatistics, Term
from wordkeep.engines.cloud import WordCloudResult

type SourceKind = Literal["articles", "records", "mixed", "empty"]


@dataclass(frozen=True, slots=True)
class Revision:
    """标识工作台实例及其原文、范围、分析、排版和成图版本。"""

    workspace_id: str
    source: int
    scope: AnalysisScope | None
    analysis: int
    layout: int
    image: int


class Workspace:
    """每个打开的工作台只维护一份可写状态，通过不可变值向外提供数据。"""

    def __init__(self, *, layout: Layout | None = None) -> None:
        """创建独享的分析缓存，按恢复的排版偏好初始化空白工作区。"""
        self._id = uuid4().hex
        self._statistics: dict[str, DocumentStatistics] = {}
        self._collection = DocumentCollection()
        self._source_version = 0
        self._inputs: AnalysisInputs | None = None
        self._analysis: AnalysisResult | None = None
        self._stale_reason: StaleReason | None = None
        self._review_result: AnalysisResult | None = None
        self._analysis_version = 0
        self._review_version = 0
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
            self.scope,
            self._analysis_version,
            self._layout_version,
            self._image_version,
        )

    @property
    def documents(self) -> tuple[Document, ...]:
        """全部原文，按当地时间倒序和无日期原文的导入顺序排列。"""
        return self._collection.documents

    @property
    def visible_documents(self) -> tuple[Document, ...]:
        """列表、查询和主分析共用的当前范围。"""
        return self._collection.visible

    @property
    def timeline(self) -> Timeline | None:
        """提供有日期原文的时间索引。"""
        return self._collection.timeline

    @property
    def source(self) -> SourceKind:
        """从导入来源派生清单类型，日期能力由时间索引决定。"""
        if not self.documents:
            return "empty"
        if self._collection.article_count == len(self.documents):
            return "articles"
        return "mixed" if self._collection.article_count else "records"

    @property
    def records_path(self) -> Path | None:
        """仅在全部原文来自同一份记录文件时提供其路径。"""
        return self._collection.records_path

    def _install(
        self, updated: DocumentCollection, *, replace_all: bool = False
    ) -> None:
        """替换全部时重置结果。增删时按主范围和回顾年份分别核对有序原文。"""
        before = self._collection
        if updated is before:
            return
        self._collection = updated
        self._source_version += 1
        if replace_all:
            self._invalidate_analysis()
            return

        # 增删沿用原有的不可变文档。范围外的改动保留已提交的词频和原图。
        if before.visible != updated.visible:
            self._clear_analysis(None)
        if self._review_result is not None and (
            not before.timeline
            or not updated.timeline
            or before.timeline.year != updated.timeline.year
            or before.timeline.review.records != updated.timeline.review.records
        ):
            self._set_review_result(None)
        if len(updated.documents) < len(before.documents):
            remaining = {item.post.id for item in updated.documents}
            for key in self._statistics.keys() - remaining:
                del self._statistics[key]

    def replace_documents(self, documents: tuple[Document, ...]) -> None:
        """替换后选中全部原文。确认移除最后一篇后，传入空元组回到首页。"""
        self._install(DocumentCollection.build(documents), replace_all=True)

    def append_documents(self, documents: tuple[Document, ...]) -> None:
        """保留现有标识和筛选，追加不同来源的原文。"""
        if documents:
            self._install(
                DocumentCollection.build(
                    self.documents + documents, previous=self._collection
                )
            )

    def remove_document(self, key: str) -> None:
        """按内部标识从工作区移除原文，磁盘文件保持原样。"""
        self._install(self._collection.remove(key))

    @property
    def file_counts(self) -> dict[Path, int]:
        """从全部原文按实际文件路径统计剩余篇数，独立于日期筛选。"""
        return Counter(doc.origin.path for doc in self.documents)

    def remove_file(self, path: Path) -> None:
        """一次移除指定来源的全部原文，只更新一次版本并清空失效结果。"""
        self._install(self._collection.remove_file(path))

    @property
    def scope(self) -> AnalysisScope | None:
        """当前范围为全部、无日期或指定日期和时段，空工作区返回 None。"""
        return self._collection.scope

    @property
    def selection(self) -> Selection | None:
        """返回当前图表选择，手动输入日期时为空。"""
        focus = self._collection.focus
        return focus if isinstance(focus, Selection) else None

    @property
    def review_year(self) -> int | None:
        """读取回顾年份，保留年度统计的按需计算。"""
        return self.timeline.year if self.timeline else None

    def _require_timeline(self) -> Timeline:
        """日期操作要求至少有一篇原文带日期。"""
        if self.timeline is None:
            raise ValueError("当前没有带日期的记录")
        return self.timeline

    def _set_range(self, updated: DocumentCollection) -> None:
        """分别判断年度和主分析的有效性，同一时段切换选择方式时保留成图。"""
        if self.review_year != (updated.timeline.year if updated.timeline else None):
            self._set_review_result(None)
        if self.visible_documents != updated.visible:
            self._clear_analysis(None)
        self._collection = updated

    def set_scope(self, scope: AnalysisScope) -> None:
        """切换到全部、无日期或明确的日期范围，清除图表选择。"""
        if isinstance(scope, AnalysisRange):
            self._require_timeline()
        self._set_range(self._collection.select(scope))

    def set_dates(self, start: date, end: date) -> None:
        """仅选中起止日期内的原文，包含首尾两天。"""
        self.set_scope(AnalysisRange(start, end))

    def set_year(self, year: int | None) -> None:
        """选择分析年份，传入 None 恢复全部原文。"""
        if year is None:
            self.set_scope(Scope.ALL)
            return
        if year not in self._require_timeline().years:
            raise ValueError("该年没有记录")
        self.set_scope(AnalysisRange.year(year))

    def set_review_year(self, year: int) -> None:
        """只切换回顾年份，保持当前分析范围和主词频表。"""
        timeline = self._require_timeline().for_year(year)
        self._set_range(replace(self._collection, timeline=timeline))

    def set_period(self, kind: str, key: str, *, year: int | None = None) -> None:
        """一次切换回顾年份和图表时段，校验失败时保留原来的范围和结果。"""
        timeline = self._require_timeline()
        if year is not None:
            timeline = timeline.for_year(year)
        selection = select_period(timeline.year, kind, key)
        self._set_range(replace(self._collection, timeline=timeline).select(selection))

    def clear_period(self) -> None:
        """清除图表选择，回到选中时段所属的全年。"""
        if self.selection:
            self.set_year(self.selection.period.start.year)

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
        if reason is None:
            return
        if before and inputs and before.can_reuse_statistics(inputs):
            self._set_review_result(None)
            self._clear_analysis(None if self._statistics else reason)
        else:
            self._invalidate_analysis(reason)

    def _set_review_result(self, result: AnalysisResult | None) -> None:
        """年度请求独立校验，切换主分析范围时保留正在计算的年度任务。"""
        self._review_version += 1
        self._review_result = result

    def _invalidate_analysis(self, reason: StaleReason | None = None) -> None:
        """替换全部原文或改变生效的分析条件后，清空两类结果和全部缓存。"""
        self._set_review_result(None)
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
        """释放分析缓存和换色字形，保留正在展示的词频和成图。"""
        self._statistics.clear()
        if self._output is not None and self._output.renderer is not None:
            self._output = replace(self._output, renderer=None)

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

    def _request_version(self, annual: bool) -> tuple[str, int, int]:
        """来源变更后拒绝旧任务的回调，已提交结果按各自的输入独立保留。"""
        target = self._review_version if annual else self._analysis_version
        return self._id, self._source_version, target

    def request(self, *, annual: bool = False) -> AnalysisRequest:
        """捕获本次分析需要的有序正文、配置和范围，返回 AnalysisRequest。

        annual=True 时按回顾年份取全年记录。缺少分析设置、范围内没有原文，
        或在全部原文均无日期时请求年度分析，均抛出 ValueError。
        """
        if self._inputs is None:
            raise ValueError("未读取分析设置或词表")
        if annual:
            summary = self._require_timeline().review
            scope: AnalysisScope | None = AnalysisRange.year(summary.year)
            entries = summary.records
        else:
            scope = self.scope
            entries = self.visible_documents
        if scope is None or not entries:
            raise ValueError("当前范围没有原文")
        posts = tuple(entry.post for entry in entries)
        return AnalysisRequest(
            self._request_version(annual), scope, self._inputs, posts, annual
        )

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
        >>> work.replace_documents((march, june))
        >>> main, review = work.request(), work.request(annual=True)
        >>> work.set_period("month", "3")
        >>> work.matches(main), work.matches(review)
        (False, True)
        """
        if (
            request.version != self._request_version(request.annual)
            or request.inputs.change_reason(self._inputs) is not None
        ):
            return False
        if request.annual:
            if not self.timeline:
                return False
            scope: AnalysisScope | None = AnalysisRange.year(self.timeline.year)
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

    @property
    def missing_count(self) -> int:
        """当前范围仍需分词的篇数。已分析的空篇也计入覆盖范围。"""
        if self._analysis is not None or len(self._statistics) == len(self.documents):
            return 0
        if self.scope is Scope.ALL:
            return len(self.documents) - len(self._statistics)
        if not self._statistics:
            return len(self.visible_documents)
        return sum(d.post.id not in self._statistics for d in self.visible_documents)

    def statistics_for(self, request: AnalysisRequest) -> dict[str, DocumentStatistics]:
        """按请求顺序取出已有的不可变条目，后台任务只读本次快照。"""
        self._check_request(request)
        return {
            p.id: self._statistics[p.id]
            for p in request.posts
            if p.id in self._statistics
        }

    def lookup(self, request: AnalysisRequest) -> AnalysisResult | None:
        """只复用正在展示的主词频和年度结果，两者输入相同时共享对象。"""
        self._check_request(request)
        result = self._review_result if request.annual else self._analysis
        other = self._analysis if request.annual else self._review_result
        if result is not None or other is None or not self.timeline:
            return result
        if self.visible_documents == self.timeline.review.records:
            return other
        return None

    def accept_analysis(
        self,
        request: AnalysisRequest,
        result: AnalysisResult,
        *,
        added: dict[str, DocumentStatistics] | None = None,
    ) -> None:
        """校验版本和整批标识后，同时提交新增统计及其范围结果。"""
        self._check_request(request)
        if added is not None:
            missing = {p.id for p in request.posts if p.id not in self._statistics}
            if added.keys() != missing:
                raise ValueError("逐篇统计与待分析的原文不一致")
            self._statistics.update(added)
        if request.annual:
            self._set_review_result(result)
            return
        self._analysis = result
        self._stale_reason = None
        self._analysis_version += 1
        self._clear_output()
        if (
            self._review_result is not None
            and self.timeline
            and self.visible_documents == self.timeline.review.records
        ):
            self._set_review_result(result)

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
