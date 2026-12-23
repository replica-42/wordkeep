"""工作台的统一命令与查询入口，所有操作在创建工作台的线程发起。"""

from collections.abc import Callable, Iterable, Sequence
from concurrent.futures import Executor
from datetime import date
from pathlib import Path

from wordkeep.application.analysis import change_period
from wordkeep.application.cloud import apply_resources, prepare_mask
from wordkeep.application.settings import (
    Preferences,
    WordListEditor,
    save_word_lists,
    sync_inputs,
)
from wordkeep.application.sources import DocumentScope, ImportReview
from wordkeep.application.tasks import Dispatch, Operation, Reason, Status
from wordkeep.application.workbench import lifecycle, queries
from wordkeep.application.workbench.bootstrap import Workbench
from wordkeep.application.workbench.queries import (
    Action,
    DateDraft,
    Expected,
    Interaction,
    Snapshot,
    TermCount,
    Version,
    WordChange,
)
from wordkeep.domain.analysis import MAX_MIN_OCCURRENCES
from wordkeep.domain.cloud import Mask, TextMaskSettings
from wordkeep.domain.sources import Batch, Scope
from wordkeep.domain.wordlists import Membership, WordListSnapshot
from wordkeep.domain.workspace import Revision, Workspace
from wordkeep.engines.analysis import AnalysisRunner
from wordkeep.infrastructure.system import SystemFont


