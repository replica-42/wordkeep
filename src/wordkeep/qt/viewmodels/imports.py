"""管理导入清单的勾选、替换与移除确认。"""

from pathlib import Path
from typing import Any

from PySide6.QtCore import Property, QObject, Signal, Slot

from wordkeep.application import ImportReview, Reason, WorkbenchAPI
from wordkeep.domain.sources import Batch, Candidate


class Imports(QObject):
    """通过工作台确认一批原文，保留原文件。"""

    changed = Signal()
    importChanged = Signal()
    candidatesChanged = Signal()
    filesChanged = Signal()

    def __init__(self, api: WorkbenchAPI) -> None:
        """绑定工作台，勾选状态仅在本次确认期间保留。"""
        super().__init__()
        self.api = api
        self.review: ImportReview | None = None
        self.selected: set[int] = set()
        self.prompt: dict[str, Any] = {}
        self._confirmation: Reason | None = None

    def refresh(self) -> None:
        """按任务切换文件清单和确认提示。"""
        review = self.api.import_review
        changed = self.review is not review
        if changed:
            self.review = review
            self.selected = set(review.batch.selected) if review else set()
            self.candidatesChanged.emit()
            self.importChanged.emit()
        reason = self.api.confirmation
        if reason != self._confirmation:
            self._confirmation = reason
            self.prompt = self._prompt() if reason == Reason.CONFIRM_REPLACE else {}
            changed = True
        if changed:
            self.changed.emit()

    def _prompt(self) -> dict[str, str]:
        """区分整份移除、移除最后一篇和替换工作区的确认文案。"""
        snapshot = self.api.snapshot()
        if path := self.api.removing_file:
            return self._file_prompt(path)
        if snapshot.task and snapshot.task.kind == "remove":
            return dict(
                title="移除最后一篇原文？",
                message="移除后将回到首页。磁盘上的原文件保持不变。",
                accept="移除",
            )
        return dict(
            title="替换全部原文？",
            message=(
                f"将替换工作区中的全部 {snapshot.total_count:,} 篇原文，"
                "并清空分析结果。"
            ),
            accept="替换全部",
        )

    def _file_prompt(self, path: Path) -> dict[str, str]:
        """同名文件显示完整路径，筛选时另计将一起移除的范围外原文。"""
        work = self.api.workspace
        counts = work.file_counts
        count = counts[path]
        name = (
            str(path)
            if any(p != path and p.name == path.name for p in counts)
            else path.name
        )
        scope = ""
        if len(work.visible_documents) < len(work.documents):
            outside = count - sum(
                item.origin.path == path for item in work.visible_documents
            )
            if outside:
                scope = f"，其中 {outside:,} 篇在当前范围外"
        last = "移除后将回到首页。" if len(counts) == 1 else ""
        return dict(
            title="从工作区移除文件？",
            message=(
                f"将移除「{name}」的全部 {count:,} 篇原文{scope}。"
                f"{last}磁盘上的文件保持不变。"
            ),
            accept="移除文件",
        )

    @Slot(bool)
    def resolve(self, accepted: bool) -> None:
        """确认或取消替换和移除。"""
        self.api.confirm_replace(accepted)

    @property
    def batch(self) -> Batch | None:
        """返回当前导入清单所对应的扫描结果。"""
        return self.review.batch if self.review else None

    @Property(dict, notify=changed)
    def state(self) -> dict[str, Any]:
        """返回清单和确认面板的可见状态。"""
        return dict(importing=self.batch is not None, prompt=self.prompt)

    @Property(dict, notify=importChanged)
    def preview(self) -> dict[str, Any]:
        """汇总勾选结果，预告导入后的原文数量。"""
        if self.batch is None:
            return dict(
                checks=[],
                available=0,
                summary="",
                title="",
                action="",
                skipped="",
                selected=0,
            )
        count = sum(len(self.batch.rows[i].documents) for i in self.selected)
        current = self.api.snapshot().total_count
        if self.review and self.review.append:
            title = "追加原文"
            summary = f"现有 {current:,} 篇，追加后 {current + count:,} 篇"
            action = f"追加 {count:,} 篇"
        elif current:
            title = "替换全部"
            summary = f"将替换现有的 {current:,} 篇原文"
            action = f"替换为 {count:,} 篇"
        else:
            title = "导入原文"
            summary = f"已选 {len(self.selected):,} 个文件，共 {count:,} 篇原文"
            action = f"导入 {count:,} 篇"
        return dict(
            title=title,
            summary=summary,
            action=action,
            selected=len(self.selected),
            available=sum(bool(row.documents) for row in self.batch.rows),
            checks=[i in self.selected for i in range(len(self.batch.rows))],
            skipped="、".join(f"{k} {n:,} 项" for k, n in self.batch.skipped.items()),
        )

    @Property(list, notify=filesChanged)
    def files(self) -> list[dict[str, str]]:
        """以实际路径区分同名文件，显示整个工作区中仍保留的原文数量。"""
        return [
            dict(
                name=path.name,
                path=str(path),
                directory=str(path.parent),
                count=f"{count:,}",
            )
            for path, count in self.api.files()
        ]

    @Slot(str)
    def removeFile(self, path: str) -> None:
        """将文件交给工作台确认，按路径移除全部关联原文。"""
        self.api.remove_file(Path(path))

    @Property(list, notify=candidatesChanged)
    def candidates(self) -> list[dict[str, Any]]:
        """返回扫描行，保留不可选条目的跳过原因。"""
        if not self.batch:
            return []

        def note(row: Candidate) -> str:
            """按候选文件显示原文篇数、文章字数或跳过原因。"""
            if row.detail or not row.documents:
                return row.detail
            if row.documents[0].origin.line is not None:
                return f"{len(row.documents):,} 篇原文"
            return f"{len(row.documents[0].post.text):,} 字"

        return [
            dict(
                title=row.title,
                location=row.location,
                enabled=bool(row.documents),
                note=note(row),
                warning=bool(row.detail),
            )
            for row in self.batch.rows
        ]

    @Slot(int, bool)
    def choose(self, index: int, checked: bool) -> None:
        """按行号更新勾选，负数表示全部可用行。"""
        if not self.review:
            return
        selectable = self.review.batch.selected
        if index < 0:
            self.selected = set(selectable) if checked else set()
        elif index in selectable:
            (self.selected.add if checked else self.selected.discard)(index)
        self.importChanged.emit()

    @Slot()
    def cancel(self) -> None:
        """取消尚未提交的导入。"""
        self.api.cancel_import()

    @Slot()
    def accept(self) -> None:
        """以原始行号一次提交选中的所有原文。"""
        self.api.accept_import(self.selected)
