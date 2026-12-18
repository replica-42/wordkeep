"""读取工作台快照和词频，统一界面与命令的操作条件。"""

from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum
from itertools import islice
from operator import attrgetter
from typing import Literal

from wordkeep.application.tasks import Reason, Status, Task, TaskRunner
from wordkeep.domain.analysis import StaleReason
from wordkeep.domain.sources import AnalysisRange
from wordkeep.domain.workspace import Revision, Workspace
from wordkeep.engines.analysis import Term

type TermField = Literal["word", "occurrences", "document_count"]


class Action(StrEnum):
    """工作台操作类别，供命令和界面共用可用性判断。"""

    IMPORT = "import"
    REVIEW = "review"
    WORDS = "words"
    MASK = "mask"
    ANALYZE = "analyze"
    PERIOD = "period"
    LAYOUT = "layout"
    GENERATE = "generate"
    EXPORT = "export"


@dataclass(frozen=True, slots=True)
class Interaction:
    """宿主提供的操作限制，设置页有待处理的确认时优先报告该原因。"""

    in_settings: bool = False
    dialog_open: bool = False
    confirming_settings: bool = False


@dataclass(frozen=True, slots=True)
class Layout:
    """按当前蒙版计算的画布、字体与配色选项。"""

    width: int
    height: int
    max_words: int
    scale: float
    font: str
    colormap: str
    mask: str | None


@dataclass(frozen=True, slots=True)
class Snapshot:
    """从当前工作区和任务一次性取得的不可变状态。"""

    revision: Revision
    source: Literal["articles", "records", "empty"]
    filename: str
    total_count: int
    scope_count: int
    review_year: int | None
    term_count: int | None
    stale_reason: StaleReason | None
    layout: Layout
    has_output: bool
    task: Task | None
    confirmation: Reason | None
    error: str
    closing: bool
    in_settings: bool
    dialog_open: bool

    @property
    def period(self) -> AnalysisRange | None:
        """返回带日期记录的当前分析范围。"""
        return self.revision.period

    @property
    def exportable(self) -> bool:
        """当前成图和工作台状态都允许导出时返回 True。"""
        return self.unavailable(Action.EXPORT) is None

    def _analysis_reason(self) -> Reason | None:
        """区分尚未导入、日期无效和有效范围内没有记录三种情况。"""
        if self.source == "empty":
            return Reason.NO_SOURCE
        if self.source == "records" and self.period is None:
            return Reason.INVALID_PERIOD
        return None if self.scope_count else Reason.EMPTY_SCOPE

    def unavailable(self, action: Action) -> Reason | None:
        """按关闭、忙碌、待确认、界面占用和业务条件的顺序给出阻止原因。"""
        if self.closing:
            return Reason.CLOSING
        if self.task and self.task.status != Status.WAITING:
            allow_period = action == Action.PERIOD and self.task.kind == "annual"
            allow_mask = action == Action.MASK and self.task.kind in (
                "generate",
                "recolor",
            )
            if not allow_period and not allow_mask:
                return Reason.BUSY
        if self.confirmation:
            return self.confirmation
        if self.in_settings:
            return Reason.SETTINGS
        if self.dialog_open:
            return Reason.DIALOG
        if action in (Action.IMPORT, Action.LAYOUT, Action.MASK):
            return None
        if action in (Action.PERIOD, Action.REVIEW):
            return None if self.source == "records" else Reason.NO_SOURCE
        if action == Action.ANALYZE:
            return self._analysis_reason()
        if self.stale_reason:
            return Reason.STALE_ANALYSIS
        if self.term_count is None:
            return Reason.NO_ANALYSIS
        if action == Action.WORDS:
            return None
        if not self.term_count:
            return Reason.NO_TERMS
        if not self.layout.font:
            return Reason.NO_FONT
        if action == Action.EXPORT and not self.has_output:
            return Reason.NO_OUTPUT
        return None


@dataclass(frozen=True, slots=True)
class TermCount:
    """单个词的出现总次数和命中篇数。"""

    word: str
    occurrences: int
    document_count: int


def snapshot(
    work: Workspace,
    jobs: TaskRunner,
    interaction: Interaction,
) -> Snapshot:
    """按同一份领域状态派生来源、分析、排版、任务与确认信息。"""
    timeline, articles = work.timeline, work.articles
    filename = work.records_path.name if work.records_path else ""
    if articles:
        filename = (
            articles[0].title if len(articles) == 1 else f"{len(articles):,} 篇文章"
        )
    settings, mask = work.layout.settings, work.layout.mask
    confirmation = jobs.current.reason if jobs.current else None
    if confirmation is None and interaction.confirming_settings:
        confirmation = Reason.CONFIRM_SETTINGS
    analysis = work.current_analysis
    return Snapshot(
        revision=work.revision,
        source="records" if timeline else "articles" if articles else "empty",
        filename=filename,
        total_count=len(timeline.records) if timeline else len(articles),
        scope_count=len(timeline.visible) if timeline else len(articles),
        review_year=timeline.review.year if timeline else None,
        term_count=len(analysis.terms) if analysis is not None else None,
        stale_reason=work.stale_reason,
        layout=Layout(
            *work.layout.canvas,
            settings.max_words,
            settings.scale,
            str(settings.font_path or ""),
            settings.colormap,
            mask.name if mask else None,
        ),
        has_output=work.output is not None,
        task=jobs.task,
        confirmation=confirmation,
        error=jobs.error,
        closing=jobs.closing,
        in_settings=interaction.in_settings,
        dialog_open=interaction.dialog_open,
    )


def terms(
    work: Workspace,
    query: str,
    offset: int,
    limit: int,
    sort_by: TermField,
    ascending: bool,
) -> tuple[TermCount, ...]:
    """过滤有效词频，按需对全部命中项稳定排序，最后截取指定页。"""
    if offset < 0 or limit < 0:
        raise ValueError("偏移量和条数必须是非负整数")
    if (
        sort_by not in ("word", "occurrences", "document_count")
        or type(ascending) is not bool
    ):
        raise ValueError("词频排序字段或方向无效")
    result = work.current_analysis
    if result is None or limit == 0:
        return ()
    key = query.strip().casefold()
    rows: Iterable[Term] = result.terms
    if key:
        rows = (t for t in result.terms if key in t.text.casefold())
    # 引擎已经按出现次数降序排列，默认查询只遍历到当前页末尾。
    if sort_by != "occurrences" or ascending:
        field = "text" if sort_by == "word" else sort_by
        rows = sorted(rows, key=attrgetter(field), reverse=not ascending)
    return tuple(
        TermCount(t.text, t.occurrences, t.document_count)
        for t in islice(rows, offset, offset + limit)
    )
