"""维护导入清单、待替换内容和对应的来源版本。"""

from collections.abc import Callable, Iterable
from dataclasses import dataclass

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
        self._commit: Callable[[], None] | None = None
        self._version = 0

    def begin(self) -> None:
        """在读取文件或等待确认前记住当前来源。"""
        self._version = self._work.revision.source

    def offer(self, batch: Batch, append: bool) -> Reason:
        """保存供用户选择的清单。"""
        self.review = ImportReview(batch, append)
        return Reason.IMPORT_REVIEW

    def remove_last(self) -> Operation:
        """移除最后一篇前请求确认。"""
        self.begin()
        self._commit = lambda: self._work.replace_documents(())
        return self._jobs.prompt("remove", Reason.CONFIRM_REPLACE)

    def install(self, items: tuple[Document, ...], append: bool) -> None:
        """按已确认的导入方式追加或替换文章。"""
        if append:
            self._work.append_documents(items)
        else:
            self._work.replace_documents(items)

    def prepare_replacement(
        self, commit: Callable[[], None], *, ask: bool
    ) -> Reason | None:
        """核对来源后立即提交，或记录等待用户决定的操作。"""
        if not self.valid():
            return Reason.REVISION_CHANGED
        if ask:
            self._commit = commit
            return Reason.CONFIRM_REPLACE
        commit()
        return None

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
        self._commit = None

    def _finish(self, status: Status, reason: Reason | None = None) -> Operation:
        """清空导入草稿和待执行动作，再通知订阅者本次操作的终态。"""
        self.clear()
        return self._jobs.settle(status, reason)

    def cancel(self, task_id: str | None) -> Operation:
        """取消导入或替换并保留工作区原状。"""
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
            or not batch.rows[i].article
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
        assert self._commit is not None
        self._commit()
        return self._finish(Status.SUCCEEDED)

    def valid(self) -> bool:
        """判断导入开始时的来源是否依然有效。"""
        return self._work.revision.source == self._version
