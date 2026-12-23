"""读取工作台快照和词频，统一界面与命令的操作条件。"""

from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum
from itertools import islice
from operator import attrgetter
from typing import Literal

from wordkeep.application.tasks import Reason, Status, Task, TaskRunner
from wordkeep.domain.analysis import StaleReason
from wordkeep.domain.cloud import TextMaskSettings
from wordkeep.domain.sources import AnalysisRange, AnalysisScope, Scope, Selection
from wordkeep.domain.wordlists import Membership
from wordkeep.domain.workspace import Revision, SourceKind, Workspace
from wordkeep.engines.analysis import Term

type TermField = Literal["word", "occurrences", "document_count"]


class Action(StrEnum):
    """工作台操作类别，供命令和界面共用可用性判断。"""

    IMPORT = "import"
    REMOVE_DOCUMENT = "remove_document"
    REMOVE_FILE = "remove_file"
    ANALYSIS_SETTINGS = "analysis_settings"
    REVIEW = "review"
    WORDS = "words"
    WORD_LIST = "word_list"
    MASK = "mask"
    ANALYZE = "analyze"
    SCOPE = "scope"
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
class DateDraft:
    """未提交的日期输入只适用于开始编辑时的原文版本。"""

    source: int
    start: str
    end: str


@dataclass(frozen=True, slots=True)
class AnalysisSettings:
    """当前统计使用的词长和次数下限。"""

    min_occurrences: int
    min_word_length: int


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
    mask_recipe: TextMaskSettings | None
    mask_font_size: int | None

    @property
    def mask_kind(self) -> Literal["none", "text", "image"]:
        """区分普通画布、文字蒙版和图片蒙版。"""
        if self.mask is None:
            return "none"
        return "text" if self.mask_recipe else "image"


@dataclass(frozen=True, slots=True)
class Output:
    """当前成图的实际像素尺寸和排入的词数。"""

    width: int
    height: int
    rendered_words: int


@dataclass(frozen=True, slots=True)
class WordListSummary:
    """按生效归属统计的词条数，跨表重复的词只计入个人词典。"""

    dictionary: int
    stopwords: int


@dataclass(frozen=True, slots=True)
class WordChange:
    """单个词的归属预查，前后相同表示该词已经在目标归属中。"""

    word: str
    before: Membership
    after: Membership


@dataclass(frozen=True, slots=True)
class Version:
    """跨入口操作的校验依据，同时记录工作区修订、回顾年份和图表选择。"""

    revision: Revision
    review_year: int | None
    selection: Selection | None


type Expected = Version | Revision | None


@dataclass(frozen=True, slots=True)
class Snapshot:
    """从当前工作区和任务一次性取得的不可变状态。"""

    revision: Revision
    source: SourceKind
    filename: str
    total_count: int
    dated_count: int
    date_bounds: AnalysisRange | None
    scope_count: int
    missing_count: int
    years: tuple[int, ...]
    selection: Selection | None
    word_lists: WordListSummary | None
    review_year: int | None
    analysis_settings: AnalysisSettings | None
    empty_hint: str
    term_count: int | None
    stale_reason: StaleReason | None
    layout: Layout
    output: Output | None
    task: Task | None
    confirmation: Reason | None
    error: str
    closing: bool
    in_settings: bool
    dialog_open: bool
    date_draft: DateDraft | None

    @property
    def version(self) -> Version:
        """根据同一份快照派生版本，进度通知和纯界面操作不改变版本。"""
        return Version(self.revision, self.review_year, self.selection)

    @property
    def has_output(self) -> bool:
        """是否已有当前排版的成图。"""
        return self.output is not None

    @property
    def scope(self) -> AnalysisScope | None:
        """提供与版本校验一致的当前范围。"""
        return self.revision.scope

    @property
    def undated_count(self) -> int:
        """返回全部原文中没有日期的篇数。"""
        return self.total_count - self.dated_count

    @property
    def period(self) -> AnalysisRange | None:
        """日期输入框显示明确的时段，全部原文都有日期时也可展示其跨度。"""
        if isinstance(self.scope, AnalysisRange):
            return self.scope
        if self.scope is Scope.ALL and not self.undated_count:
            return self.date_bounds
        return None

    @property
    def exportable(self) -> bool:
        """当前成图和工作台状态都允许导出时返回 True。"""
        return self.unavailable(Action.EXPORT) is None

    def outside_after_append(self, before: Snapshot) -> int:
        """追加保留选定范围，用总数和范围内的增量计算新增的范围外篇数。"""
        return (self.total_count - before.total_count) - (
            self.scope_count - before.scope_count
        )

    def _scope_reason(self) -> Reason | None:
        """区分尚未导入和当前范围内没有原文。"""
        if self.source == "empty":
            return Reason.NO_SOURCE
        return None if self.scope_count else Reason.EMPTY_SCOPE

    def unavailable(
        self, action: Action, *, expected: Expected = None, from_settings: bool = False
    ) -> Reason | None:
        """先校验预期版本，再核对任务、界面占用和业务条件。"""
        if expected is not None and expected not in (self.revision, self.version):
            return Reason.REVISION_CHANGED
        if self.closing:
            return Reason.CLOSING
        if self.task and self.task.status != Status.WAITING:
            allow_period = action == Action.PERIOD and self.task.kind == "annual"
            allow_scope = (
                action in (Action.SCOPE, Action.PERIOD)
                and self.task.kind == "aggregate"
            )
            if not allow_period and not allow_scope:
                return Reason.BUSY
        # 设置页保存自己的草稿时可继续完成离开确认，其他入口等待用户处理。
        saving = (
            from_settings and action == Action.ANALYSIS_SETTINGS and self.in_settings
        )
        if self.confirmation and not (
            saving and self.confirmation == Reason.CONFIRM_SETTINGS
        ):
            return self.confirmation
        if self.in_settings and not saving:
            return Reason.SETTINGS
        if self.dialog_open:
            return Reason.DIALOG
        if self.date_draft and action in (
            Action.ANALYZE,
            Action.GENERATE,
            Action.EXPORT,
        ):
            return Reason.INVALID_PERIOD
        if action == Action.REMOVE_DOCUMENT:
            return self._scope_reason()
        if action in (Action.SCOPE, Action.REMOVE_FILE):
            return None if self.total_count else Reason.NO_SOURCE
        if action == Action.WORD_LIST:
            return None if self.word_lists is not None else Reason.NO_WORD_LISTS
        if action in (
            Action.IMPORT,
            Action.ANALYSIS_SETTINGS,
            Action.LAYOUT,
            Action.MASK,
        ):
            return None
        if action in (Action.PERIOD, Action.REVIEW):
            if not self.total_count:
                return Reason.NO_SOURCE
            return None if self.dated_count else Reason.EMPTY_SCOPE
        if action == Action.ANALYZE:
            return self._scope_reason()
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
    """单个词的出现总次数、命中篇数和当前生效的归属。"""

    word: str
    occurrences: int
    document_count: int
    membership: Membership = Membership.NORMAL


