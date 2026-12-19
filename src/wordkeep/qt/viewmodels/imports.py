"""管理导入清单的勾选、替换与移除确认。"""

from typing import Any

from PySide6.QtCore import Property, QObject, Signal, Slot

from wordkeep.application import ImportReview, Reason, WorkbenchAPI
from wordkeep.domain.sources import Batch, Candidate
from wordkeep.qt.viewmodels.presentation import document_unit


class Imports(QObject):
    """通过工作台确认一批原文，保留原文件。"""

    changed = Signal()
    importChanged = Signal()
    candidatesChanged = Signal()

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
            self.prompt = {}
            if reason == Reason.CONFIRM_REPLACE:
                task = self.api.snapshot().task
                if task and task.kind == "remove":
                    unit = document_unit(self.api.workspace.source)
                    self.prompt = dict(
                        title=f"移除最后一{unit}原文？",
                        message="移除后将回到首页。磁盘上的原文件保持不变。",
                        accept="移除",
                    )
                else:
                    self.prompt = dict(
                        title="替换当前内容？",
                        message="继续导入将替换已打开的原文和分析结果。",
                        accept="替换",
                    )
            changed = True
        if changed:
            self.changed.emit()

    @Slot(bool)
    def resolve(self, accepted: bool) -> None:
        """确认或取消来源替换及最后一篇原文的移除。"""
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
        rows = [self.batch.rows[i] for i in self.selected]
        count = sum(len(row.documents) for row in rows)
        state = self.api.snapshot()
        current = f"{state.total_count:,} {document_unit(state.source)}"
        append = self.review is not None and self.review.append
        unit = document_unit(state.source if append else "empty", rows)
        if append:
            title = "追加原文"
            summary = f"现有 {current}，追加后 {state.total_count + count:,} {unit}"
            action = f"追加 {count:,} {unit}"
        elif state.total_count:
            title = "替换全部"
            summary = f"将替换现有的 {current}原文"
            action = f"替换为 {count:,} {unit}"
        else:
            title = "导入原文"
            summary = f"已选 {len(rows):,} 个文件，共 {count:,} {unit}原文"
            action = f"导入 {count:,} {unit}"
        return dict(
            title=title,
            summary=summary,
            action=action,
            selected=len(self.selected),
            available=sum(bool(row.documents) for row in self.batch.rows),
            checks=[i in self.selected for i in range(len(self.batch.rows))],
            skipped="、".join(f"{k} {n:,} 项" for k, n in self.batch.skipped.items()),
        )

    @Property(list, notify=candidatesChanged)
    def candidates(self) -> list[dict[str, Any]]:
        """返回扫描行，保留不可选条目的跳过原因。"""
        if not self.batch:
            return []

        def note(row: Candidate) -> str:
            """按候选文件显示记录数、文章字数或跳过原因。"""
            if row.detail or not row.documents:
                return row.detail
            if row.documents[0].origin.line is not None:
                return f"{len(row.documents):,} 条记录"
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
