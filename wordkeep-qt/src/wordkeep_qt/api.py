"""Public workbench queries and commands. Use on the owning Qt thread."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from itertools import islice
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from .analysis import StaleReason
from .article_files import FORMATS
from .operations import Operation, Reason, Status
from .posts import AnalysisRange
from .tables import PAGE_SIZE

if TYPE_CHECKING:
    from .controller import Workbench


class Action(StrEnum):
    IMPORT = "import"
    ANALYZE = "analyze"
    PERIOD = "period"
    LAYOUT = "layout"
    GENERATE = "generate"
    EXPORT = "export"


@dataclass(frozen=True, slots=True)
class Revision:
    """Identifies the inputs and image of one workbench, not a saved copy."""

    source: int
    period: AnalysisRange | None
    analysis: int
    layout: int
    image: int


@dataclass(frozen=True, slots=True)
class Layout:
    width: int
    height: int
    max_words: int
    scale: float
    font: str
    colormap: str
    mask: str | None


@dataclass(frozen=True, slots=True)
class Task:
    id: int
    kind: str
    status: Status
    progress: float | None
    cancellable: bool


@dataclass(frozen=True, slots=True)
class Snapshot:
    revision: Revision
    source: Literal["articles", "records", "empty"]
    filename: str
    total_count: int
    scope_count: int
    review_year: int | None
    term_count: int | None
    stale_reason: StaleReason | None
    pending_edits: tuple[tuple[str, str], ...]
    layout: Layout
    has_output: bool
    output_current: bool
    task: Task | None
    confirmation: Reason | None
    error: str
    closing: bool
    in_settings: bool
    editing: bool
    dialog_open: bool

    @property
    def period(self) -> AnalysisRange | None:
        return self.revision.period

    @property
    def exportable(self) -> bool:
        return self.unavailable(Action.EXPORT) is None

    @property
    def can_reanalyze_from_settings(self) -> bool:
        # Saving closes settings and resolves the settings confirmation first.
        return (
            not self.pending_edits
            and not self.closing
            and not self.task
            and not self.editing
            and self.confirmation in (None, Reason.CONFIRM_SETTINGS)
            and self._analysis_reason() is None
        )

    def _analysis_reason(self) -> Reason | None:
        if self.source == "empty":
            return Reason.NO_SOURCE
        if self.source == "records" and self.period is None:
            return Reason.INVALID_PERIOD
        return None if self.scope_count else Reason.EMPTY_SCOPE

    def unavailable(self, action: Action) -> Reason | None:
        """Evaluate the same rules for controls and commands at one point in time."""
        if self.closing:
            return Reason.CLOSING
        if self.task and self.task.status != Status.WAITING:
            if action != Action.PERIOD or self.task.kind != "annual":
                return Reason.BUSY
        if self.confirmation:
            return self.confirmation
        if self.in_settings:
            return Reason.SETTINGS
        if self.editing:
            return Reason.EDITING
        if self.dialog_open:
            return Reason.DIALOG
        if action in (Action.IMPORT, Action.LAYOUT):
            return None
        if action == Action.PERIOD:
            return None if self.source == "records" else Reason.NO_SOURCE
        if action == Action.ANALYZE:
            return self._analysis_reason()
        if self.term_count is None:
            return Reason.NO_ANALYSIS
        if self.stale_reason:
            return Reason.STALE_ANALYSIS
        if not self.term_count:
            return Reason.NO_TERMS
        if not self.layout.font:
            return Reason.NO_FONT
        if action == Action.EXPORT:
            if not self.has_output:
                return Reason.NO_OUTPUT
            if not self.output_current:
                return Reason.STALE_OUTPUT
        return None


@dataclass(frozen=True, slots=True)
class TermCount:
    word: str
    occurrences: int
    document_count: int


class WorkbenchAPI:
    """Compute each read from the live models. Only the models own mutable data."""

    def __init__(self, work: Workbench) -> None:
        self._work = work

    @property
    def revision(self) -> Revision:
        w = self._work
        return Revision(
            w.articles.version,
            w.timeline.period,
            w.analysis.revision,
            w.studio.layout_revision,
            w.studio.image_version,
        )

    @property
    def confirmation(self) -> Reason | None:
        w = self._work
        if w.awaiting_word_edits:
            return Reason.CONFIRM_WORDS
        if w.articles.prompt:
            return Reason.CONFIRM_REPLACE
        if w.settings.prompt or w.settings.pending is not None:
            return Reason.CONFIRM_SETTINGS
        if w.articles.batch is not None:
            return Reason.IMPORT_REVIEW
        return None

    def snapshot(self) -> Snapshot:
        w = self._work
        articles, timeline, jobs = w.articles.items, w.timeline, w.jobs
        result = w.details.analysis
        options = w.studio.options
        operation = jobs.current or jobs.waiting
        task = None
        if operation:
            assert operation.task_id is not None
            task = Task(
                operation.task_id,
                operation.kind,
                operation.status,
                jobs.analysis_progress if jobs.analysis_progress >= 0 else None,
                jobs.cancellable,
            )
        return Snapshot(
            revision=self.revision,
            source="articles" if articles else "records" if timeline.posts else "empty",
            filename=w.filename,
            total_count=len(articles or timeline.posts),
            scope_count=len(articles or timeline.visible),
            review_year=w.review.year if timeline.posts else None,
            term_count=len(result.terms) if result is not None else None,
            stale_reason=w.analysis.stale_reason()
            if result is not None and w.current_analysis() is None
            else None,
            pending_edits=tuple(w.edits.pending.items()),
            layout=Layout(
                *options.canvas(),
                options.words,
                options.scale,
                options.font,
                options.colormap,
                options.mask.name if options.mask else None,
            ),
            has_output=w.studio.output is not None,
            output_current=w.studio.output_status.exportable,
            task=task,
            confirmation=self.confirmation,
            error=jobs.error,
            closing=jobs.closing,
            in_settings=w.in_settings,
            editing=w.articles.editing,
            dialog_open=w.dialog_open,
        )

    def terms(
        self, query: str = "", *, offset: int = 0, limit: int = PAGE_SIZE
    ) -> tuple[TermCount, ...]:
        """Query current counts in analysis order without touching the visible table."""
        if offset < 0 or limit < 0:
            raise ValueError("offset and limit must be non-negative")
        result = self._work.current_analysis()
        if result is None:
            return ()
        query = query.strip().casefold()

        rows = (t for t in result.terms if query in t.text.casefold())
        return tuple(
            TermCount(t.text, t.occurrences, t.document_count)
            for t in islice(rows, offset, offset + limit)
        )

    def unavailable(self, action: Action) -> Reason | None:
        return self.snapshot().unavailable(action)

    def import_files(self, paths: Sequence[Path], *, append: bool = False) -> Operation:
        if reason := self.unavailable(Action.IMPORT):
            return Operation.blocked(reason)
        w = self._work
        paths = list(paths)
        extensions = [p.suffix.lower() for p in paths if not p.is_dir()]
        if not paths:
            message = "请选择本地文件或文件夹。"
        elif any(ext in {".jsonl", ".ndjson"} for ext in extensions):
            if len(paths) == 1:
                return w.load_records(paths[0])
            message = "每次打开一份 JSONL 或 NDJSON，普通文章请单独导入。"
        elif all(ext in FORMATS or ext == ".zip" for ext in extensions):
            return w.articles.load(paths, append)
        else:
            message = (
                "请选择带日期的记录（JSONL、NDJSON）"
                "或普通文章（TXT、MD、DOC、DOCX、ZIP）。"
            )
        w.jobs.report_error(message)
        return Operation.failed(message)

    def set_period(self, kind: str, key: str) -> Operation:
        """Select a calendar period in the current review year, even on repeat."""
        if reason := self.unavailable(Action.PERIOD):
            return Operation.blocked(reason)
        w = self._work
        try:
            selection = w.review.summary.select_period(w.review.year, kind, key)
        except ValueError:
            return Operation.blocked(Reason.INVALID_PERIOD)
        if selection is None:
            return Operation.blocked(Reason.EMPTY_SCOPE)
        if not w.timeline.selection or w.timeline.period != selection.period:
            w.timeline.select(selection)
            w.detail_index = 1
            w.period_changed()
        return Operation()

    def clear_period(self) -> Operation:
        if reason := self.unavailable(Action.PERIOD):
            return Operation.blocked(reason)
        w = self._work
        if selection := w.timeline.selection:
            return self.set_year(selection.period.start.year)
        return Operation()

    def set_year(self, year: int | None) -> Operation:
        """Use the full file when year is None."""
        if reason := self.unavailable(Action.PERIOD):
            return Operation.blocked(reason)
        w = self._work
        if year is None and w.job:
            return Operation.blocked(Reason.BUSY)
        if year is not None and f"{year:04d}" not in w.timeline.years:
            return Operation.blocked(Reason.INVALID_PERIOD)
        w.update_dates(*w.timeline.year_dates(year))
        return Operation()

    def set_dates(self, start: date, end: date) -> Operation:
        if reason := self.unavailable(Action.PERIOD):
            return Operation.blocked(reason)
        if end < start:
            return Operation.blocked(Reason.INVALID_PERIOD)
        self._work.update_dates(start.isoformat(), end.isoformat())
        return Operation()

    def set_sort(self, column: int, ascending: bool) -> Operation:
        if column not in (0, 1, 2):
            return Operation.blocked(Reason.INVALID_ARGUMENT)
        w = self._work
        if (column, ascending) != (w.details.column, w.details.ascending):
            w.details.set_sort(column, ascending)
            w.termPageChanged.emit()
            w.termChanged.emit()
        return Operation()

    def analyze(self, *, force: bool = False) -> Operation:
        if reason := self.unavailable(Action.ANALYZE):
            return Operation.blocked(reason)
        w = self._work
        return w.run_analysis(
            w.articles.items or w.timeline.visible, annual=False, force=force
        )

    def cancel(self, task_id: int | None = None) -> Operation:
        jobs = self._work.jobs
        operation = jobs.current
        if (
            operation is None
            or not jobs.cancellable
            or (task_id is not None and task_id != operation.task_id)
        ):
            return Operation.blocked(Reason.NOT_CANCELLABLE)
        jobs.cancel()
        return operation

    def set_layout(self, key: str, value: str | int | float) -> Operation:
        if reason := self.unavailable(Action.LAYOUT):
            return Operation.blocked(reason)
        return self._work.studio.update_option(key, value)

    def generate_cloud(self, *, force: bool = False) -> Operation:
        snapshot = self.snapshot()
        if reason := snapshot.unavailable(Action.GENERATE):
            return Operation.blocked(reason)
        if snapshot.output_current and not force:
            return Operation()
        return self._work.studio.render()

    def export_png(self, path: Path, *, expected: Revision | None = None) -> Operation:
        snapshot = self.snapshot()
        if expected is not None and expected != snapshot.revision:
            return Operation.blocked(Reason.REVISION_CHANGED)
        if reason := snapshot.unavailable(Action.EXPORT):
            return Operation.blocked(reason)
        return self._work.save_png(path, share=False)
