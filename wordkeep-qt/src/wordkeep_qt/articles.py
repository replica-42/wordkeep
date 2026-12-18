"""Qt-side article collection, temporary import sheet and reading navigation."""

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot
from wordkeep_backend import Term

from .article_files import Article, Batch, merge_articles, pasted, read_articles
from .operations import Operation, Reason
from .review import highlight
from .tables import Page
from .tasks import TaskRunner


class Articles(QObject):
    changed = Signal()
    pageChanged = Signal()
    documentChanged = Signal()
    importChanged = Signal()
    candidatesChanged = Signal()
    # The workbench invalidates results only after a complete change.
    committed = Signal(bool, bool)
    renamed = Signal()
    importDecision = Signal(bool)

    def __init__(self, jobs: TaskRunner, confirm_edits: Callable) -> None:
        super().__init__(jobs)
        self.jobs = jobs
        self.confirm_edits = confirm_edits
        self.items: tuple[Article, ...] = ()
        self.version = 0
        self.reason = ""
        self.blog_count = 0
        self.batch: Batch | None = None
        self.selected: set[int] = set()
        self.append = False
        self.editing = False
        self.original: Article | None = None
        self.prompt: dict = {}
        self._confirmed: Callable[[], None] | None = None
        self._removed: tuple[Article, ...] = ()
        self._timer = QTimer(self, singleShot=True, interval=8000)
        self._timer.timeout.connect(self.clear_undo)
        self.query = ""
        self.listing = Page[Article]()
        self.matches = Page[Article]()
        self.term: Term | None = None
        self.opened: Article | None = None

    @property
    def blocked(self) -> bool:
        return bool(self.prompt or self.batch or self.editing)

    @property
    def busy(self) -> bool:
        return bool(self.jobs.job or self.jobs.closing)

    @Property(dict, notify=changed)
    def state(self) -> dict:
        return dict(
            single=len(self.items) == 1,
            editing=self.editing,
            updating=self.original is not None,
            importing=self.batch is not None,
            prompt=self.prompt,
            canUndo=bool(self._removed),
            reading=bool(self.term or self.opened),
            word=self.term.text if self.term else "",
            showText=bool(self.opened or len(self.items) == 1),
            reason=self.reason,
        )

    def ask(self, title: str, message: str, accept: str, proceed: Callable) -> None:
        self.prompt = dict(title=title, message=message, accept=accept)
        self._confirmed = proceed
        self.changed.emit()

    @Slot(bool)
    def resolve(self, accepted: bool) -> None:
        proceed = self._confirmed
        self._confirmed = None
        self.prompt = {}
        if accepted and proceed:
            proceed()
        self.importDecision.emit(accepted)
        self.changed.emit()

    def load(self, paths: list[Path], append: bool) -> Operation:
        if self.blocked or self.busy:
            return Operation.blocked(Reason.BUSY)
        self.append = append and bool(self.items)
        current = self.items if self.append else ()

        def loaded(batch: Batch) -> Reason | None:
            if not batch.rows and not batch.skipped:
                raise ValueError("没有找到 TXT、MD、DOC 或 DOCX 文章。")
            self.batch = batch
            self.selected = {
                i for i, row in enumerate(batch.rows) if row.article and not row.note
            }
            if (
                len(paths) == len(batch.rows) == len(self.selected) == 1
                and not paths[0].is_dir()
                and paths[0].suffix.lower() != ".zip"
                and (self.append or not (self.items or self.blog_count))
            ):
                self.accept()
            else:
                self.candidatesChanged.emit()
                self.importChanged.emit()
                self.changed.emit()
            return Reason.IMPORT_REVIEW if self.batch else None

        return self.jobs.start(
            "articles",
            "正在扫描文件…",
            lambda cancel, progress: read_articles(paths, current, cancel, progress),
            loaded,
        )

    @Property(dict, notify=importChanged)
    def preview(self) -> dict:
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
        updates = sum(self.batch.rows[i].update for i in self.selected)
        added = count - updates
        total = len(self.items) + added if self.append else added
        if self.append:
            title = "追加文章"
            summary = f"现有 {len(self.items):,} 篇，追加后 {total:,} 篇"
            if updates:
                summary = f"新增 {added:,} 篇，更新 {updates:,} 篇"
            action = "确认变更" if updates else f"追加 {added:,} 篇"
        elif self.items or self.blog_count:
            title = "替换全部"
            summary = (
                f"将替换 {len(self.items):,} 篇文章"
                if self.items
                else f"将替换 {self.blog_count:,} 条记录"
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

    @Property("QVariantList", notify=candidatesChanged)
    def candidates(self) -> list[dict]:
        if not self.batch:
            return []
        return [
            dict(
                title=row.title,
                location=row.location,
                enabled=bool(row.article),
                note=row.note
                or (f"{len(row.article.post.text):,} 字" if row.article else ""),
                warning=bool(row.note),
            )
            for row in self.batch.rows
        ]

    @Slot(int, bool)
    def choose(self, index: int, checked: bool) -> None:
        if not self.batch:
            return
        rows = self.batch.rows
        if index == -1:
            self.selected = {i for i, row in enumerate(rows) if checked and row.article}
        elif 0 <= index < len(rows) and rows[index].article:
            if checked:
                self.selected.add(index)
            else:
                self.selected.discard(index)
        self.importChanged.emit()

    @Slot()
    def cancel(self) -> None:
        self._clear_form()
        self.importDecision.emit(False)

    def _clear_form(self) -> None:
        self.batch = self.original = None
        self.editing = False
        self.selected.clear()
        self.candidatesChanged.emit()
        self.importChanged.emit()
        self.changed.emit()

    @Slot()
    def accept(self) -> None:
        if not self.batch or not self.selected or self.busy or self.prompt:
            return
        current = self.items if self.append else ()
        try:
            result = self.batch.merge(current, self.selected)
        except ValueError as exc:
            self.jobs.report_error(str(exc))
            return
        added = len(result) - len(current)
        changes = [f"已追加 {added:,} 篇"] if added else []
        if updates := len(self.selected) - added:
            changes.append(f"已更新 {updates:,} 篇")
        self._install(
            result, "，".join(changes) if self.append else "", reset=not self.append
        )
        self.importDecision.emit(True)

    @Slot(bool, result="QVariantMap")
    def beginEdit(self, update: bool) -> dict:
        if self.blocked or self.busy:
            return {}
        original = self._document() if update else None
        if update and (not original or original.source):
            return {}
        self.original = original
        self.editing = True
        self.changed.emit()
        return dict(
            title=original.custom_title if original else "",
            text=original.post.text if original else "",
        )

    @Slot(str, str)
    def saveText(self, title: str, text: str) -> None:
        if not self.editing or self.busy or self.prompt:
            return
        try:
            article = pasted(title, text, self.original)
            items = merge_articles(self.items, (article,))
        except ValueError as exc:
            self.jobs.report_error(str(exc))
            return

        if self.original and article.post == self.original.post:
            self.clear_undo()
            self.items = items
            if self.opened:
                self.opened = article
            self._filter()
            self.documentChanged.emit()
            self._clear_form()
            self.renamed.emit()
            self.jobs.report_error("")
            return

        def save() -> None:
            reason = "已更新正文" if self.original else "已追加 1 篇"
            self._install(
                items,
                reason if self.items else "",
                reset=not self.items,
                analyze=not self.items,
            )

        if self.blog_count:
            self.ask(
                "切换到文章？",
                f"将替换当前的 {self.blog_count:,} 条记录。",
                "替换并分析",
                save,
            )
        elif match := next(
            (item for item in self.items if item.post.text == article.post.text), None
        ):
            action = "保存修改" if self.original else "加入文章"
            self.ask(
                "正文重复", f"与「{match.title}」重复，仍要{action}吗？", action, save
            )
        else:
            save()

    def _install(
        self,
        items: tuple[Article, ...],
        reason: str,
        *,
        reset: bool = False,
        analyze: bool = False,
        undo: bool = False,
    ) -> None:
        def commit() -> None:
            self.clear_undo()
            if undo:
                self._removed = self.items
                self._timer.start()
            self._set_items(items, reason)
            self.committed.emit(reset, analyze)

        if reset:
            self.confirm_edits("替换当前内容前，是否保存词表改动？", commit)
        else:
            commit()

    def _set_items(self, items: tuple[Article, ...], reason: str) -> None:
        self.version += 1
        self.items = items
        self.reason = reason
        self.blog_count = 0
        self.query = ""
        self.close_reader()
        self._filter()
        self.documentChanged.emit()
        self._clear_form()

    def switch_to_blog(self, count: int) -> None:
        self.clear_undo()
        self._set_items((), "")
        self.blog_count = count

    def clear_undo(self) -> None:
        if self._removed:
            self._timer.stop()
            self._removed = ()
            self.changed.emit()

    @Slot(str)
    def remove(self, key: str) -> None:
        if self.busy or self.blocked:
            return
        items = tuple(a for a in self.items if a.post.id != key)
        if len(items) == len(self.items):
            return
        if items:
            self._install(items, "已移除 1 篇", undo=True)
        else:
            self.ask(
                "移除最后一篇文章？",
                "移除后将回到首页。磁盘上的原文件保持不变。",
                "移除",
                lambda: self._install((), "", reset=True),
            )

    @Slot()
    def undo(self) -> None:
        if self._removed and not self.busy and not self.blocked:
            self._install(self._removed, "已恢复文章")

    def _filter(self) -> None:
        query = self.query.strip().casefold()
        self.listing.replace(
            tuple(a for a in self.items if query in a.label.casefold())
        )
        self.pageChanged.emit()

    @Slot(str)
    def search(self, query: str) -> None:
        self.query = query
        self._filter()

    @Slot(int)
    def turn(self, step: int) -> None:
        (self.matches if self.term else self.listing).turn(step)
        self.pageChanged.emit()

    @Property(dict, notify=pageChanged)
    def page(self) -> dict:
        page = self.matches if self.term else self.listing
        rows = []
        for item in page.visible():
            text = item.post.text
            pos = max(0, text.find(self.term.text) - 24) if self.term else 0
            snippet = text[pos : pos + 90].replace("\n", " ")
            rows.append(
                dict(
                    key=item.post.id,
                    title=item.title,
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

    def _document(self) -> Article | None:
        return self.opened or (self.items[0] if len(self.items) == 1 else None)

    @Property(dict, notify=documentChanged)
    def document(self) -> dict:
        item = self._document()
        word = self.term.text if self.term else ""
        text = item.post.text if item else ""
        return dict(
            title=item.title if item else "",
            location=item.location if item else "",
            key=item.post.id if item else "",
            editable=bool(item and not item.source),
            text=highlight(text, word) if word else "",
            plain=text if not word else "",
            word=word,
        )

    @Slot(str)
    def read(self, key: str) -> None:
        self.opened = next((a for a in self.items if a.post.id == key), None)
        self.documentChanged.emit()
        self.changed.emit()

    def read_term(self, term: Term) -> None:
        self.opened = None
        self.term = term
        self.matches.replace(tuple(a for a in self.items if a.post.id in term.post_ids))
        self.pageChanged.emit()
        self.documentChanged.emit()
        self.changed.emit()

    @Slot()
    def back(self) -> None:
        if self.opened and self.term:
            self.opened = None
            self.documentChanged.emit()
            self.changed.emit()
        else:
            self.close_reader()

    def close_reader(self) -> None:
        if self.term or self.opened:
            self.opened = self.term = None
            self.matches.replace(())
            self.pageChanged.emit()
            self.documentChanged.emit()
            self.changed.emit()