SHORT_TEXT_LIMIT = 400


def _empty_hint(lengths: Iterable[int], minimum: int) -> str:
    """按输入长度和实际最少出现次数解释空结果。"""
    lines = []
    total = 0
    for size in lengths:
        total += size
        if total >= SHORT_TEXT_LIMIT:
            break
    else:
        lines.append("输入的文字可能太短了。")
    lines.append(
        f"一个词至少出现 {minimum} 次，才能放进词云。"
        if minimum > 1
        else "只出现 1 次的词也可以放进词云。"
    )
    lines.append("你可以在设置里调整「最少出现次数」。")
    return "\n".join(lines)


def snapshot(
    work: Workspace,
    jobs: TaskRunner,
    interaction: Interaction,
    date_draft: DateDraft | None = None,
) -> Snapshot:
    """按同一份领域状态派生来源、分析、排版、任务与确认信息。"""
    timeline, documents = work.timeline, work.documents
    entries = work.visible_documents
    total = len(documents)
    source = work.source
    if source == "articles":
        filename = documents[0].label if total == 1 else f"{total:,} 篇文章"
    elif source == "records":
        filename = work.records_path.name if work.records_path else f"{total:,} 篇原文"
    else:
        filename = f"{total:,} 篇原文" if documents else ""
    settings, mask = work.layout.settings, work.layout.mask
    confirmation = jobs.current.reason if jobs.current else None
    if confirmation is None and interaction.confirming_settings:
        confirmation = Reason.CONFIRM_SETTINGS
    analysis = work.current_analysis
    lists = work.inputs.lists.words if work.inputs else None
    config = work.inputs.config if work.inputs else None
    hint = ""
    if config and analysis is not None and not analysis.terms:
        hint = _empty_hint(
            (len(entry.post.text) for entry in entries), config.min_occurrences
        )
    output = work.output
    return Snapshot(
        revision=work.revision,
        source=source,
        filename=filename,
        total_count=total,
        dated_count=len(timeline.records) if timeline else 0,
        date_bounds=timeline.bounds if timeline else None,
        scope_count=len(entries),
        missing_count=work.missing_count,
        years=timeline.years if timeline else (),
        review_year=work.review_year,
        selection=work.selection,
        word_lists=WordListSummary(len(lists.dictionary), len(lists.stopwords))
        if lists
        else None,
        analysis_settings=AnalysisSettings(
            config.min_occurrences, config.min_word_length
        )
        if config
        else None,
        empty_hint=hint,
        term_count=len(analysis.terms) if analysis is not None else None,
        stale_reason=work.stale_reason,
        layout=Layout(
            *work.layout.canvas,
            settings.max_words,
            settings.scale,
            str(settings.font_path or ""),
            settings.colormap,
            mask.name if mask else None,
            mask.recipe if mask else None,
            mask.font_size if mask else None,
        ),
        output=Output(output.width, output.height, len(output.layout.placements))
        if output
        else None,
        task=jobs.task,
        confirmation=confirmation,
        error=jobs.error,
        closing=jobs.closing,
        in_settings=interaction.in_settings,
        dialog_open=interaction.dialog_open,
        date_draft=date_draft
        if date_draft and date_draft.source == work.revision.source
        else None,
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
    assert work.inputs is not None
    lists = work.inputs.lists
    key = query.strip().casefold()
    rows: Iterable[Term] = result.terms
    if key:
        rows = (t for t in result.terms if key in t.text.casefold())
    # 引擎已经按出现次数降序排列，默认查询只遍历到当前页末尾。
    if sort_by != "occurrences" or ascending:
        field = "text" if sort_by == "word" else sort_by
        rows = sorted(rows, key=attrgetter(field), reverse=not ascending)
    return tuple(
        TermCount(t.text, t.occurrences, t.document_count, lists.membership(t.text))
        for t in islice(rows, offset, offset + limit)
    )