class WorkbenchAPI:
    """为一个工作台提供单一操作入口，持有一份工作区和一条前台任务队列。"""

    def __init__(
        self,
        preferences: Preferences | None = None,
        *,
        runner: AnalysisRunner | None = None,
        dispatch: Dispatch | None = None,
        executor: Executor | None = None,
    ) -> None:
        """恢复本地工作区。默认同步执行，传入 dispatch 可将完成回调投回宿主。"""
        self._work = Workbench(preferences or Preferences(), runner, dispatch, executor)
        self.changed = self._work.jobs.changed
        self._interaction = Interaction()
        self._dates: DateDraft | None = None

    @property
    def workspace(self) -> Workspace:
        """各条命令共同操作的工作区。"""
        return self._work.workspace

    @property
    def preferences(self) -> Preferences:
        """当前工作台读写设置和词表的入口。"""
        return self._work.preferences

    @property
    def revision(self) -> Revision:
        """捕获当前工作区版本，供导出时校验。"""
        return self.workspace.revision

    @property
    def version(self) -> Version:
        """返回跨入口命令通过 expected 校验的版本。"""
        return self.snapshot().version

    @property
    def confirmation(self) -> Reason | None:
        """当前需要用户处理的确认事项。"""
        return self.snapshot().confirmation

    @property
    def import_review(self) -> ImportReview | None:
        """当前待确认的文件清单及追加方式。"""
        return self._work.sources.confirmation.review

    def snapshot(self) -> Snapshot:
        """派生只读工作台快照，保留当前阅读位置。"""
        return queries.snapshot(
            self.workspace, self._work.jobs, self._interaction, self._dates
        )

    def documents(self) -> DocumentScope:
        """捕获当前范围的有序原文和词语命中关系。"""
        work = self.workspace
        analysis = work.current_analysis
        return DocumentScope(work.visible_documents, analysis.terms if analysis else ())

    def terms(
        self,
        query: str = "",
        *,
        offset: int = 0,
        limit: int = 50,
        sort_by: queries.TermField = "occurrences",
        ascending: bool = False,
    ) -> tuple[TermCount, ...]:
        """返回当前有效分析中匹配 query 的 TermCount 元组。

        query 按子串匹配，忽略首尾空白和大小写。sort_by 可选 word、
        occurrences 或 document_count，默认按出现次数降序。先筛选和排序，
        再跳过 offset 条，最多返回 limit 条。排序只影响本次查询。

        Raises:
            ValueError: 偏移量或条数为负数、排序字段无效或排序方向类型错误。
        """
        return queries.terms(self.workspace, query, offset, limit, sort_by, ascending)

    def _word_lists(self) -> WordListSnapshot:
        """只读取工作区当前生效的两张词表。"""
        inputs = self.workspace.inputs
        if inputs is None:
            raise ValueError("无法读取当前词表")
        return inputs.lists

    def word_list(
        self, kind: Membership, *, offset: int = 0, limit: int = 50
    ) -> tuple[str, ...]:
        """按词语升序分页返回个人词典或停用词中的有效词条。"""
        if offset < 0 or limit < 0:
            raise ValueError("偏移量和条数必须是非负整数")
        lists = self._word_lists().words
        if kind == Membership.DICTIONARY:
            entries = lists.dictionary
        elif kind == Membership.STOPWORDS:
            entries = lists.stopwords
        else:
            raise ValueError("请选择个人词典或停用词")
        return tuple(sorted(entries)[offset : offset + limit])

    def memberships(self, words: Iterable[str]) -> dict[str, Membership]:
        """按输入顺序返回指定词的生效归属，可查询尚未进入词频表的词。"""
        return self._word_lists().memberships(words)

    def preview_word_membership(
        self, words: Iterable[str], target: Membership
    ) -> tuple[WordChange, ...]:
        """预查整批词的归属变化，保留已在目标表中的词。"""
        target = Membership(target)
        return tuple(
            WordChange(word, before, target)
            for word, before in self.memberships(words).items()
        )

    def unavailable(
        self, action: Action, *, expected: Expected = None
    ) -> Reason | None:
        """返回界面和命令共用的阻止原因，允许操作时为 None。"""
        return self.snapshot().unavailable(action, expected=expected)

    def set_interaction(self, state: Interaction) -> None:
        """由宿主同步设置页、对话框和确认状态。"""
        if state != self._interaction:
            self._interaction = state
            self.changed.emit()

    def dismiss_error(self) -> None:
        """清除当前错误提示。"""
        if self._work.jobs.error:
            self._work.jobs.error = ""
            self.changed.emit()

    def import_files(
        self,
        paths: Sequence[Path],
        *,
        append: bool = False,
        confirmed: bool = False,
        on_batch: Callable[[Batch], None] | None = None,
        expected: Expected = None,
    ) -> Operation:
        """统一读取记录文件、普通文档、目录与 ZIP。

        append=True 时保留当前筛选并追加原文。confirmed=True 表示调用方已确认
        本次操作，直接提交全部可用项。on_batch 在工作台线程接收本次扫描结果。
        默认由窗口确认替换和批量选择。批量导入返回等待选择的操作，
        查看 import_review 后用同一任务号提交行号。下面使用默认同步执行方式。

        >>> from tempfile import TemporaryDirectory
        >>> with TemporaryDirectory() as folder:
        ...     root = Path(folder)
        ...     api = WorkbenchAPI(Preferences(root / "profile"))
        ...     paths = [root / "a.txt", root / "b.txt"]
        ...     for path in paths:
        ...         _ = path.write_text(path.stem, encoding="utf-8")
        ...     op = api.import_files(paths)
        ...     op.status.value, op.reason.value
        ...     sorted(api.import_review.batch.selected)
        ...     api.accept_import([1], task_id=op.task_id).status.value
        ...     api.snapshot().filename
        ...     api.shutdown()
        ('waiting', 'import_review')
        [0, 1]
        'succeeded'
        'b.txt'
        """
        if reason := self.unavailable(Action.IMPORT, expected=expected):
            return Operation.blocked(reason)
        return self._work.sources.load(
            tuple(paths), append, confirmed=confirmed, on_batch=on_batch
        )

    def remove_document(
        self, key: str, *, confirmed: bool = False, expected: Expected = None
    ) -> Operation:
        """按标识移除当前范围内的原文，最后一篇默认交给窗口确认。"""
        if reason := self.unavailable(Action.REMOVE_DOCUMENT, expected=expected):
            return Operation.blocked(reason)
        review = self.workspace.review_result is not None
        op = self._work.sources.remove(key, confirmed=confirmed)
        return self._after_removal(op, review)

    def _after_removal(self, op: Operation, review: bool) -> Operation:
        """移除成功后汇总剩余原文，未确认或未覆盖的范围保留原有操作结果。"""
        if op.status == Status.SUCCEEDED and self.workspace.documents:
            refreshed = self._work.analysis.refresh(review=review)
            if refreshed.task_id or refreshed.error:
                return refreshed
        return op

    def files(self) -> tuple[tuple[Path, int], ...]:
        """按文件名和完整路径列出工作区中的来源及其剩余篇数，包含筛选范围外的原文。"""
        counts = self.workspace.file_counts
        return tuple(
            (path, counts[path])
            for path in sorted(counts, key=lambda p: (p.name.casefold(), str(p)))
        )

    @property
    def removing_file(self) -> Path | None:
        """返回窗口正在确认移除的来源文件。"""
        return self._work.sources.confirmation.removing_file

    def remove_file(
        self, path: Path, *, confirmed: bool = False, expected: Expected = None
    ) -> Operation:
        """移除来源文件关联的全部原文。调用方已确认时直接生效，保留磁盘文件。"""
        if reason := self.unavailable(Action.REMOVE_FILE, expected=expected):
            return Operation.blocked(reason)
        review = self.workspace.review_result is not None
        op = self._work.sources.confirmation.remove_file(path, confirmed=confirmed)
        return self._after_removal(op, review)

    def accept_import(
        self, selected: Iterable[int] | None = None, *, task_id: str | None = None
    ) -> Operation:
        """按导入清单中从 0 开始的行号选择文件，省略 selected 时导入全部可用项。

        至少选择一个可用文件。每个记录文件占一行，选中后导入其中全部可用记录。
        传入 task_id 可限定要确认的导入任务。按清单的 append 标志追加或替换原文，
        返回原导入操作的结果。
        """
        return self._work.sources.confirmation.accept(selected, task_id)

    def confirm_replace(
        self, accepted: bool, *, task_id: str | None = None
    ) -> Operation:
        """确认替换全部、移除来源文件或移除工作区最后一篇原文。"""
        removing = self._work.sources.confirmation.removing_file is not None
        review = self.workspace.review_result is not None
        op = self._work.sources.confirmation.replace(accepted, task_id)
        return self._after_removal(op, review) if removing else op

    def cancel_import(self, task_id: str | None = None) -> Operation:
        """取消等待中的导入确认。"""
        return self._work.sources.confirmation.cancel(task_id)

    def _period(
        self,
        change: Callable[[], None],
        expected: Expected,
        action: Action = Action.PERIOD,
        *,
        change_scope: bool = True,
    ) -> Operation:
        """按当前交互状态判断能否切换范围，再交给时段命令执行。"""
        state = self.snapshot()
        if reason := state.unavailable(action, expected=expected):
            return Operation.blocked(reason)

        finish_edit = change_scope and state.date_draft is not None

        def apply() -> None:
            """成功提交分析范围时结束编辑，校验失败或单独切换回顾年份时保留草稿。"""
            change()
            if change_scope:
                self._dates = None

        op = change_period(
            self.workspace, self._work.jobs, apply, notify_if_unchanged=finish_edit
        )
        if op.status != Status.SUCCEEDED or state.scope == self.workspace.scope:
            return op
        self._work.jobs.supersede_aggregation()
        return self._work.analysis.refresh()

    def edit_dates(self, start: str, end: str, *, submit: bool = True) -> Operation:
        """接收日期草稿，提交时将有效的起止日期应用到当前原文集合。"""
        if reason := self.unavailable(Action.PERIOD):
            return Operation.blocked(reason)
        if submit:
            try:
                left, right = date.fromisoformat(start), date.fromisoformat(end)
            except ValueError:
                pass
            else:
                if left <= right:
                    return self.set_dates(left, right)
        draft = DateDraft(self.revision.source, start, end)
        if self._dates != draft:
            self._dates = draft
            self.changed.emit()
        return Operation.blocked(Reason.INVALID_PERIOD) if submit else Operation()

    def set_period(
        self, kind: str, key: str, *, year: int | None = None, expected: Expected = None
    ) -> Operation:
        """一次提交年份和时段，省略 year 时沿用回顾年份，重复选择保持当前时段。

        kind 为 "month" 时，key 是月份字符串，如 "3"。选日用 "day" 和
        "2025-03-01" 这样的日期，选小时用 "hour" 和 "0" 到 "23"。
        返回的 Operation 区分无效时段与时段内没有原文两种情况。
        """
        timeline = self.workspace.timeline
        switch_year = year is not None and timeline and year != timeline.year
        return self._period(
            lambda: self.workspace.set_period(kind, key, year=year),
            expected,
            Action.REVIEW if switch_year else Action.PERIOD,
        )

    def clear_period(self, *, expected: Expected = None) -> Operation:
        """清除图表选择，恢复所选时段所属的全年。"""
        return self._period(self.workspace.clear_period, expected)

    def set_scope(self, scope: Scope, *, expected: Expected = None) -> Operation:
        """切换全部内容与无日期原文，成功时结束日期编辑。"""
        if not isinstance(scope, Scope):
            return Operation.blocked(Reason.INVALID_ARGUMENT)
        return self._period(
            lambda: self.workspace.set_scope(scope), expected, Action.SCOPE
        )

    def set_year(self, year: int | None, *, expected: Expected = None) -> Operation:
        """选择分析年份，None 表示包括无日期原文的全部内容。"""
        if year is None:
            return self.set_scope(Scope.ALL, expected=expected)
        return self._period(lambda: self.workspace.set_year(year), expected)

    def set_dates(
        self, start: date, end: date, *, expected: Expected = None
    ) -> Operation:
        """设置包含首尾日期的分析范围。"""
        return self._period(lambda: self.workspace.set_dates(start, end), expected)

    def set_review_year(self, year: int, *, expected: Expected = None) -> Operation:
        """切换回顾年份，保留主分析范围。"""
        return self._period(
            lambda: self.workspace.set_review_year(year),
            expected,
            Action.REVIEW,
            change_scope=False,
        )

    def analyze(self, *, expected: Expected = None) -> Operation:
        """分析当前范围，已有有效结果时保留词频和成图。"""
        if reason := self.unavailable(Action.ANALYZE, expected=expected):
            return Operation.blocked(reason)
        return self._work.analysis.analyze(annual=False)

    def analyze_year(self, *, expected: Expected = None) -> Operation:
        """按回顾年份计算年度关键词，独立于当前分析时段。"""
        if reason := self.unavailable(Action.REVIEW, expected=expected):
            return Operation.blocked(reason)
        return self._work.analysis.analyze(annual=True)

    def set_word_membership(
        self, words: Iterable[str], target: Membership, *, expected: Expected = None
    ) -> Operation:
        """从有效的词频表中改词，阻止基于过期分析的行操作。"""
        return self._save_membership(words, target, Action.WORDS, expected)

    def update_word_list(
        self, words: Iterable[str], target: Membership, *, expected: Expected = None
    ) -> Operation:
        """全局设置一批词的归属，允许在导入和分析前使用。"""
        return self._save_membership(words, target, Action.WORD_LIST, expected)

    def _save_membership(
        self,
        words: Iterable[str],
        target: Membership,
        action: Action,
        expected: Expected,
    ) -> Operation:
        """共用归属计算和两张词表的冲突检查，整批保存后通知一次。"""
        if reason := self.unavailable(action, expected=expected):
            return Operation.blocked(reason)
        inputs = self.workspace.inputs
        assert inputs is not None
        try:
            after = inputs.lists.with_membership(words, target)
        except TypeError, ValueError:
            return Operation.blocked(Reason.INVALID_ARGUMENT)
        try:
            save_word_lists(self.workspace, self.preferences, inputs, after)
        except (ValueError, OSError) as exc:
            return self._work.jobs.fail(exc)
        if inputs.lists != after or self._work.jobs.error:
            self._work.jobs.error = ""
            self.changed.emit()
        return Operation()

    def edit_word_list(self, kind: Membership) -> WordListEditor:
        """打开一份整表草稿，读取、冲突或保存使分析失效时通知所有订阅方。"""
        return WordListEditor(
            self.workspace, self.preferences, kind, changed=self.changed.emit
        )

    def set_analysis_settings(
        self,
        min_occurrences: int,
        *,
        expected: Expected = None,
        from_settings: bool = False,
    ) -> Operation:
        """保存全局最少出现次数，复用分析条件同步和失效规则。设置页可提交自身草稿。"""
        state = self.snapshot()
        if reason := state.unavailable(
            Action.ANALYSIS_SETTINGS, expected=expected, from_settings=from_settings
        ):
            return Operation.blocked(reason)
        if (
            type(min_occurrences) is not int
            or not 1 <= min_occurrences <= MAX_MIN_OCCURRENCES
        ):
            return Operation.blocked(Reason.INVALID_ARGUMENT)
        # 设置页的草稿基于打开时的磁盘值，保存时以用户提交的草稿为准。
        if (
            not from_settings
            and state.analysis_settings
            and state.analysis_settings.min_occurrences == min_occurrences
        ):
            return Operation()
        try:
            self.preferences.set_analysis(min_occurrences)
        except (ValueError, OSError) as exc:
            return self._work.jobs.fail(exc)
        return self.refresh_inputs()

    def refresh_inputs(self) -> Operation:
        """设置或整表保存后重新读取输入，清除失效的分析和成图。"""
        if self._work.jobs.closing:
            return Operation.blocked(Reason.CLOSING)
        review = self.workspace.review_result is not None
        try:
            sync_inputs(self.workspace, self.preferences)
        except (ValueError, OSError) as exc:
            return self._work.jobs.fail(exc)
        self._work.jobs.error = ""
        self.changed.emit()
        return self._work.analysis.refresh(review=review)

    def initialize_layout(
        self, fonts: tuple[SystemFont, ...], palettes: tuple[str, ...]
    ) -> None:
        """在所属线程补齐启动时的默认字体与调色盘，已选选项优先。"""
        if self._work.jobs.closing:
            return
        before = self.revision
        apply_resources(self.workspace, fonts, palettes)
        if before != self.revision:
            self.changed.emit()

    def clear_cache(self) -> Operation:
        """设置页清理分析缓存、换色字形和标注器，保留当前工作内容。"""
        if self._work.jobs.closing:
            return Operation.blocked(Reason.CLOSING)
        if self._work.jobs.current:
            return Operation.blocked(Reason.BUSY)
        self._work.analysis.clear_cache()
        self.changed.emit()
        return Operation()

    def set_layout(
        self, key: str, value: str | int | float, *, expected: Expected = None
    ) -> Operation:
        """设置 width、height、max_words、scale、font 或 colormap。"""
        if reason := self.unavailable(Action.LAYOUT, expected=expected):
            return Operation.blocked(reason)
        return self._work.cloud.update(key, value)

    @staticmethod
    def preview_mask(value: TextMaskSettings | Path) -> Mask:
        """返回轮廓图、实际尺寸和文字字号，保留工作区及界面草稿。

        读取或试排失败时抛出 OSError 或 ValueError。调用方可在后台执行预览。
        """
        return prepare_mask(value)

    def set_mask(
        self, value: TextMaskSettings | Mask | Path | None, *, expected: Expected = None
    ) -> Operation:
        """应用完整文字配方、图片路径或已确认的 Mask，传入 None 恢复普通画布。

        正在生成或换色时返回 BUSY，任务结束后可以应用蒙版。
        """
        if reason := self.unavailable(Action.MASK, expected=expected):
            return Operation.blocked(reason)
        return self._work.cloud.mask(value)

    def generate_cloud(
        self, *, force: bool = False, expected: Expected = None
    ) -> Operation:
        """生成词云，已有有效成图时仅在 force=True 时重新排版。"""
        state = self.snapshot()
        if reason := state.unavailable(Action.GENERATE, expected=expected):
            return Operation.blocked(reason)
        if state.has_output and not force:
            return Operation()
        return self._work.cloud.render()

    def _export(
        self, path: Path, expected: Expected, glyphs: bool, *, overwrite: bool = True
    ) -> Operation:
        """依次校验预览版本与导出条件，再保存 PNG 或按字裁切的 ZIP。"""
        if reason := self.unavailable(Action.EXPORT, expected=expected):
            return Operation.blocked(reason)
        return self._work.cloud.export(path, glyphs=glyphs, overwrite=overwrite)

    def export_png(
        self, path: Path, *, expected: Expected = None, overwrite: bool = True
    ) -> Operation:
        """按版本导出当前 PNG。overwrite=False 时只允许创建新文件。"""
        return self._export(path, expected, False, overwrite=overwrite)

    def export_glyph_zip(self, path: Path, *, expected: Expected = None) -> Operation:
        """将文字蒙版的当前成图按字裁剪并导出为 ZIP。"""
        return self._export(path, expected, True)

    def cancel(self, task_id: str | None = None) -> Operation:
        """请求取消指定的运行中任务，保留之前的分析和成图。"""
        return self._work.jobs.cancel(task_id)

    def request_close(self) -> Operation:
        """请求退出，取消运行中的计算并在交付时完成清理。"""
        return lifecycle.request_close(self._work, self.confirmation)

    def shutdown(self) -> None:
        """结束任务，清理导入确认及模型和分析缓存。"""
        lifecycle.shutdown(self._work)
