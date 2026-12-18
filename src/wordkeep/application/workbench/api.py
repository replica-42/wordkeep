"""工作台的统一命令与查询入口，所有操作在创建工作台的线程发起。"""

from collections.abc import Callable, Iterable, Sequence
from concurrent.futures import Executor
from datetime import date
from pathlib import Path

from wordkeep.application.analysis import change_period
from wordkeep.application.cloud import apply_resources
from wordkeep.application.settings import (
    Preferences,
    WordListEditor,
    save_word_lists,
    sync_inputs,
)
from wordkeep.application.sources import ImportReview
from wordkeep.application.tasks import Dispatch, Operation, Reason
from wordkeep.application.workbench import lifecycle, queries
from wordkeep.application.workbench.bootstrap import Workbench
from wordkeep.application.workbench.queries import (
    Action,
    Interaction,
    Snapshot,
    TermCount,
)
from wordkeep.domain.cloud import Mask
from wordkeep.domain.wordlists import Membership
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
    def confirmation(self) -> Reason | None:
        """当前需要用户处理的确认事项。"""
        return self.snapshot().confirmation

    @property
    def import_review(self) -> ImportReview | None:
        """当前待确认的文章清单及追加方式。"""
        return self._work.sources.confirmation.review

    def snapshot(self) -> Snapshot:
        """派生只读工作台快照，保留当前阅读位置。"""
        return queries.snapshot(self.workspace, self._work.jobs, self._interaction)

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

    def unavailable(self, action: Action) -> Reason | None:
        """返回界面和命令共用的阻止原因，允许操作时为 None。"""
        return self.snapshot().unavailable(action)

    def set_interaction(self, state: Interaction) -> None:
        """由宿主同步设置页和对话框的占用情况。"""
        if state != self._interaction:
            self._interaction = state
            self.changed.emit()

    def dismiss_error(self) -> None:
        """清除当前错误提示。"""
        if self._work.jobs.error:
            self._work.jobs.error = ""
            self.changed.emit()

    def import_files(self, paths: Sequence[Path], *, append: bool = False) -> Operation:
        """读取一份记录文件，或扫描多份文档、目录与 ZIP。

        append=True 时向已有文章追加新文章。多篇导入返回等待选择的操作，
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
        if reason := self.unavailable(Action.IMPORT):
            return Operation.blocked(reason)
        return self._work.sources.load(tuple(paths), append)

    def remove_article(self, key: str) -> Operation:
        """按原文标识移除文章，最后一篇需要确认。"""
        if reason := self.unavailable(Action.IMPORT):
            return Operation.blocked(reason)
        return self._work.sources.remove(key)

    def accept_import(
        self, selected: Iterable[int] | None = None, *, task_id: int | None = None
    ) -> Operation:
        """按导入清单中从 0 开始的行号选择新文章，省略 selected 时导入全部可用项。

        传入 task_id 可限定要确认的导入任务。选中至少一行可用文章后，按
        清单的 append 标志追加或替换文章，返回原导入操作的结果。
        """
        return self._work.sources.confirmation.accept(selected, task_id)

    def confirm_replace(
        self, accepted: bool, *, task_id: int | None = None
    ) -> Operation:
        """确认切换来源或移除最后一篇文章。"""
        return self._work.sources.confirmation.replace(accepted, task_id)

    def cancel_import(self, task_id: int | None = None) -> Operation:
        """取消等待中的导入确认。"""
        return self._work.sources.confirmation.cancel(task_id)

    def _period(
        self, change: Callable[[], None], action: Action = Action.PERIOD
    ) -> Operation:
        """按当前交互状态判断能否切换范围，再交给时段命令执行。"""
        if reason := self.unavailable(action):
            return Operation.blocked(reason)
        return change_period(self.workspace, self._work.jobs, change)

    def set_period(self, kind: str, key: str) -> Operation:
        """选择回顾年份内的时段，重复选择保持当前时段。

        kind 为 "month" 时，key 是月份字符串，如 "3"。选日用 "day" 和
        "2025-03-01" 这样的日期，选小时用 "hour" 和 "0" 到 "23"。
        返回的 Operation 区分无效时段与时段内没有记录两种情况。
        """
        return self._period(lambda: self.workspace.set_period(kind, key))

    def clear_period(self) -> Operation:
        """清除图表选择，恢复所选时段所属的全年。"""
        return self._period(self.workspace.clear_period)

    def set_year(self, year: int | None) -> Operation:
        """选择分析年份，None 表示全部记录。"""
        if (
            year is None
            and self._work.jobs.current
            and self._work.jobs.current.kind == "annual"
        ):
            return Operation.blocked(Reason.BUSY)
        return self._period(lambda: self.workspace.set_year(year))

    def set_dates(self, start: date, end: date) -> Operation:
        """设置包含首尾日期的分析范围。"""
        return self._period(lambda: self.workspace.set_dates(start, end))

    def set_review_year(self, year: int) -> Operation:
        """切换回顾年份，保留主分析范围。"""
        return self._period(lambda: self.workspace.set_review_year(year), Action.REVIEW)

    def analyze(self, *, force: bool = False) -> Operation:
        """分析当前范围。force=True 跳过展示结果和工作区缓存。"""
        if reason := self.unavailable(Action.ANALYZE):
            return Operation.blocked(reason)
        return self._work.analysis.analyze(annual=False, force=force)

    def analyze_year(self, *, force: bool = False) -> Operation:
        """按回顾年份计算年度关键词，独立于当前分析时段。"""
        if reason := self.unavailable(Action.REVIEW):
            return Operation.blocked(reason)
        return self._work.analysis.analyze(annual=True, force=force)

    def set_word_membership(
        self, words: Iterable[str], target: Membership
    ) -> Operation:
        """直接保存一个或多个词的归属。词表变更后由用户单独发起分析。"""
        if reason := self.unavailable(Action.WORDS):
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

    def refresh_inputs(self) -> Operation:
        """设置或整表保存后重新读取输入，清除失效的分析和成图。"""
        if self._work.jobs.closing:
            return Operation.blocked(Reason.CLOSING)
        try:
            sync_inputs(self.workspace, self.preferences)
        except (ValueError, OSError) as exc:
            return self._work.jobs.fail(exc)
        self.changed.emit()
        return Operation()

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
        """设置页清理分析缓存和标注器，保留当前工作内容。"""
        if self._work.jobs.closing:
            return Operation.blocked(Reason.CLOSING)
        if self._work.jobs.current:
            return Operation.blocked(Reason.BUSY)
        self._work.analysis.clear_cache()
        self.changed.emit()
        return Operation()

    def set_layout(self, key: str, value: str | int | float) -> Operation:
        """设置 width、height、max_words、scale、font 或 colormap。"""
        if reason := self.unavailable(Action.LAYOUT):
            return Operation.blocked(reason)
        return self._work.cloud.update(key, value)

    def set_mask(self, value: Mask | Path | None) -> Operation:
        """传入图片路径或已确认的 Mask 应用蒙版，传入 None 恢复普通画布。

        生成期间切换蒙版会使旧成图请求过期。
        """
        if reason := self.unavailable(Action.MASK):
            return Operation.blocked(reason)
        return self._work.cloud.mask(value)

    def generate_cloud(self, *, force: bool = False) -> Operation:
        """生成词云，已有有效成图时仅在 force=True 时重新排版。"""
        state = self.snapshot()
        if reason := state.unavailable(Action.GENERATE):
            return Operation.blocked(reason)
        if state.has_output and not force:
            return Operation()
        return self._work.cloud.render()

    def _export(self, path: Path, expected: Revision | None, glyphs: bool) -> Operation:
        """依次校验预览版本与导出条件，再保存 PNG 或按字裁切的 ZIP。"""
        state = self.snapshot()
        if expected is not None and expected != state.revision:
            return Operation.blocked(Reason.REVISION_CHANGED)
        if reason := state.unavailable(Action.EXPORT):
            return Operation.blocked(reason)
        return self._work.cloud.export(path, glyphs=glyphs)

    def export_png(self, path: Path, *, expected: Revision | None = None) -> Operation:
        """导出当前 PNG，版本与 expected 不同时保留原文件。"""
        return self._export(path, expected, False)

    def export_glyph_zip(
        self, path: Path, *, expected: Revision | None = None
    ) -> Operation:
        """将文字蒙版的当前成图按字裁剪并导出为 ZIP。"""
        return self._export(path, expected, True)

    def cancel(self, task_id: int | None = None) -> Operation:
        """请求取消指定的运行中任务，保留之前的分析和成图。"""
        return self._work.jobs.cancel(task_id)

    def request_close(self) -> Operation:
        """请求退出，取消运行中的计算并在交付时完成清理。"""
        return lifecycle.request_close(self._work, self.confirmation)

    def shutdown(self) -> None:
        """结束任务，清理导入确认及模型和分析缓存。"""
        lifecycle.shutdown(self._work)
