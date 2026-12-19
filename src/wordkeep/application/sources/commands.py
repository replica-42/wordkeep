"""把文件读取和导入确认衔接起来，确认完成后才替换工作区内容。"""

from pathlib import Path

from wordkeep.application.sources.confirmation import ImportConfirmation
from wordkeep.application.sources.imports import (
    import_kind,
    read_articles,
    read_records,
)
from wordkeep.application.tasks import Operation, Reason, TaskRunner
from wordkeep.domain.sources import Batch, Document
from wordkeep.domain.workspace import Workspace


class SourceCommands:
    """一次导入只保留一份候选数据，所有决定沿用读取文件时的任务号。"""

    def __init__(self, workspace: Workspace, jobs: TaskRunner) -> None:
        """绑定工作台与任务执行器。"""
        self._work = workspace
        self._jobs = jobs
        self.confirmation = ImportConfirmation(workspace, jobs)

    def load(
        self, paths: tuple[Path, ...], append: bool, *, confirm_replace: bool = False
    ) -> Operation:
        """单个新文档直接安装，目录和压缩包始终交给用户选择。"""
        try:
            kind = import_kind(paths)
        except (OSError, ValueError) as exc:
            return self._jobs.fail(exc)
        w = self._work
        self.confirmation.begin()
        first = paths[0]
        if kind == "records":

            def install(records: tuple[Document, ...]) -> Reason | None:
                """当前已有文章时先请求替换确认，确认后再载入记录。"""
                return self.confirmation.prepare_replacement(
                    lambda: w.replace_documents(records),
                    ask=w.source in ("articles", "mixed")
                    or (confirm_replace and bool(w.documents)),
                )

            return self._jobs.start("import", lambda *_: read_records(first), install)

        append = append and w.source == "articles"
        current = w.documents if append else ()
        single = (
            len(paths) == 1
            and not first.is_dir()
            and first.suffix.lower() != ".zip"
            and (append or w.scope is None)
        )

        def loaded(batch: Batch) -> Reason | None:
            """核验来源版本，直接导入单篇有效文件或交由用户选择文章。"""
            if not self.confirmation.valid():
                return Reason.REVISION_CHANGED
            if not batch.rows and not batch.skipped:
                raise ValueError("没有找到 TXT、MD、DOC 或 DOCX 文章。")
            if single and len(batch.rows) == len(batch.selected) == 1:
                self.confirmation.install(batch.pick(batch.selected), append)
                return None
            return self.confirmation.offer(batch, append)

        return self._jobs.start(
            "articles",
            lambda stop, progress: read_articles(paths, current, stop, progress),
            loaded,
        )

    def remove(self, key: str) -> Operation:
        """按标识移除文章，移除最后一篇前请求确认。"""
        w = self._work
        if not any(a.post.id == key and a.origin.line is None for a in w.documents):
            return Operation.blocked(Reason.INVALID_ARGUMENT)
        if len(w.documents) == 1:
            return self.confirmation.remove_last()
        w.remove_document(key)
        self._jobs.changed.emit()
        return Operation()
