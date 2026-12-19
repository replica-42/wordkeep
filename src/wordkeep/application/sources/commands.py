"""把文件读取和导入确认衔接起来，确认完成后才替换工作区内容。"""

from pathlib import Path

from wordkeep.application.sources.confirmation import ImportConfirmation
from wordkeep.application.sources.imports import read_batch, validate_paths
from wordkeep.application.tasks import Operation, Reason, TaskRunner
from wordkeep.domain.sources import Batch, ImportKind
from wordkeep.domain.workspace import Workspace


class SourceCommands:
    """一次导入只保留一份候选数据，所有决定沿用读取文件时的任务号。"""

    def __init__(self, workspace: Workspace, jobs: TaskRunner) -> None:
        """绑定工作台与任务执行器。"""
        self._work = workspace
        self._jobs = jobs
        self.confirmation = ImportConfirmation(workspace, jobs)

    def load(self, paths: tuple[Path, ...], append: bool) -> Operation:
        """同一批次共用追加方式和来源版本，批量导入按文件交给用户勾选。"""
        try:
            validate_paths(paths)
        except (OSError, ValueError) as exc:
            return self._jobs.fail(exc)
        work = self._work
        self.confirmation.begin()
        append = append and bool(work.documents)
        current = work.documents if append else ()
        first = paths[0]
        single = (
            len(paths) == 1 and not first.is_dir() and first.suffix.lower() != ".zip"
        )

        def loaded(batch: Batch) -> Reason | None:
            """直接打开一份有效文件，重复项与多选结果进入清单。"""
            if not self.confirmation.valid():
                return Reason.REVISION_CHANGED
            if not batch.rows and not batch.skipped:
                raise ValueError("没有找到可导入的文件。")
            if single and len(batch.rows) == 1:
                row = batch.rows[0]
                if row.kind == ImportKind.ERROR:
                    raise ValueError(f"{row.title}：{row.detail}")
                if row.documents:
                    if work.documents and not append:
                        return self.confirmation.prepare_replacement(row.documents)
                    self.confirmation.install(row.documents, append)
                    return None
            return self.confirmation.offer(batch, append)

        return self._jobs.start(
            "append" if append else "import",
            lambda stop, progress: read_batch(paths, current, stop, progress),
            loaded,
        )

    def remove(self, key: str) -> Operation:
        """仅移除当前范围内的原文。确认条件按整个工作区的篇数判断。"""
        w = self._work
        if not any(item.post.id == key for item in w.visible_documents):
            return Operation.blocked(Reason.INVALID_ARGUMENT)
        if len(w.documents) == 1:
            return self.confirmation.remove_last()
        w.remove_document(key)
        self._jobs.changed.emit()
        return Operation()
