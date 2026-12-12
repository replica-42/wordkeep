"""Qt workbench bridge: route QML actions and synchronize the feature models."""

import logging
from pathlib import Path
from sys import platform
from tempfile import TemporaryDirectory

from PySide6.QtCore import Property, QObject, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QGuiApplication, QPixmapCache
from wordkeep_backend import AnalysisResult, AnalysisRunner, Term
from wordkeep_backend.core.font_catalog import font_catalog_path
from wordkeep_backend.core.workspace import WorkspaceStore

from .analysis import AnalysisInputs, AnalysisSession, result_summary
from .annual import excerpt_choices, reading_family, render_card
from .exports import Images, destination, export_path, save_export
from .posts import BlogPost, read_posts
from .projects import Project
from .settings import Preferences, SettingsSession
from .studio import CloudStudio
from .tables import DetailModels, Page
from .tasks import Job, TaskRunner
from .timeline import AnnualReview, Timeline
from .word_edits import WordEdits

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
    resetSplits = Signal()

    def __init__(
        self, preferences: Preferences, *, can_uninstall: bool = False
    ) -> None:
        super().__init__()
        self.preferences = preferences
        self._project_dir: TemporaryDirectory | None = None
        self.workspace_store = WorkspaceStore(preferences.profile)
        self._workspace = self.workspace_store.read()
        self.settings_session = SettingsSession(
            preferences, self, can_uninstall=can_uninstall
        )
        self.settings_session.closed.connect(self._leave_settings)
        self.settings_session.quitRequested.connect(self._quit_after_settings)
        self.settings_session.analysisSaved.connect(self._settings_saved)
        self.settings_session.layoutReset.connect(self._reset_splits)
        self.settings_session.cacheClear.connect(self._clear_cache)
        self.backend = AnalysisRunner()

        self.jobs = TaskRunner(self)
        self.jobs.changed.connect(self.changed)
        self.jobs.restoreStatus.connect(self._post_status)
        self.jobs.finished.connect(self._maybe_annual)
        self.jobs.stopped.connect(self._complete_close)

        self.in_settings = False
        self.filename = self.file_hint = self.document_path = ""
        self.timeline = Timeline(self._workspace.get("analysis_range"))
        self.review = AnnualReview()
        self.analysis = AnalysisSession()
        self._edits = WordEdits(self)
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
            self._current_analysis,
        )
        self._studio.stopped.connect(self._complete_close)
        self.share_version = 0
        self.share_term: Term | None = None
        self.share_choices: list[dict] = []
        self.share_url = ""
        self.share_error = ""
        self._reading_family = reading_family()

    def _current_analysis(self) -> AnalysisResult | None:
        result = self.details.analysis
        return (
            result if self.analysis.is_current(self.timeline.period, result) else None
        )

    @property
    def job(self) -> Job | None:
        return self.jobs.job

    @property
    def error(self) -> str:
        return self.jobs.error

    @property
    def status(self) -> str:
        return self.jobs.status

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
            or not self._current_analysis()
        ):
            return False
        try:
            if self.settings_session.analysis_preferences.analysis() != inputs.config:
                raise ValueError("分析设置已更新，请重新分析后再确认。")
            self._edits.save()
        except (OSError, ValueError) as error:
            self.jobs.report_error(str(error))
            return False
        self.setResultTab(0)
        self.analyze()
        return True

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
        fresh = self._current_analysis() is not None
        return dict(
            **self.jobs.state(),
            **self.timeline.state(self.review.year),
            **result_summary(self.details.analysis, fresh),
            staleReason=self.analysis.stale_reason()
            if self.details.analysis and not fresh
            else "",
            changes=self.analysis.changes if fresh else "",
            settings=self.in_settings,
            project=self._project_dir is not None,
            canSaveProject=fresh and not self.job and not self.jobs.closing,
            filename=self.filename,
            fileHint=self.file_hint,
            canAnalyze=not self.job
            and not self.jobs.closing
            and bool(self.timeline.visible),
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
                f"{self.reading.document_count:,} 篇博文"
            )
            if self.reading
            else "",
            page=self.details.post_page(self.matches, word),
        )

    @Property(dict, notify=termPageChanged)
    def termPage(self) -> dict:
        inputs = self.analysis.inputs
        return self.details.term_page(inputs.dictionary if inputs else frozenset())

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
        self._workspace.update(changes)
        try:
            if self._project_dir is None:
                self.workspace_store.save(changes)
        except (OSError, ValueError) as error:
            self.jobs.report_error(f"无法保存工作区设置：{error}")

    @Slot()
    def dismissError(self) -> None:
        self.jobs.report_error("")

    @Slot()
    def cancel(self) -> None:
        self.jobs.cancel()

    @Slot("QVariantList", result=bool)
    def dropPosts(self, urls: list[QUrl]) -> bool:
        if self.job or self.in_settings or self.jobs.closing:
            return False
        if (
            len(urls) != 1
            or not urls[0].isLocalFile()
            or Path(urls[0].toLocalFile()).suffix.lower()
            not in {".jsonl", ".ndjson", ".wordkeep"}
        ):
            self.jobs.report_error(
                "请拖入一个本地 JSONL 或 NDJSON 博文文件，或一个 .wordkeep 作品。"
            )
            return False
        self.openPosts(urls[0])
        return True

    @Slot(QUrl)
    def openPosts(self, url: QUrl) -> None:
        if not url.isLocalFile() or self.job or self.in_settings or self.jobs.closing:
            return
        path = Path(url.toLocalFile())
        if path.suffix.lower() == ".wordkeep":
            self._open_project(path)
            return

        restore = self._project_dir is not None

        def read(*_):
            posts = read_posts(path)
            workspace = self.workspace_store.read() if restore else None
            mask = (
                CloudStudio.restore_mask(workspace.get("mask")) if workspace else None
            )
            return posts, path.stat().st_size, workspace, mask

        def loaded(data) -> None:
            posts, size, workspace, mask = data
            timeline = Timeline()
            timeline.load(
                posts, (workspace if restore else self._workspace).get("analysis_range")
            )
            if restore:
                self._switch_workspace(workspace, None, self.preferences)
                self._studio.restore(mask, None)
            self._install_document(path, size, timeline)

        self.jobs.start("import", "正在读取博文…", read, loaded)

    def _switch_workspace(
        self,
        workspace: dict,
        folder: TemporaryDirectory | None,
        preferences: Preferences,
    ) -> None:
        previous = self._project_dir
        self._project_dir = folder
        self.settings_session.analysis_preferences = preferences
        self._workspace.clear()
        self._workspace.update(workspace)
        if previous:
            previous.cleanup()

    def _open_project(self, path: Path) -> None:
        def read(*_):
            folder = TemporaryDirectory(prefix="wordkeep-")
            try:
                return (
                    Project.open(path, Path(folder.name)),
                    path.stat().st_size,
                    folder,
                )
            except Exception:
                folder.cleanup()
                raise

        def loaded(data) -> None:
            project, size, folder = data
            preferences = Preferences(Path(folder.name))
            inputs = AnalysisInputs.read(preferences.analysis())
            self._switch_workspace(project.workspace, folder, preferences)
            self._install_document(path, size, project.timeline, inputs)
            self.analysis.display(self.timeline.period, None, project.result)
            self.analysis.remember(
                tuple(p.post for p in self.timeline.visible), project.result
            )
            self.details.set_result(project.result, self.timeline.visible)
            self._studio.restore(project.mask, project.output)
            self.termPageChanged.emit()
            self.termChanged.emit()
            self.jobs.status = "作品已打开 · 使用独立词表"

        self.jobs.start("import", "正在打开作品…", read, loaded)

    def _install_document(
        self,
        path: Path,
        size: int,
        timeline: Timeline,
        inputs: AnalysisInputs | None = None,
    ) -> None:
        self.document_path = str(path)
        self.filename = f"作品 · {path.name}" if inputs else path.name
        self.file_hint = f"{path} · {size:,} 字节"
        self.timeline = timeline
        self.analysis.reset(inputs)
        self._edits.inputs = inputs
        self._edits.discard()
        self.details.set_result(None, ())
        self._studio.set_output(None)
        year = self._workspace.get("review_year")
        years = timeline.years
        self._load_review_year(int(str(year if year in years else years[0])))
        self.detail_index = 0 if inputs else 1
        if inputs:
            self.result_index = 0
        self._period_changed(remember=False)
        self.termPageChanged.emit()
        self.termChanged.emit()
        self.jobs.status = "文件已读取"

    @Slot(result=QUrl)
    def projectDestination(self) -> QUrl:
        if self._project_dir:
            return QUrl.fromLocalFile(self.document_path)
        return destination(Path(self.document_path).stem + ".wordkeep")

    @Slot(QUrl)
    def saveProject(self, url: QUrl) -> None:
        if not url.isLocalFile() or self.job or self.jobs.closing:
            return
        if self._edits.pending:
            self.jobs.report_error("请先确认或撤销待保存的词表改动。")
            return
        inputs = self._read_inputs()
        result = self._current_analysis()
        if not inputs:
            return
        if not result:
            self.jobs.report_error("请先分析当前时段，再保存作品。")
            return
        path = export_path(url, ".wordkeep")
        project = Project.capture(self.timeline, self.review.year, result, self._studio)

        def done(_):
            self.jobs.status = f"作品已保存 · {path.name}"
            if self._project_dir:
                self.filename = f"作品 · {path.name}"
                self.document_path = str(path)
                self.file_hint = str(path)

        self.jobs.start(
            "save", "正在保存作品…", lambda *_: project.save(path, inputs), done
        )

    @Slot(str, str)
    def setDates(self, start: str, end: str) -> None:
        if not self.job and (start, end) != (self.timeline.start, self.timeline.end):
            self.timeline.set_dates(start, end)
            self._period_changed()

    @Slot(str)
    def setAnalysisYear(self, year: str) -> None:
        if (
            not self.job or self.jobs.job_kind == "annual"
        ) and year in self.timeline.years:
            self.timeline.set_year(year)
            self._period_changed()

    @Slot()
    def showAllYears(self) -> None:
        if self.timeline.posts and not self.job:
            self.timeline.show_all()
            self._period_changed()

    @Slot(str)
    def setReviewYear(self, year: str) -> None:
        if (
            not self.job
            and year in self.timeline.years
            and int(year) != self.review.year
        ):
            self._load_review_year(int(year))
            self.changed.emit()
            self._remember(review_year=year)
            self._maybe_annual()

    def _load_review_year(self, year: int) -> None:
        self.closeReader()
        self.review.select_year(year, self.timeline.posts)
        self.calendarChanged.emit()
        self.annualChanged.emit()

    def _period_changed(self, *, remember: bool = True) -> None:
        self.closeReader()
        self.details.posts.replace(self.timeline.visible)
        if not self.job:
            self._post_status()
        if remember:
            self._remember_range()
        self.postPageChanged.emit()
        self.changed.emit()
        self._studio.cloudChanged.emit()

    def _remember_range(self) -> None:
        period = self.timeline.period
        if period:
            selected = {"from": str(period.start), "to": str(period.end)}
            if selected != self._workspace.get("analysis_range"):
                self._remember(analysis_range=selected)

    def _post_status(self) -> None:
        count = len(self.timeline.visible)
        self.jobs.status = f"{count:,} 篇博文" if self.timeline.posts else ""

    @Slot()
    def clearSelection(self) -> None:
        if self.timeline.selection:
            self.setAnalysisYear(f"{self.timeline.selection.period.start.year:04d}")

    @Slot(str, str)
    def selectPeriod(self, kind: str, key: str) -> None:
        if self.job and self.jobs.job_kind != "annual":
            return
        selection = self.review.summary.select_period(self.review.year, kind, key)
        if selection:
            self.detail_index = 1
            self.timeline.toggle(selection)
            self._period_changed()

    @Slot(int)
    def setDetailTab(self, index: int) -> None:
        self.detail_index = index
        self.changed.emit()

    @Slot(int)
    def setResultTab(self, index: int) -> None:
        if index == 1 and not self.review.posts:
            return
        if index != self.result_index:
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
        self.details.sort(column)
        self.termPageChanged.emit()
        self.termChanged.emit()

    @Slot(str)
    def selectTerm(self, text: str) -> None:
        self.details.selected = text
        self.termChanged.emit()

    @Slot(str)
    def readTerm(self, word: str) -> None:
        result = self._current_analysis()
        if not result:
            return
        term = next((t for t in result.terms if t.text == word), None)
        if term:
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
        if self.reading:
            self.reading = None
            self.matches.replace(())
            if self.review.keyword:
                self.review.keyword = None
                self.annualChanged.emit()
            self.readerChanged.emit()

    @Slot(str)
    def copy(self, text: str) -> None:
        QGuiApplication.clipboard().setText(text)

    @Slot()
    def analyze(self) -> None:
        if self.timeline.visible and not self.job and not self.jobs.closing:
            self.closeReader()
            self._remember_range()
            self._analyze(self.timeline.visible, annual=False)

    def _maybe_annual(self) -> None:
        if (
            self.result_index == 1
            and not self.in_settings
            and not self.review.attempted
        ):
            self.analyzeYear()

    @Slot()
    def analyzeYear(self) -> None:
        if self.review.posts and not self.job and not self.jobs.closing:
            self._analyze(self.review.posts, annual=True)

    def _read_inputs(self) -> AnalysisInputs | None:
        try:
            inputs = AnalysisInputs.read(
                self.settings_session.analysis_preferences.analysis()
            )
        except (OSError, ValueError) as error:
            self.analysis.reset()
            self._reset_analysis_views()
            self.jobs.report_error(str(error))
            return None
        if self.analysis.configure(inputs):
            self._reset_analysis_views()
        return inputs

    def _analyze(self, posts: tuple[BlogPost, ...], *, annual: bool) -> None:
        inputs = self._read_inputs()
        if annual:
            self.review.attempted = True
        if inputs is None:
            return

        entries = tuple(p.post for p in posts)
        period = self.timeline.period

        def present(result: AnalysisResult) -> None:
            if annual:
                self._set_annual(result)
                self._post_status()
            else:
                same = self.details.term_sources == posts
                self.analysis.display(
                    period, self.details.analysis if same else None, result
                )
                self.details.set_result(result, posts, preserve=same)
                self._edits.inputs = inputs
                self._edits.clear_selection()
                self.detail_index = 0
                self._studio.set_output(None, keep_previous=True)
                self.termPageChanged.emit()
                self.termChanged.emit()
                self.jobs.status = (
                    self.analysis.changes or f"分析完成 · {len(result.terms):,} 个词"
                )

        # The explicit 重新分析 action must still run the model.
        if annual or self._current_analysis() is None:
            cached = self.analysis.lookup(entries)
            if cached is not None:
                self.jobs.error = ""
                present(cached)
                self.changed.emit()
                return

        def done(result: AnalysisResult) -> None:
            self.analysis.remember(entries, result)
            if (
                not annual
                and self.review.result is not None
                and posts == self.review.posts
            ):
                self._set_annual(result)
            present(result)

        self.jobs.start(
            "annual" if annual else "analyze",
            "正在整理年度关键词…" if annual else "正在准备分词…",
            lambda cancelled, on_progress: self.backend.analyze(
                inputs.config, entries, cancelled, on_progress=on_progress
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
                    raise ValueError("请重新选择博文。")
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
        data = self.images.frames.get("share") if share else self._studio.export_png
        if data is None:
            return False
        path = export_path(url, ".png")
        try:
            save_export(path, data)
        except OSError as error:
            message = f"无法导出 PNG：{error}"
            if share:
                self.share_error = message
                self.shareChanged.emit()
            else:
                self.jobs.report_error(message)
            return False
        self.jobs.status = f"已保存 · {path.name}"
        self.changed.emit()
        return True

    @Slot(bool, result=QUrl)
    def pngDestination(self, share: bool) -> QUrl:
        return destination(
            f"Wordkeep-{self.review.year}.png" if share else "Wordkeep.png"
        )

    @Slot(int, str)
    def openSettings(self, section: int, word: str) -> None:
        if self.job is None:
            self.in_settings = True
            self.settings_session.open(section, word)
            self.changed.emit()

    def _leave_settings(self) -> None:
        self.in_settings = False
        self.changed.emit()
        self._maybe_annual()

    @Slot()
    def saveAndAnalyze(self) -> None:
        session = self.settings_session
        if not self.in_settings or self.job or session.section not in (1, 2):
            return
        session.save()
        if session.error or session.draft != session.saved:
            return
        self.setResultTab(0)
        session.navigate(-1)
        self.analyze()

    def _reset_analysis_views(self) -> None:
        self.closeReader()
        self._set_annual(None)
        self.termChanged.emit()
        self._studio.cloudChanged.emit()

    def _settings_saved(self) -> None:
        if self._read_inputs() is not None:
            self.jobs.status = "设置已保存"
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

    @Slot(result=bool)
    def requestClose(self) -> bool:
        if (
            not self.jobs.closing
            and self.in_settings
            and self.settings_session.draft != self.settings_session.saved
        ):
            self.settings_session.navigate(-2)
            return False
        self.jobs.closing = True
        if self.job is not None:
            self.cancel()
        self._studio.stop()
        return self.job is None and self._studio.idle

    def _quit_after_settings(self) -> None:
        if self.requestClose():
            self.closeReady.emit()

    def _complete_close(self) -> None:
        if self.job is None and self._studio.idle:
            QTimer.singleShot(0, self, self.closeReady.emit)

    def shutdown(self) -> None:
        self.jobs.pool.waitForDone()
        self.backend.clear_cache()
        if self._project_dir:
            self._project_dir.cleanup()
            self._project_dir = None
