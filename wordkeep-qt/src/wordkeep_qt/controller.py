"""Qt workbench bridge: route QML actions and synchronize the feature models."""

import logging
from collections.abc import Callable
from pathlib import Path
from sys import platform

from PySide6.QtCore import Property, QObject, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QGuiApplication, QPixmapCache
from wordkeep_backend import AnalysisResult, AnalysisRunner, Term
from wordkeep_backend.core.font_catalog import font_catalog_path
from wordkeep_backend.core.workspace import WorkspaceStore

from .about import import_prompt
from .analysis import AnalysisInputs, AnalysisScope, AnalysisSession
from .annual import excerpt_choices, reading_family, render_card
from .api import Action, WorkbenchAPI
from .articles import Articles
from .exports import Images, destination, export_path, save_export
from .operations import Operation, Reason, Status
from .posts import BlogPost, read_posts
from .review import Documents
from .settings import Preferences, SettingsSession
from .studio import CloudStudio
from .tables import DetailModels, Page
from .tasks import Job, TaskRunner
from .timeline import AnnualReview, Timeline
from .word_edits import WordEdits
from .word_lists import WordListChanged, WordListSnapshot

logger = logging.getLogger(__name__)


class Workbench(QObject):
    changed = Signal()
    postPageChanged = Signal()
    termPageChanged = Signal()
    termChanged = Signal()
    readerChanged = Signal()
    calendarChanged = Signal()
    annualChanged = Signal()
    shareChanged = Signal()
    closeReady = Signal()
    closeCancelled = Signal()
    resetSplits = Signal()

    def __init__(
        self, preferences: Preferences, *, can_uninstall: bool = False
    ) -> None:
        super().__init__()
        self.preferences = preferences
        self.workspace_store = WorkspaceStore(preferences.profile)
        self._workspace = self.workspace_store.read()
        self.settings_session = SettingsSession(
            preferences, self, can_uninstall=can_uninstall
        )
        self.settings_session.closed.connect(self._leave_settings)
        self.settings_session.closeCancelled.connect(self.closeCancelled)
        self.settings_session.wordListRequested.connect(self.openSettings)
        self.settings_session.wordListsRead.connect(self._sync_word_lists)
        self.settings_session.quitRequested.connect(self._quit_after_settings)
        self.settings_session.analysisSaved.connect(self._settings_saved)
        self.settings_session.reanalyzeRequested.connect(self._reanalyze_saved)
        self.settings_session.layoutReset.connect(self._reset_splits)
        self.settings_session.cacheClear.connect(self._clear_cache)
        self.backend = AnalysisRunner()

        self.jobs = TaskRunner(self)
        self.jobs.changed.connect(self.changed)
        self.jobs.finished.connect(self._maybe_annual)
        self.jobs.stopped.connect(self._complete_close)

        self.api = WorkbenchAPI(self)
        self.dialog_open = False
        self.in_settings = False
        self.filename = self.file_hint = self.document_path = ""
        self.timeline = Timeline()
        self.review = AnnualReview()
        self.analysis = AnalysisSession()
        self._edits = WordEdits(self)
        self._edits.changed.connect(self.changed)
        self._articles = Articles(self.jobs, self._confirm_edits)
        self._articles.changed.connect(self.changed)
        self._articles.committed.connect(self._articles_committed)
        self._articles.renamed.connect(self._articles_renamed)
        self._articles.importDecision.connect(self._import_decided)
        self._after_edits: Callable[[], None] | None = None
        self._edits_prompt: dict = {}
        self.detail_index, self.result_index = 1, 0
        self.details = DetailModels()
        self.reading: Term | None = None
        self.matches = Page[BlogPost]()

        self.images = Images()
        self._studio = CloudStudio(
            self.jobs,
            self.images,
            preferences.profile,
            self._workspace,
            self._remember,
            self.current_analysis,
            self.api,
        )
        self._studio.stopped.connect(self._complete_close)
        self._studio.cloudChanged.connect(self.changed)
        self.share_version = 0
        self.share_term: Term | None = None
        self.share_choices: list[dict] = []
        self.share_url = ""
        self.share_error = ""
        self._reading_family = reading_family()

    @Property(QObject, constant=True)
    def articles(self) -> Articles:
        return self._articles

    @property
    def _scope(self) -> AnalysisScope | None:
        return self.articles.version if self.articles.items else self.timeline.period

    def current_analysis(self) -> AnalysisResult | None:
        result = self.details.analysis
        return result if self.analysis.is_current(self._scope, result) else None

    @property
    def job(self) -> Job | None:
        return self.jobs.job

    @property
    def error(self) -> str:
        return self.jobs.error

    @property
    def status(self) -> str:
        return self._task_state()["status"]

    def _task_state(self) -> dict:
        hint = (
            self._studio.output_status.hint
            if self.result_index == 0 and not self.job
            else ""
        )
        return self.jobs.state(hint)

    @Property(QObject, constant=True)
    def settings(self) -> SettingsSession:
        return self.settings_session

    @Property(QObject, constant=True)
    def edits(self) -> WordEdits:
        return self._edits

    @Slot(result=bool)
    def applyWordEdits(self) -> bool:
        inputs = self.analysis.inputs
        if (
            self.job
            or not inputs
            or not self._edits.pending
            or not self.current_analysis()
        ):
            return False
        try:
            if self.preferences.analysis() != inputs.config:
                raise ValueError("分析设置已更新，请重新分析后再确认。")
            self._save_word_edits()
        except (OSError, ValueError) as error:
            self.jobs.report_error(str(error))
            return False
        self.setResultTab(0)
        self.analyze()
        return True

    def _save_word_edits(self) -> None:
        try:
            self._edits.save(self.preferences.word_lists)
        except WordListChanged as conflict:
            self._sync_word_lists(conflict.current)
            raise

    def _confirm_edits(self, message: str, proceed: Callable[[], None]) -> None:
        if not self._edits.pending:
            proceed()
            return
        self._after_edits = proceed
        self._edits_prompt = dict(
            title=f"有 {len(self._edits.pending)} 个词待保存",
            message="\n".join(filter(None, [message, self._edits.state["cleanup"]])),
            other="放弃改动",
            action="discard",
        )
        self.changed.emit()

    @property
    def awaiting_word_edits(self) -> bool:
        return self._after_edits is not None

    def _import_decided(self, accepted: bool) -> None:
        self.jobs.resolve_waiting(self.api.confirmation, cancelled=not accepted)

    @Slot(bool)
    def setDialogOpen(self, opened: bool) -> None:
        if opened != self.dialog_open:
            self.dialog_open = opened
            self.changed.emit()

    @Slot(str)
    def resolveWordEdits(self, action: str) -> None:
        proceed = self._after_edits
        if proceed is None:
            return
        if action == "save":
            try:
                # Saving before navigation does not depend on the visible date range.
                self._save_word_edits()
            except (OSError, ValueError) as error:
                self._edits_prompt["error"] = str(error)
                self.changed.emit()
                return
        elif action == "discard":
            self._edits.discard()
        self._after_edits = None
        self._edits_prompt = {}
        self.changed.emit()
        if action in ("save", "discard"):
            proceed()
        else:
            self.closeCancelled.emit()
            self._maybe_annual()
        self._import_decided(action in ("save", "discard"))

    @Property(str, constant=True)
    def readingFamily(self) -> str:
        return self._reading_family

    @Property(bool, constant=True)
    def macDesktop(self) -> bool:
        return platform == "darwin"

    @Property(str, notify=changed)
    def windowTitle(self) -> str:
        if not self.macDesktop:
            return "拾言 · Wordkeep"
        context = "设置" if self.in_settings else self.filename
        return f"{context} — 拾言 Wordkeep" if context else "拾言 Wordkeep"

    @property
    def represented_file(self) -> str:
        return "" if self.in_settings else self.document_path

    @Property(dict, notify=changed)
    def state(self) -> dict:
        snapshot = self.api.snapshot()
        scope = self.timeline.state(self.review.year)
        articles = snapshot.source == "articles"
        if articles:
            scope.update(scopeCount=f"{snapshot.scope_count:,}", scopeLabel="全部文章")
        count = snapshot.term_count
        return dict(
            **self._task_state(),
            **scope,
            articles=articles,
            single=articles and snapshot.total_count == 1,
            analyzed=count is not None,
            numTerms=f"{count:,}" if count is not None else "—",
            hasTerms=bool(count),
            stale=snapshot.stale_reason is not None,
            staleReason=self.analysis.stale_message(snapshot.stale_reason),
            settings=snapshot.in_settings,
            editsPrompt=self._edits_prompt,
            filename=snapshot.filename,
            fileHint=self.file_hint,
            canAnalyze=snapshot.unavailable(Action.ANALYZE) is None,
            canImport=snapshot.unavailable(Action.IMPORT) is None,
            canGenerate=snapshot.unavailable(Action.GENERATE) is None,
            canLayout=snapshot.unavailable(Action.LAYOUT) is None,
            canExport=snapshot.exportable,
            canReanalyze=snapshot.can_reanalyze_from_settings,
            detailIndex=self.detail_index,
            resultIndex=self.result_index,
        )

    @Property(dict, notify=postPageChanged)
    def postPage(self) -> dict:
        return self.details.post_page(self.details.posts)

    @Property(dict, notify=readerChanged)
    def reader(self) -> dict:
        word = self.reading.text if self.reading else ""
        return dict(
            word=word,
            annual=self.review.keyword is not None,
            countText=(
                f"{self.reading.occurrences:,} 次 · "
                f"{self.reading.document_count:,} 条记录"
            )
            if self.reading
            else "",
            page=self.details.post_page(self.matches, word),
        )

    @Property(dict, notify=termPageChanged)
    def termPage(self) -> dict:
        return self.details.term_page(self.analysis.inputs)

    @Property(dict, notify=termChanged)
    def termDetail(self) -> dict:
        detail = self.details.current_detail()
        word = detail["word"]
        inputs = self.analysis.inputs
        return dict(
            **detail,
            dictionary=bool(inputs and word in inputs.dictionary),
            stopwords=bool(inputs and word in inputs.stopwords),
        )

    @Property(dict, notify=calendarChanged)
    def calendarData(self) -> dict:
        return self.review.calendar

    @Property(dict, notify=annualChanged)
    def annual(self) -> dict:
        return self.review.state()

    @Property(dict, notify=shareChanged)
    def share(self) -> dict:
        return dict(
            image=self.share_url,
            error=self.share_error,
            term=self.share_term.text if self.share_term else "",
        )

    def _remember(self, **changes: object) -> None:
        try:
            self.workspace_store.save(changes)
            self._workspace.update(changes)
        except (OSError, ValueError) as error:
            self.jobs.report_error(f"无法保存工作区设置：{error}")

    @Slot()
    def dismissError(self) -> None:
        self.jobs.report_error("")

    @Slot()
    def cancel(self) -> None:
        self.api.cancel()

    @Slot("QVariantList", result=bool)
    def dropPosts(self, urls: list[QUrl]) -> bool:
        return self.openFiles(urls, bool(self.articles.items))

    @Slot("QVariantList", bool, result=bool)
    def openFiles(self, urls: list[QUrl], append: bool) -> bool:
        if not all(url.isLocalFile() for url in urls):
            self.jobs.report_error("请选择本地文件或文件夹。")
            return False
        paths = [Path(url.toLocalFile()) for url in urls]
        result = self.api.import_files(paths, append=append)
        return result.status not in (Status.BLOCKED, Status.FAILED)

    def _reset_document(self) -> None:
        self.closeReader()
        self.analysis.reset()
        self._edits.inputs = None
        self._edits.discard()
        self._studio.set_output(None)
        self.detail_index = 1
        self.share_choices = []
        self.share_term = None
        self.share_url = self.share_error = ""
        self.images.frames.pop("share", None)
        self.shareChanged.emit()

    def _articles_renamed(self) -> None:
        items = self.articles.items
        self.document_path = ""
        self.filename = self.file_hint = ""
        if len(items) == 1:
            item = items[0]
            self.filename = item.title
            self.file_hint = item.label
            if item.source and not item.source[1]:
                self.document_path = str(item.source[0])
                self.file_hint = self.document_path
        elif items:
            self.filename = f"{len(items):,} 篇文章"
        if self.details.analysis:
            self.details.term_sources = items
            self.termChanged.emit()
        self.changed.emit()

    def _articles_committed(self, reset: bool, analyze: bool) -> None:
        if reset:
            self._reset_document()
            self.result_index = 0
            self.timeline = Timeline()
            self.review = AnnualReview()
            self.calendarChanged.emit()
            self.annualChanged.emit()
            self.period_changed()
        else:
            self.analysis.clear_cache()
            self._edits.clear_selection()
            self._studio.set_output(None, keep_previous=True)
        self.detail_index = 1
        if len(self.articles.items) == 1 and self.details.column == 2:
            self.details.column, self.details.ascending = 1, False
        self.details.set_result(None, ())
        self.termPageChanged.emit()
        self.termChanged.emit()
        self._articles_renamed()
        self.jobs.report_error("")
        if analyze:
            self.analyze()

    @Slot(QUrl)
    def openPosts(self, url: QUrl) -> None:
        self.openFiles([url], False)

    def load_records(self, path: Path) -> Operation:
        def loaded(data: tuple[tuple[BlogPost, ...], int]) -> Reason | None:
            # Ask only after a successful read. Cancelling keeps the original document.
            def accept() -> None:
                self._confirm_edits(
                    f"导入「{path.name}」前，是否保存这些改动？",
                    lambda: install(*data),
                )

            if self.articles.items:
                self.articles.ask(
                    "切换到带日期的记录？",
                    f"用「{path.name}」替换 {len(self.articles.items):,} 篇文章。",
                    "打开记录",
                    accept,
                )
            else:
                accept()
            return self.api.confirmation

        def install(posts: tuple[BlogPost, ...], size: int) -> None:
            self.document_path = str(path)
            self.filename, self.file_hint = path.name, f"{path} · {size:,} 字节"
            self._reset_document()
            self.articles.switch_to_blog(len(posts))
            self.timeline.load(posts)
            self.details.set_result(None, ())
            self._load_review_year(int(self.timeline.years[0]))
            self.detail_index = 1
            self.period_changed()
            self.termPageChanged.emit()
            self.termChanged.emit()
            self.jobs.notify("文件已读取")
            self._maybe_annual()

        return self.jobs.start(
            "import",
            "正在读取记录…",
            lambda *_: (read_posts(path), path.stat().st_size),
            loaded,
        )

    @Slot(str, str)
    def setDates(self, start: str, end: str) -> None:
        # DateField also sends incomplete dates while a user is typing.
        if not self.job and not self.articles.items:
            self.update_dates(start, end, keep_selection=True)

    def update_dates(
        self, start: str, end: str, *, keep_selection: bool = False
    ) -> None:
        timeline = self.timeline
        if (start, end) == (timeline.start, timeline.end) and (
            keep_selection or not timeline.selection
        ):
            return
        timeline.set_dates(start, end)
        self.period_changed()

    @Slot(str)
    def setAnalysisYear(self, year: str) -> None:
        if year in self.timeline.years:
            self.api.set_year(int(year))

    @Slot()
    def showAllYears(self) -> None:
        self.api.set_year(None)

    @Slot(str)
    def setReviewYear(self, year: str) -> None:
        if (
            not self.job
            and year in self.timeline.years
            and int(year) != self.review.year
        ):
            self._load_review_year(int(year))
            self.changed.emit()
            self._maybe_annual()

    def _load_review_year(self, year: int) -> None:
        self.closeReader()
        self.review.select_year(year, self.timeline.posts)
        self.calendarChanged.emit()
        self.annualChanged.emit()

    def period_changed(self) -> None:
        self.closeReader()
        self.details.posts.replace(self.timeline.visible)
        self.jobs.clear_notice()
        self.postPageChanged.emit()
        self._studio.cloudChanged.emit()

    @Slot()
    def clearSelection(self) -> None:
        self.api.clear_period()

    @Slot(str, str)
    def selectPeriod(self, kind: str, key: str) -> None:
        selected = self.timeline.selection
        target = f"hour:{key}" if kind == "hour" else key
        if (
            selected
            and selected.period.start.year == self.review.year
            and selected.key == target
        ):
            if self.api.unavailable(Action.PERIOD) is None:
                self.detail_index = 1
                self.api.clear_period()
        else:
            self.api.set_period(kind, key)

    @Slot(int)
    def setDetailTab(self, index: int) -> None:
        self.detail_index = index
        self.changed.emit()

    @Slot(int)
    def setResultTab(self, index: int) -> None:
        if index == 1 and not self.review.posts:
            return
        if index != self.result_index:
            self.jobs.clear_notice()
            self.closeReader()
            if index == 1 and self.review.result is not None and not self.job:
                # A custom dictionary may have changed outside the settings UI.
                if self._read_inputs() is None:
                    self.review.attempted = True
        self.result_index = index
        self.changed.emit()
        self._maybe_annual()

    @Slot(bool, int)
    def turnPage(self, terms: bool, step: int) -> None:
        if terms:
            self.details.terms.turn(step)
            self.termPageChanged.emit()
        else:
            self.details.posts.turn(step)
            self.postPageChanged.emit()

    @Slot(str)
    def searchTerms(self, text: str) -> None:
        self.details.query = text
        self.details.filter()
        self.termPageChanged.emit()
        self.termChanged.emit()

    @Slot(int)
    def sortTerms(self, column: int) -> None:
        ascending = (
            not self.details.ascending if self.details.column == column else column == 0
        )
        self.api.set_sort(column, ascending)

    @Slot(str)
    def selectTerm(self, text: str) -> None:
        self.details.selected = text
        self.termChanged.emit()

    @Slot(str)
    def readTerm(self, word: str) -> None:
        result = self.current_analysis()
        if not result:
            return
        term = next((t for t in result.terms if t.text == word), None)
        if term:
            if self.articles.items:
                self.articles.read_term(term)
            else:
                self._read_posts(term, self.details.term_sources)

    def _read_posts(self, term: Term, posts: tuple[BlogPost, ...]) -> None:
        self.reading = term
        self.matches.replace(tuple(p for p in posts if p.post.id in term.post_ids))
        self.readerChanged.emit()

    @Slot(int)
    def turnReader(self, step: int) -> None:
        self.matches.turn(step)
        self.readerChanged.emit()

    @Slot()
    def closeReader(self) -> None:
        self.articles.close_reader()
        if self.reading:
            self.reading = None
            self.matches.replace(())
            if self.review.keyword:
                self.review.keyword = None
                self.annualChanged.emit()
            self.readerChanged.emit()

    @Slot(result="QVariantMap")
    def importPrompt(self) -> dict:
        try:
            return import_prompt()
        except OSError, ValueError:
            self.jobs.report_error(
                "无法读取整理指令，请从使用指南打开「用 AI 整理拾言词云素材」。"
            )
            return {}

    @Slot(str)
    def copy(self, text: str) -> None:
        QGuiApplication.clipboard().setText(text)

    @Slot()
    def analyze(self) -> None:
        # A click on 重新分析 explicitly refreshes the displayed result.
        self.api.analyze(force=self.current_analysis() is not None)

    def _maybe_annual(self) -> None:
        if (
            self.result_index == 1
            and not self.in_settings
            and not self._after_edits
            and not self.jobs.closing
            and not self.articles.blocked
            and not self.review.attempted
        ):
            self.analyzeYear()

    @Slot()
    def analyzeYear(self) -> None:
        if self.review.posts and not self.job and not self.jobs.closing:
            self.run_analysis(self.review.posts, annual=True)

    def _read_inputs(
        self, lists: WordListSnapshot | None = None
    ) -> AnalysisInputs | None:
        try:
            inputs = AnalysisInputs(
                self.preferences.analysis(), lists or self.preferences.word_lists.read()
            )
            _ = inputs.lists.words
        except (OSError, ValueError) as error:
            self.analysis.reset()
            self._reset_analysis_views()
            self.jobs.report_error(str(error))
            return None
        if self.analysis.configure(inputs):
            self._reset_analysis_views()
        return inputs

    def run_analysis(
        self, posts: Documents, *, annual: bool, force: bool = False
    ) -> Operation:
        inputs = self._read_inputs()
        if annual:
            self.review.attempted = True
        if inputs is None:
            return Operation.failed(self.jobs.error)
        if not annual:
            if not force and self.current_analysis() is not None:
                return Operation()
            self.closeReader()

        entries = tuple(p.post for p in posts)
        period = self._scope

        def present(result: AnalysisResult) -> None:
            if annual:
                self._set_annual(result)
            else:
                same = self.details.term_sources == posts
                changes = self.analysis.display(
                    period, self.details.analysis if same else None, result
                )
                self.details.set_result(result, posts, preserve=same)
                if self.articles.items:
                    self.articles.reason = ""
                    self.articles.clear_undo()
                    self.articles.changed.emit()
                self._edits.inputs = inputs
                self._edits.clear_selection()
                self.detail_index = 0
                self._studio.set_output(None, keep_previous=True)
                self.termPageChanged.emit()
                self.termChanged.emit()
                if changes:
                    self.jobs.notify(changes, duration_ms=8000)
                else:
                    self.jobs.notify(f"分析完成 · {len(result.terms):,} 个词")

        if not force:
            cached = self.analysis.lookup(entries)
            if cached is not None:
                self.jobs.error = ""
                present(cached)
                self.changed.emit()
                return Operation()

        def done(result: AnalysisResult) -> Reason | None:
            if not annual and (period != self._scope or inputs != self.analysis.inputs):
                return Reason.REVISION_CHANGED
            self.analysis.remember(entries, result)
            if (
                not annual
                and self.review.result is not None
                and posts == self.review.posts
            ):
                self._set_annual(result)
            present(result)

        return self.jobs.start(
            "annual" if annual else "analyze",
            "正在整理年度关键词…" if annual else "正在准备分词…",
            lambda cancelled, on_progress: self.backend.analyze(
                inputs.config,
                entries,
                cancelled,
                on_progress=on_progress,
                word_lists=inputs.lists.words,
            ),
            done,
        )

    def _set_annual(self, result: AnalysisResult | None) -> None:
        if self.review.keyword:
            self.closeReader()
        self.review.set_result(result)
        self.annualChanged.emit()

    @Slot(str)
    def selectKeyword(self, text: str) -> None:
        term = next((term for term in self.review.terms if term.text == text), None)
        if not term or self.review.keyword == term:
            self.closeReader()
            return
        self.review.keyword = term
        self._read_posts(term, self.review.posts)
        self.annualChanged.emit()

    @Slot()
    def load_resources(self) -> None:
        self._studio.load_resources()

    @Property(QObject, constant=True)
    def studio(self) -> CloudStudio:
        return self._studio

    @Slot()
    def openShare(self) -> None:
        terms = self.review.terms
        self.share_term = self.review.keyword or (terms[0] if terms else None)
        self.share_choices = excerpt_choices(self.review.posts, self.share_term)
        self.renderShare(False)

    @Slot(result="QVariantList")
    def shareChoices(self) -> list[dict]:
        return self.share_choices

    @Slot(bool, int, str, bool)
    def renderShare(
        self, include: bool, index: int = -1, quote: str = "", show_date: bool = True
    ) -> None:
        self.share_error = self.share_url = ""
        self.images.frames.pop("share", None)
        try:
            day = ""
            if index >= 0:
                if index >= len(self.share_choices):
                    raise ValueError("请重新选择摘句来源。")
                choice = self.share_choices[index]
                quote = quote.strip() or choice["quote"]
                if quote not in choice["text"] or len(quote) > 72:
                    raise ValueError("请从原文中选择不超过 72 个字。")
                if show_date:
                    day = choice["day"]
            self.images.frames["share"] = render_card(
                self.review.year,
                self.review.summary,
                self.share_term if include else None,
                quote if index >= 0 else "",
                day,
            )
        except ValueError as error:
            self.share_error = str(error)
        else:
            self.share_version += 1
            self.share_url = f"image://wordkeep/share/{self.share_version}"
        self.shareChanged.emit()

    @Slot(QUrl, bool, result=bool)
    def exportPng(self, url: QUrl, share: bool) -> bool:
        if not url.isLocalFile():
            return False
        path = Path(url.toLocalFile())
        result = self.save_png(path, share=True) if share else self.api.export_png(path)
        return result.status == Status.SUCCEEDED

    def save_png(self, path: Path, *, share: bool) -> Operation:
        data = self.images.frames.get("share") if share else self._studio.export_png
        if data is None:
            return Operation.blocked(Reason.NO_OUTPUT)
        path = export_path(path, ".png")
        try:
            save_export(path, data)
        except OSError as error:
            message = f"无法导出 PNG：{error}"
            if share:
                self.share_error = message
                self.shareChanged.emit()
            else:
                self.jobs.report_error(message)
            return Operation.failed(message)
        self.jobs.notify(f"已保存 · {path.name}")
        return Operation()

    @Slot(bool, result=QUrl)
    def pngDestination(self, share: bool) -> QUrl:
        return destination(
            f"Wordkeep-{self.review.year}.png" if share else "Wordkeep.png"
        )

    @Slot(int)
    def openSettings(self, section: int, word: str = "") -> None:
        if self.job or self.jobs.closing or self._after_edits or self.articles.blocked:
            return

        def enter() -> None:
            self.jobs.clear_notice()
            self.in_settings = True
            self.settings_session.open(section, word)
            self.changed.emit()

        if section in (1, 2):
            self._confirm_edits(
                "编辑整份词表前，是否保存词频表中的改动？",
                enter,
            )
        else:
            enter()

    def _leave_settings(self) -> None:
        self.in_settings = False
        self.changed.emit()
        self._maybe_annual()

    @Slot()
    def saveAndAnalyze(self) -> None:
        session = self.settings_session
        if not self.in_settings or self.job or session.section not in (1, 2):
            return
        session.save(reanalyze=True)

    def _reanalyze_saved(self) -> None:
        self.setResultTab(0)
        self.settings_session.navigate(-1)
        self.analyze()

    def _reset_analysis_views(self) -> None:
        self.closeReader()
        self._set_annual(None)
        self.termPageChanged.emit()
        self.termChanged.emit()
        self._studio.cloudChanged.emit()

    def _settings_saved(self) -> None:
        if self.settings_session.section == 0:
            self._read_inputs()
        self.changed.emit()

    def _sync_word_lists(self, lists: WordListSnapshot) -> None:
        self._read_inputs(lists)
        self.changed.emit()

    def _reset_splits(self) -> None:
        self.resetSplits.emit()

    def _clear_cache(self) -> None:
        self.backend.clear_cache()
        self.analysis.clear_cache()
        QPixmapCache.clear()
        try:
            font_catalog_path(self.preferences.profile).unlink(missing_ok=True)
        except OSError as error:
            logger.warning("Cannot clear the system font cache: %s", error)

    @Slot(str, result="QVariantMap")
    def loadSplit(self, name: str) -> dict:
        try:
            return self.preferences.split_layout(name)
        except (OSError, ValueError) as error:
            self.jobs.report_error(str(error))
            return {}

    @Slot(str, "QVariant")
    def saveSplit(self, name: str, ratio: float | None) -> None:
        try:
            self.preferences.set_split(name, ratio)
        except (OSError, ValueError) as error:
            self.jobs.report_error(str(error))

    @Slot(result="QVariantMap")
    def loadGeometry(self) -> dict:
        settings = self.preferences.settings
        return dict(
            width=settings.value("quick/width", 1440, int),
            height=settings.value("quick/height", 1000, int),
        )

    @Slot(int, int)
    def saveGeometry(self, width: int, height: int) -> None:
        self.preferences.settings.setValue("quick/width", width)
        self.preferences.settings.setValue("quick/height", height)
        self.preferences.settings.sync()

    @property
    def awaiting_confirmation(self) -> bool:
        return self.api.confirmation not in (None, Reason.IMPORT_REVIEW)

    @Slot(result=bool)
    def requestClose(self) -> bool:
        if self.awaiting_confirmation:
            return False
        if (
            not self.jobs.closing
            and self.in_settings
            and self.settings_session.draft != self.settings_session.saved
        ):
            self.settings_session.navigate(-2)
            return False
        if self._edits.pending:
            self._confirm_edits("关闭窗口前，是否保存这些改动？", self.closeReady.emit)
            return False
        self.jobs.closing = True
        if self.job is not None:
            self.jobs.cancel()
        self._studio.stop()
        return self.job is None and self._studio.idle

    def _quit_after_settings(self) -> None:
        if self.requestClose():
            self.closeReady.emit()

    def _complete_close(self) -> None:
        if self.job is None and self._studio.idle:
            QTimer.singleShot(0, self, self.closeReady.emit)

    def shutdown(self) -> None:
        self.jobs.shutdown()
        self.backend.clear_cache()
