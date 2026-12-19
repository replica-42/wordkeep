"""维护导入清单、待确认的原文替换或文件移除及对应的来源版本。"""

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from wordkeep.application.tasks import Operation, Reason, Status, TaskRunner
from wordkeep.domain.sources import Batch, Document
from wordkeep.domain.workspace import Workspace


@dataclass(frozen=True, slots=True)
class ImportReview:
    """供宿主展示的导入清单，默认选择由 batch.selected 给出。"""

    batch: Batch
    append: bool


class ImportConfirmation:
    """每次读取前捕获来源，确认时核对任务和来源版本。"""

    def __init__(self, workspace: Workspace, jobs: TaskRunner) -> None:
        """绑定工作台与任务执行器。"""
        self._work = workspace
        self._jobs = jobs
        self.review: ImportReview | None = None
        self._pending: tuple[Document, ...] | Path | None = None
        self._version = 0

    def begin(self) -> None:
        """在读取文件或等待确认前记住当前来源。"""
        self._version = self._work.revision.source

    def offer(self, batch: Batch, append: bool) -> Reason:
        """保存供用户选择的清单。"""
        self.review = ImportReview(batch, append)
        return Reason.IMPORT_REVIEW

    @property
    def removing_file(self) -> Path | None:
        """当前等待确认的文件路径。"""
        return self._pending if isinstance(self._pending, Path) else None

    def remove_last(self, *, confirmed: bool) -> Operation:
        """已按标识核对最后一篇时，通过空集合清空工作区。"""
        return self._remove((), confirmed)

    def remove_file(self, path: Path, *, confirmed: bool) -> Operation:
        """只接受当前工作区内的来源路径。"""
        if path not in self._work.file_counts:
            return Operation.blocked(Reason.INVALID_ARGUMENT)
        return self._remove(path, confirmed)

    def _remove(self, target: Path | tuple[()], confirmed: bool) -> Operation:
        """确认方式仅对本次移除生效，手动操作保留原任务号和来源版本。"""
        if confirmed:
            self._apply(target)
            self._jobs.changed.emit()
            return Operation()
        self.begin()
        self._pending = target
        kind = "remove_file" if isinstance(target, Path) else "remove"
        return self._jobs.prompt(kind, Reason.CONFIRM_REPLACE)

    def _apply(self, target: tuple[Document, ...] | Path) -> None:
        """两种确认方式共用来源移除和原文替换逻辑。"""
        if isinstance(target, Path):
            self._work.remove_file(target)
        else:
            self._work.replace_documents(target)

    def install(self, items: tuple[Document, ...], append: bool) -> None:
        """按已确认的导入方式追加或替换原文。"""
        if append:
            self._work.append_documents(items)
        else:
            self._work.replace_documents(items)

    def prepare_replacement(self, items: tuple[Document, ...]) -> Reason:
        """单个文件替换全部原文前，在窗口等待确认。"""
        self._pending = items
        return Reason.CONFIRM_REPLACE

    def _waiting(self, task_id: str | None, reason: Reason | None = None) -> bool:
        """核对等待中的操作，按提供的任务号和原因过滤迟到的确认。"""
        op = self._jobs.current
        return bool(
            op
            and op.status == Status.WAITING
            and task_id in (None, op.task_id)
            and (reason is None or op.reason == reason)
        )

    def clear(self) -> None:
        """释放尚未提交的导入内容。"""
        self.review = None
        self._pending = None

    def _finish(self, status: Status, reason: Reason | None = None) -> Operation:
        """清空导入草稿和待执行动作，再通知订阅者本次操作的终态。"""
        self.clear()
        return self._jobs.settle(status, reason)

    def cancel(self, task_id: str | None) -> Operation:
        """取消导入、替换或移除，保留工作区原状。"""
        if not self._waiting(task_id):
            return Operation.blocked(Reason.NOT_CANCELLABLE)
        return self._finish(Status.CANCELLED)

    def accept(self, selected: Iterable[int] | None, task_id: str | None) -> Operation:
        """接受清单中的可用行，索引按扫描顺序从零开始。"""
        review = self.review
        if not review or not self._waiting(task_id, Reason.IMPORT_REVIEW):
            return Operation.blocked(Reason.INVALID_ARGUMENT)
        if not self.valid():
            return self._finish(Status.BLOCKED, Reason.REVISION_CHANGED)
        batch = review.batch
        indices = batch.selected if selected is None else frozenset(selected)
        if not indices or any(
            type(i) is not int
            or not 0 <= i < len(batch.rows)
            or not batch.rows[i].documents
            for i in indices
        ):
            return Operation.blocked(Reason.INVALID_ARGUMENT)
        try:
            self.install(batch.pick(indices), review.append)
        except ValueError as exc:
            return self._jobs.settle(
                Status.WAITING, Reason.IMPORT_REVIEW, error=str(exc)
            )
        return self._finish(Status.SUCCEEDED)

    def replace(self, accepted: bool, task_id: str | None) -> Operation:
        """确认时再次核对来源版本，随后完成原任务。"""
        if not self._waiting(task_id, Reason.CONFIRM_REPLACE):
            return Operation.blocked(Reason.INVALID_ARGUMENT)
        if not accepted:
            return self.cancel(task_id)
        if not self.valid():
            return self._finish(Status.BLOCKED, Reason.REVISION_CHANGED)
        assert self._pending is not None
        self._apply(self._pending)
        return self._finish(Status.SUCCEEDED)

    def valid(self) -> bool:
        """判断导入开始时的来源是否依然有效。"""
        return self._work.revision.source == self._version
