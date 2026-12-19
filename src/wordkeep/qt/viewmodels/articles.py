"""管理导入清单的勾选、文章分页和只读原文。"""

from typing import Any

from PySide6.QtCore import Property, QObject, Signal, Slot

from wordkeep.application import ImportReview, Reason, WorkbenchAPI
from wordkeep.application.sources import excerpt, term_documents
from wordkeep.domain.sources import Batch, Document
from wordkeep.engines.analysis import Term
from wordkeep.qt.viewmodels.tables import Page, highlight


class Articles(QObject):
    """管理文章导入清单与当前阅读位置。"""

    changed = Signal()
    importChanged = Signal()
    candidatesChanged = Signal()
    pageChanged = Signal()
    documentChanged = Signal()

    def __init__(self, api: WorkbenchAPI) -> None:
        """绑定工作台，分别维护普通列表与命中列表的页码。"""
        super().__init__()
        self.api = api
        self.review: ImportReview | None = None
        self.selected: set[int] = set()
        self.listing = Page[Document]()
        self.matches = Page[Document]()
        self.term: Term | None = None
        self.opened: Document | None = None
        self.query = ""
        self.prompt: dict[str, Any] = {}
        self._confirmation: Reason | None = None

    @property
    def items(self) -> tuple[Document, ...]:
        """返回工作区中按导入顺序排列的文章。"""
        work = self.api.workspace
        return work.visible_documents if work.source == "articles" else ()

    def refresh(self, source_changed: bool) -> None:
        """按任务切换清单与确认提示，来源变化时重置阅读位置。"""
        if source_changed:
            self.close_reader()
            self.search("")
            self.documentChanged.emit()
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
                    self.prompt = dict(
                        title="移除最后一篇文章？",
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
        if changed or source_changed:
            self.changed.emit()

    @Slot(bool)
    def resolve(self, accepted: bool) -> None:
        """确认或取消来源替换及最后一篇文章的移除。"""
        self.api.confirm_replace(accepted)

    @property
    def batch(self) -> Batch | None:
        """返回当前导入清单所对应的扫描结果。"""
        return self.review.batch if self.review else None

    @Property(dict, notify=changed)
    def state(self) -> dict[str, Any]:
        """返回导入、阅读与确认面板的可见状态。"""
        return dict(
            single=len(self.items) == 1,
            importing=self.batch is not None,
            prompt=self.prompt,
            reading=bool(self.term or self.opened),
            word=self.term.text if self.term else "",
            showText=bool(self.opened or len(self.items) == 1),
        )

    @Property(dict, notify=importChanged)
    def preview(self) -> dict[str, Any]:
        """汇总勾选结果，预告导入后的文章数量。"""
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
        count = len(self.selected)
        total = count
        blog_count = self.api.snapshot().total_count
        if self.review and self.review.append:
            total += len(self.items)
            title = "追加文章"
            summary = f"现有 {len(self.items):,} 篇，追加后 {total:,} 篇"
            action = f"追加 {count:,} 篇"
        elif self.items or blog_count:
            title = "替换全部"
            summary = (
                f"将替换 {len(self.items):,} 篇文章"
                if self.items
                else f"将替换 {blog_count:,} 条记录"
            )
            action = f"替换为 {total:,} 篇文章"
        else:
            title = "导入文章"
            summary = f"共 {len(self.batch.rows):,} 项，已选 {count:,} 篇"
            action = f"导入 {total:,} 篇"
        return dict(
            title=title,
            summary=summary,
            action=action,
            selected=count,
            available=sum(bool(row.article) for row in self.batch.rows),
            checks=[i in self.selected for i in range(len(self.batch.rows))],
            skipped="、".join(f"{k} {n:,} 项" for k, n in self.batch.skipped.items()),
        )

    @Property(list, notify=candidatesChanged)
    def candidates(self) -> list[dict[str, Any]]:
        """返回扫描行，保留不可选条目的跳过原因。"""
        if not self.batch:
            return []
        return [
            dict(
                title=row.title,
                location=row.location,
                enabled=bool(row.article),
                note=row.detail
                or (f"{len(row.article.post.text):,} 字" if row.article else ""),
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
        """以原始行号一次提交选中的所有文章。"""
        self.api.accept_import(self.selected)

    @Slot(str)
    def remove(self, key: str) -> None:
        """从工作区移除指定文章，保留原文件。"""
        self.api.remove_article(key)

    def _filter(self) -> None:
        """按标题或来源位置过滤文章，忽略大小写并刷新分页列表。"""
        query = self.query.strip().casefold()
        self.listing.replace(
            tuple(
                a for a in self.items if query in f"{a.label} {a.location}".casefold()
            )
        )
        self.pageChanged.emit()

    @Slot(str)
    def search(self, query: str) -> None:
        """按文件名或位置过滤文章。"""
        self.query = query
        self._filter()

    @Slot(int)
    def turn(self, step: int) -> None:
        """翻动文章列表或关键词命中列表。"""
        (self.matches if self.term else self.listing).turn(step)
        self.pageChanged.emit()

    @Property(dict, notify=pageChanged)
    def page(self) -> dict[str, Any]:
        """返回当前页文章和命中片段。"""
        page = self.matches if self.term else self.listing
        rows = []
        for item in page.visible():
            text = item.post.text
            snippet = ""
            if self.term:
                position = text.find(self.term.text)
                snippet = excerpt(text, position, before=24, size=90).replace("\n", " ")
            rows.append(
                dict(
                    key=item.post.id,
                    title=item.label,
                    location=item.location,
                    excerpt=highlight(snippet, self.term.text) if self.term else "",
                )
            )
        return dict(
            rows=rows,
            query=self.query,
            **page.navigation(),
            label=f"共 {len(page.rows):,} 篇",
        )

    def _document(self) -> Document | None:
        """优先返回正在阅读的文章，只有一篇时自动选中它。"""
        return self.opened or (self.items[0] if len(self.items) == 1 else None)

    @Property(dict, notify=documentChanged)
    def document(self) -> dict[str, Any]:
        """为只读原文提供普通文本或高亮文本。"""
        item = self._document()
        word = self.term.text if self.term else ""
        text = item.post.text if item else ""
        return dict(
            title=item.label if item else "",
            location=item.location if item else "",
            key=item.post.id if item else "",
            text=highlight(text, word) if word else "",
            plain=text if not word else "",
            word=word,
        )

    @Slot(str)
    def read(self, key: str) -> None:
        """按文章标识打开原文。"""
        self.opened = next((a for a in self.items if a.post.id == key), None)
        self.documentChanged.emit()
        self.changed.emit()

    def read_term(self, term: Term) -> None:
        """显示命中该词的文章，单篇时直接阅读。"""
        self.opened = None
        self.term = term
        self.matches.replace(tuple(term_documents(self.items, term)))
        self.pageChanged.emit()
        self.documentChanged.emit()
        self.changed.emit()

    @Slot()
    def back(self) -> None:
        """返回命中列表或普通文章列表。"""
        if self.opened and self.term:
            self.opened = None
            self.documentChanged.emit()
            self.changed.emit()
        else:
            self.close_reader()

    def close_reader(self) -> None:
        """清除阅读中的文章和词语。"""
        if self.term or self.opened:
            self.opened = self.term = None
            self.matches.replace(())
            self.pageChanged.emit()
            self.documentChanged.emit()
            self.changed.emit()
