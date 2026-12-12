"""Connect the QML workbench to import, analysis, cloud export and settings."""

import logging
from collections.abc import Callable
from concurrent.futures import CancelledError
from datetime import date
from pathlib import Path
from sys import platform
from threading import Event

from PySide6.QtCore import (
    Property,
    QObject,
    QSaveFile,
    QStandardPaths,
    Qt,
    QThreadPool,
    QTimer,
    QUrl,
    Signal,
    Slot,
)
from PySide6.QtGui import QGuiApplication, QImage, QPixmapCache
from PySide6.QtQuick import QQuickImageProvider
from wordkeep_backend import (
    AnalysisResult,
    AnalysisRunner,
    SystemFont,
    Term,
    TextMaskResult,
    WordCloudConfig,
    WordCloudResult,
    export_glyph_zip,
    generate_text_mask,
    generate_wordcloud,
    list_colormaps,
    list_system_fonts,
    load_word_list,
)
from wordkeep_backend.core.analysis import AnalysisProgressCallback
from wordkeep_backend.core.cloud import colormap_samples
from wordkeep_backend.core.font_catalog import cached_system_fonts, font_catalog_path
from wordkeep_backend.core.mask_preview import MaskCloudPreview
from wordkeep_backend.core.workspace import WorkspaceStore

from .annual import (
    Selection,
    Summary,
    calendar,
    keyword_layout,
    reading_family,
    render_card,
)
from .cloud import CloudOptions, MaskImage
from .posts import AnalysisRange, BlogPost, read_posts
from .settings import Preferences, SettingsSession
from .tables import DetailModels, Page
from .tasks import Job

logger = logging.getLogger(__name__)


class Images(QQuickImageProvider):
    def __init__(self) -> None:
        super().__init__(QQuickImageProvider.ImageType.Image)
        self.frames: dict[str, QImage] = {}

    def requestImage(self, image_id, size, requested_size) -> QImage:
        image = self.frames.get(image_id.partition("/")[0], QImage())
        if size is not None:
            size.setWidth(image.width())
            size.setHeight(image.height())
        return image


class Workbench(QObject):
    changed = Signal()
    postPageChanged = Signal()
    termPageChanged = Signal()
    termChanged = Signal()
    readerChanged = Signal()
    calendarChanged = Signal()
    annualChanged = Signal()
    cloudChanged = Signal()
    textMaskChanged = Signal()
    shareChanged = Signal()
    closeReady = Signal()
    resetSplits = Signal()

    def __init__(
        self, preferences: Preferences, *, can_uninstall: bool = False
    ) -> None:
        super().__init__()
        self.preferences = preferences
        self.workspace_store = WorkspaceStore(preferences.profile)
        self._workspace = self.workspace_store.read()
        self._settings = SettingsSession(preferences, self, can_uninstall=can_uninstall)
        self._settings.closed.connect(self._leave_settings)
        self._settings.quitRequested.connect(self._quit_after_settings)
        self._settings.analysisSaved.connect(self._settings_saved)
        self._settings.layoutReset.connect(self._reset_splits)
        self._settings.cacheClear.connect(self._clear_cache)
        self.backend = AnalysisRunner()
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(2)
        self.job: Job | None = None
        self.resources: Job | None = None
        self.completed: Callable | None = None
        self.job_kind = ""
        self.analysis_progress = -1.0
        self.closing = False
        self.in_settings = False
        self.status = self.error = self.filename = self.file_hint = ""
        self.document_path = ""
        remembered_range = self._workspace.get("analysis_range")
        self.start = (
            remembered_range["from"] if isinstance(remembered_range, dict) else ""
        )
        self.end = remembered_range["to"] if isinstance(remembered_range, dict) else ""
        self.period: AnalysisRange | None = None
        self.posts: tuple[BlogPost, ...] = ()
        self.visible: tuple[BlogPost, ...] = ()
        self.detail_index, self.result_index = 1, 0
        self.details = DetailModels()
        self.reading: Term | None = None
        self.matches = Page[BlogPost]()
        self.analysis_period: AnalysisRange | None = None
        self.word_sets: dict[str, frozenset[str]] = {}
        self.selection: Selection | None = None
        self.years: list[str] = []
        self.year = date.today().year
        self.year_posts: tuple[BlogPost, ...] = ()
        self.summary = Summary(())
        self._calendar = calendar(self.year, self.summary)
        self.annual_result: AnalysisResult | None = None
        self.annual_results: dict[int, AnalysisResult] = {}
        self.annual_attempted = False
        self.keywords = keyword_layout(())
        self.keyword: Term | None = None
        self.options = CloudOptions()
        remembered_cloud = self._workspace.get("cloud")
        if isinstance(remembered_cloud, dict):
            self.options.restore(remembered_cloud)
        remembered_text = self._workspace.get("text_mask")
        if isinstance(remembered_text, dict):
            path = Path(remembered_text["font_path"])
            if path.is_file():
                self.options.add_font(path.stem, path)
        self._cloud_zoom = self._workspace.get("cloud_zoom", "fit")
        self.images = Images()
        self.output: WordCloudResult | None = None
        self.output_spec: tuple[WordCloudConfig, MaskImage | None] | None = None
        self.image_version = 0
        self._mask_version = 0
        self._mask_preview = MaskCloudPreview()
        self._mask_preview_job: Job | None = None
        self._sample_request: tuple[int, str, str] | None = None
        self._sample_ready: tuple[int, str, str] | None = None
        self._sample_version = 0
        self._text_mask: TextMaskResult | None = None
        self._text_mask_recipe: dict | None = None
        self._text_mask_version = 0
        self._text_mask_error = ""
        self.share_version = 0
        self.share_term: Term | None = None
        self.share_url = ""
        self.share_error = ""
        self._read_word_lists()
        self._reading_family = reading_family()
        self.cloudChanged.connect(self._schedule_mask_preview)

    @Property(QObject, constant=True)
    def settings(self) -> SettingsSession:
        return self._settings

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

    def _fresh(self) -> bool:
        return (
            self.period is not None
            and self.details.analysis is not None
            and self.analysis_period == self.period
        )

    def _cloud_fresh(self) -> bool:
        return (
            self.output_spec is not None
            and self._fresh()
            and bool(self.options.font)
            and self.output_spec == (self.options.config(), self.options.mask)
        )

    @Property("QVariantMap", notify=changed)
    def state(self) -> dict:
        result, selection = self.details.analysis, self.selection
        chart_selection = (
            selection
            if selection and selection.period.start.year == self.year
            else None
        )
        busy = self.job is not None or self.closing
        headline = ""
        if result and result.terms and result.post_count and self._fresh():
            first = result.terms[0]
            share = first.document_count / result.post_count
            percentage = f"{share:.1%}" if share >= 0.001 else "不到 0.1%"
            headline = f"「{first.text}」出现在 {percentage} 的博文中。"
        year = self.start[:4]
        whole_year = (
            year in self.years
            and self.start == f"{year}-01-01"
            and self.end == f"{year}-12-31"
        )
        if selection:
            scope = selection.label
        elif whole_year:
            scope = f"{year} 年"
        elif self.start == self.end:
            scope = self.start
        else:
            scope = f"{self.start}  –  {self.end}"
        return dict(
            busy=busy,
            job=self.job_kind,
            analysisProgress=self.analysis_progress,
            settings=self.in_settings,
            status=self.status,
            error=self.error,
            filename=self.filename,
            totalPosts=f"{len(self.posts):,}",
            scopeCount=f"{len(self.visible):,}",
            fullFile=bool(self.posts)
            and not self.selection
            and self.start == str(self.posts[-1].day)
            and self.end == str(self.posts[0].day),
            scopeLabel=scope,
            headline=headline,
            fileHint=self.file_hint,
            start=self.start,
            end=self.end,
            years=self.years,
            analysisYear=year if whole_year else "",
            reviewYear=f"{self.year:04d}",
            invalid=bool(self.posts) and self.period is None,
            analyzed=result is not None,
            numTerms=f"{len(result.terms):,}" if result else "—",
            topTerms=[
                dict(word=t.text, count=t.occurrences, docs=t.document_count)
                for t in result.terms[:5]
            ]
            if result and self._fresh()
            else [],
            hasTerms=bool(result and result.terms),
            stale=bool(result) and not self._fresh(),
            canAnalyze=not busy and bool(self.visible),
            cancellable=bool(
                self.job
                and not self.job.cancelled.is_set()
                and self.job_kind in ("analyze", "annual", "generate")
            ),
            detailIndex=self.detail_index,
            resultIndex=self.result_index,
            selectionKey=chart_selection.key if chart_selection else "",
            selectionLabel=f"{scope} · {len(self.visible):,} 篇博文"
            if selection
            else "",
            selectionCalendar=bool(
                chart_selection and chart_selection.period.hour is None
            ),
        )

    @Property("QVariantMap", notify=postPageChanged)
    def postPage(self) -> dict:
        return self.details.post_page(self.details.posts)

    @Property("QVariantMap", notify=readerChanged)
    def reader(self) -> dict:
        word = self.reading.text if self.reading else ""
        return dict(
            word=word,
            annual=self.keyword is not None,
            countText=(
                f"{self.reading.occurrences:,} 次 · "
                f"{self.reading.document_count:,} 篇博文"
            )
            if self.reading
            else "",
            page=self.details.post_page(self.matches, word),
        )

    @Property("QVariantMap", notify=termPageChanged)
    def termPage(self) -> dict:
        return self.details.term_page()

    @Property("QVariantMap", notify=termChanged)
    def termDetail(self) -> dict:
        detail = self.details.current_detail()
        word = detail["word"]
        return dict(
            **detail,
            dictionary=word in self.word_sets.get("dictionary", ()),
            stopwords=word in self.word_sets.get("stopwords", ()),
        )

    @Property("QVariantMap", notify=calendarChanged)
    def calendarData(self) -> dict:
        return self._calendar

    @Property("QVariantMap", notify=annualChanged)
    def annual(self) -> dict:
        terms = self.annual_result.terms if self.annual_result is not None else ()
        excerpt = self.keyword
        return dict(
            year=self.year,
            hasPosts=bool(self.year_posts),
            attempted=self.annual_result is not None,
            story=self.summary.story("你", terms[0] if terms else None),
            layout=self.keywords,
            word=excerpt.text if excerpt else "",
            docs=excerpt.document_count if excerpt else 0,
        )

    @Property("QVariantMap", notify=cloudChanged)
    def cloud(self) -> dict:
        options, output = self.options, self._preview_output()
        mask = options.mask
        mask_image = ""
        if mask is not None:
            mask_image = (
                QUrl.fromLocalFile(str(mask.source)).toString()
                if isinstance(mask.source, Path)
                else f"image://wordkeep/mask/{self._mask_version}"
            )
        sample = self._sample_spec()
        has_sample = bool(
            sample and self._sample_ready and sample[:2] == self._sample_ready[:2]
        )
        width, height = options.canvas()
        target_width = int(width * options.scale)
        target_height = int(height * options.scale)
        fresh = self._cloud_fresh()
        has_terms = self._fresh() and bool(
            self.details.analysis and self.details.analysis.terms
        )
        return dict(
            fonts=options.fonts,
            colormaps=options.colormaps,
            font=options.font,
            width=width,
            height=height,
            colormap=options.colormap,
            words=options.words,
            scale=options.scale,
            zoom=self._cloud_zoom,
            mask=mask.name if mask else "",
            textMaskApplied=mask is not None and mask.is_text,
            hasMaskGlyphs=bool(mask and mask.glyphs),
            maskImage=mask_image,
            maskPreview=f"image://wordkeep/mask-preview/{self._sample_version}"
            if has_sample
            else "",
            maskPreviewPending=bool(
                sample
                and not has_sample
                and (
                    self._mask_preview_job is not None or sample != self._sample_request
                )
            ),
            target=f"输出 {target_width} × {target_height} px",
            image=f"image://wordkeep/cloud/{self.image_version}" if output else "",
            imageWidth=output.width if output else 0,
            imageHeight=output.height if output else 0,
            wordCount=len(output.rendered_words) if output else 0,
            hasOutput=self.output is not None,
            stale=bool(output) and not fresh,
            ready=has_terms and bool(options.font),
            exportable=fresh,
            hint=(
                "请选择系统字体或导入字体文件。"
                if has_terms and not options.font
                else ""
            ),
        )

    @Property("QVariantMap", notify=shareChanged)
    def share(self) -> dict:
        return dict(
            image=self.share_url,
            error=self.share_error,
            term=self.share_term.text if self.share_term else "",
        )

    def _sample_spec(self) -> tuple[int, str, str] | None:
        if self.options.mask is None or self._preview_output() is not None:
            return None
        return self._mask_version, self.options.font, self.options.colormap

    def _preview_output(self) -> WordCloudResult | None:
        if (
            self.output is not None
            and self.options.mask is not None
            and not self._cloud_fresh()
        ):
            return None
        return self.output

    @Slot()
    def _schedule_mask_preview(self) -> None:
        mask, spec = self.options.mask, self._sample_spec()
        if spec is None or mask is None:
            self._sample_request = self._sample_ready = None
            self.images.frames.pop("mask-preview", None)
            return
        if (
            self.closing
            or self._mask_preview_job is not None
            or spec == self._sample_request
        ):
            return
        self._sample_request = spec
        version, font, palette = spec
        fonts = tuple(
            SystemFont(item["name"], Path(item["path"])) for item in self.options.fonts
        )
        job = Job(
            lambda *_: self._mask_preview.render(
                version, mask.read_bytes, Path(font) if font else None, fonts, palette
            )
        )
        self._mask_preview_job = job
        job.signals.finished.connect(self._mask_preview_finished)
        self.pool.start(job)

    @Slot(object, object)
    def _mask_preview_finished(
        self, png: bytes | None, _error: Exception | None
    ) -> None:
        self._mask_preview_job = None
        if self.closing:
            self._complete_close()
            return
        spec = self._sample_spec()
        if spec is not None and spec == self._sample_request:
            self._sample_ready = spec if png else None
            self.images.frames.pop("mask-preview", None)
            if png:
                self.images.frames["mask-preview"] = QImage.fromData(png, "PNG")
                self._sample_version += 1
            self.cloudChanged.emit()
        else:
            self._schedule_mask_preview()

    @Slot()
    def load_resources(self) -> None:
        mask_version = self._mask_version
        saved = self._workspace.get("mask")
        self.resources = Job(
            lambda *_: (
                cached_system_fonts(self.preferences.profile, list_system_fonts),
                colormap_samples(list_colormaps()),
                mask_version,
                self._restore_mask(saved),
            )
        )
        self.resources.signals.finished.connect(self._resources_loaded)
        self.pool.start(self.resources)

    @Slot(object, object)
    def _resources_loaded(self, result, error) -> None:
        self.resources = None
        if self.closing:
            self._complete_close()
        elif result is not None:
            fonts, colormaps, mask_version, mask = result
            self.options.load_resources(fonts, colormaps)
            self._sample_request = None
            if mask is not None and mask_version == self._mask_version:
                self.options.mask = mask
                if isinstance(mask.source, bytes):
                    self.images.frames["mask"] = QImage.fromData(mask.source, "PNG")
            self.cloudChanged.emit()
        else:
            self._error(f"无法读取系统字体，可选择字体文件。{error}")

    @staticmethod
    def _restore_mask(saved: object) -> MaskImage | None:
        if not isinstance(saved, dict):
            return None
        try:
            if saved["kind"] == "file":
                return MaskImage.from_file(Path(saved["path"]))
            settings = {
                **saved["settings"],
                "font_path": Path(saved["settings"]["font_path"]),
            }
            image = generate_text_mask(**settings)
            return MaskImage(
                "文字蒙版", image.width, image.height, image.png, image.glyphs
            )
        except (OSError, ValueError) as error:
            logger.warning("Cannot restore the last mask: %s", error)
            return None

    def _remember(self, **changes: object) -> None:
        try:
            self.workspace_store.save(changes)
            self._workspace.update(changes)
        except (OSError, ValueError) as error:
            self._error(f"无法保存工作区设置：{error}")

    def _error(self, message: str) -> None:
        self.error = message
        self.changed.emit()

    @Slot()
    def dismissError(self) -> None:
        self._error("")

    def _start[T](
        self,
        kind: str,
        status: str,
        action: Callable[[Event, AnalysisProgressCallback], T],
        done: Callable[[T], None],
    ) -> None:
        if self.job or self.closing:
            return
        self.error = ""
        self.job_kind, self.status, self.completed = kind, status, done
        self.job = Job(action)
        self.job.signals.progress.connect(
            self._analysis_progress, Qt.ConnectionType.QueuedConnection
        )
        self.job.signals.finished.connect(
            self._finish, Qt.ConnectionType.QueuedConnection
        )
        self.changed.emit()
        self.pool.start(self.job)

    @Slot(int, int)
    def _analysis_progress(self, completed: int, total: int) -> None:
        if self.job is None or self.job.cancelled.is_set():
            return
        self.analysis_progress = completed / total
        if completed == total:
            self.status = "分词完成，正在整理结果…"
        else:
            percent = completed * 100 // total
            self.status = f"正在分词 · 已处理 {completed:,} / {total:,} 句 · {percent}%"
        self.changed.emit()

    @Slot(object, object)
    def _finish(self, result: object, error: Exception | None) -> None:
        assert self.job is not None and self.completed is not None
        cancelled = self.job.cancelled.is_set() or isinstance(error, CancelledError)
        done = self.completed
        self.job = self.completed = None
        self.job_kind = ""
        self.analysis_progress = -1.0
        if self.closing:
            self._complete_close()
            return
        try:
            if cancelled:
                self.status = "已取消，已完成的结果仍保留。"
            elif error:
                self._post_status()
                self.error = str(error)
            else:
                done(result)
        except (OSError, ValueError) as failure:
            self.error = str(failure)
            self._post_status()
        self.changed.emit()
        QTimer.singleShot(0, self._maybe_annual)

    @Slot()
    def cancel(self) -> None:
        if self.job is not None:
            self.job.cancelled.set()
            self.analysis_progress = -1.0
            self.status = "正在取消，等待当前操作结束…"
            self.changed.emit()

    @Slot("QVariantList", result=bool)
    def dropPosts(self, urls: list[QUrl]) -> bool:
        if self.job or self.in_settings or self.closing:
            return False
        if (
            len(urls) != 1
            or not urls[0].isLocalFile()
            or Path(urls[0].toLocalFile()).suffix.lower() not in {".jsonl", ".ndjson"}
        ):
            self._error("请拖入一个本地 JSONL 或 NDJSON 博文文件。")
            return False
        self.openPosts(urls[0])
        return True

    @Slot(QUrl)
    def openPosts(self, url: QUrl) -> None:
        if not url.isLocalFile():
            return
        path = Path(url.toLocalFile())

        def loaded(data: tuple[tuple[BlogPost, ...], int]) -> None:
            self.posts, size = data
            self.document_path = str(path)
            self.filename, self.file_hint = path.name, f"{path} · {size:,} 字节"
            first, last = self.posts[-1].day, self.posts[0].day
            remembered = self._workspace.get("analysis_range")
            if isinstance(remembered, dict) and any(
                remembered["from"] <= p.day.isoformat() <= remembered["to"]
                for p in self.posts
            ):
                self.start, self.end = remembered["from"], remembered["to"]
            else:
                self.start, self.end = str(first), str(last)
            self.details.set_result(None, ())
            self.analysis_period = None
            self._set_output(None)
            self.years = sorted({f"{p.day.year:04d}" for p in self.posts}, reverse=True)
            remembered_year = self._workspace.get("review_year")
            self.annual_results.clear()
            self._load_review_year(
                int(remembered_year)
                if remembered_year in self.years
                else int(self.years[0])
            )
            self._filter_posts()
            self.detail_index = 1
            self.termPageChanged.emit()
            self.termChanged.emit()
            self.status = "文件已读取"

        self._start(
            "import",
            "正在读取博文…",
            lambda *_: (read_posts(path), path.stat().st_size),
            loaded,
        )

    @Slot(str, str)
    def setDates(self, start: str, end: str) -> None:
        if self.job is None and (start, end) != (self.start, self.end):
            self.start, self.end = start.strip(), end.strip()
            self._filter_posts()
            self._remember_range()

    @Slot(str)
    def setAnalysisYear(self, year: str) -> None:
        if (self.job is None or self.job_kind == "annual") and year in self.years:
            self.start, self.end = f"{year}-01-01", f"{year}-12-31"
            self._filter_posts()
            self._remember_range()

    @Slot()
    def showAllYears(self) -> None:
        if self.posts and not self.job:
            self.start = str(self.posts[-1].day)
            self.end = str(self.posts[0].day)
            self._filter_posts()
            self._remember_range()

    @Slot(str)
    def setReviewYear(self, year: str) -> None:
        if self.job is None and year in self.years and int(year) != self.year:
            self._load_review_year(int(year))
            self.changed.emit()
            self._remember(review_year=year)
            self._maybe_annual()

    def _load_review_year(self, year: int) -> None:
        self.year = year
        self.year_posts = tuple(p for p in self.posts if p.day.year == year)
        self.summary = Summary(self.year_posts)
        self._calendar = calendar(year, self.summary)
        self.calendarChanged.emit()
        self._set_annual(self.annual_results.get(year))

    def _filter_posts(self) -> None:
        self.period = None
        self.selection = None
        self.visible = ()
        try:
            start, end = date.fromisoformat(self.start), date.fromisoformat(self.end)
            if start <= end:
                self.period = AnalysisRange(start, end)
                self.visible = tuple(p for p in self.posts if start <= p.day <= end)
        except ValueError:
            pass
        self._period_changed()

    def _period_changed(self) -> None:
        self.closeReader()
        self.details.posts.replace(self.visible)
        if self.job is None:
            self._post_status()
        self.postPageChanged.emit()
        self.changed.emit()
        self.cloudChanged.emit()

    def _remember_range(self) -> None:
        if self.period:
            selected = {
                "from": self.period.start.isoformat(),
                "to": self.period.end.isoformat(),
            }
            if selected != self._workspace.get("analysis_range"):
                self._remember(analysis_range=selected)

    def _post_status(self) -> None:
        self.status = f"{len(self.details.posts.rows):,} 篇博文" if self.posts else ""

    @Slot()
    def clearSelection(self) -> None:
        if self.selection:
            self.setAnalysisYear(f"{self.selection.period.start.year:04d}")

    @Slot(str, str)
    def selectPeriod(self, kind: str, key: str) -> None:
        if self.job and self.job_kind != "annual":
            return
        selection = self.summary.select_period(self.year, kind, key)
        if selection is None:
            return
        self.detail_index = 1
        if self.selection and selection.period == self.period:
            self.setAnalysisYear(f"{self.year:04d}")
            return
        self.selection = selection
        self.period = selection.period
        self.start, self.end = str(self.period.start), str(self.period.end)
        self.visible = selection.posts
        self._period_changed()
        self._remember_range()

    @Slot(int)
    def setDetailTab(self, index: int) -> None:
        self.detail_index = index
        self.changed.emit()

    @Slot(int)
    def setResultTab(self, index: int) -> None:
        if index != self.result_index:
            self.closeReader()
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
        result = self.details.analysis
        if not result or not self._fresh():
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
            if self.keyword:
                self.keyword = None
                self.annualChanged.emit()
            self.readerChanged.emit()

    @Slot(str)
    def copy(self, text: str) -> None:
        QGuiApplication.clipboard().setText(text)

    @Slot()
    def analyze(self) -> None:
        if self.visible and not self.job:
            self.closeReader()
            self._remember_range()
            self._analyze(self.visible, annual=False)

    def _maybe_annual(self) -> None:
        if (
            self.result_index == 1
            and not self.in_settings
            and not self.annual_attempted
        ):
            self.analyzeYear()

    @Slot()
    def analyzeYear(self) -> None:
        if self.year_posts and not self.job and not self.closing:
            self.annual_attempted = True
            self._analyze(self.year_posts, annual=True)

    def _analyze(self, posts: tuple[BlogPost, ...], *, annual: bool) -> None:
        try:
            config = self.preferences.analysis()
        except (OSError, ValueError) as error:
            self._error(str(error))
            return
        entries = tuple(p.post for p in posts)
        period = self.period

        def done(result: AnalysisResult) -> None:
            if annual:
                self.annual_results[self.year] = result
                self._set_annual(result)
                self._post_status()
            else:
                self.details.set_result(result, posts)
                self.analysis_period = period
                self._read_word_lists()
                self.detail_index = 0
                self._set_output(None)
                self.termPageChanged.emit()
                self.termChanged.emit()
                self.status = f"分析完成 · {len(result.terms):,} 个词"

        self._start(
            "annual" if annual else "analyze",
            "正在整理年度关键词…" if annual else "正在准备分词…",
            lambda cancelled, on_progress: self.backend.analyze(
                config, entries, cancelled, on_progress=on_progress
            ),
            done,
        )

    def _set_annual(self, result: AnalysisResult | None) -> None:
        if self.keyword:
            self.closeReader()
        self.annual_result = result
        self.keyword = None
        self.annual_attempted = result is not None
        self.keywords = keyword_layout(result.terms[:24] if result else ())
        self.annualChanged.emit()

    @Slot(str)
    def selectKeyword(self, text: str) -> None:
        terms = self.annual_result.terms[:24] if self.annual_result else ()
        term = next((term for term in terms if term.text == text), None)
        if not term or self.keyword == term:
            self.closeReader()
            return
        self.keyword = term
        self._read_posts(term, self.year_posts)
        self.annualChanged.emit()

    @Slot(str, "QVariant")
    def setCloud(self, key: str, value: object) -> None:
        if (
            key in ("font", "colormap", "width", "height", "words", "scale")
            and self.job is None
        ):
            if key in ("width", "height", "words"):
                value = int(value)
            elif key == "scale":
                value = float(value)
            setattr(self.options, key, value)
            self._remember(cloud=self.options.remembered())
            self.cloudChanged.emit()

    @Slot(str)
    def setCloudZoom(self, zoom: str) -> None:
        if zoom != self._cloud_zoom:
            self._cloud_zoom = zoom
            self._remember(cloud_zoom=zoom)
            self.cloudChanged.emit()

    @Slot(QUrl)
    def chooseFont(self, url: QUrl) -> None:
        if url.isLocalFile():
            path = Path(url.toLocalFile())
            self.options.add_font(path.stem, path)
            self.options.font = str(path)
            self._remember(cloud=self.options.remembered())
            self.cloudChanged.emit()

    @Slot(QUrl)
    def chooseMask(self, url: QUrl) -> None:
        if url.isLocalFile():
            try:
                self.options.set_mask(Path(url.toLocalFile()))
            except ValueError as error:
                self._error(str(error))
            else:
                self._mask_version += 1
                self._remember(mask={"kind": "file", "path": url.toLocalFile()})
                self.images.frames.pop("mask", None)
                self.cloudChanged.emit()

    @Slot()
    def removeMask(self) -> None:
        self.options.mask = None
        self._mask_version += 1
        self._remember(mask=None)
        self.images.frames.pop("mask", None)
        self.cloudChanged.emit()

    @Property("QVariantMap", notify=textMaskChanged)
    def textMask(self) -> dict:
        mask = self._text_mask
        return dict(
            image=f"image://wordkeep/text-mask/{self._text_mask_version}"
            if mask
            else "",
            fontSize=mask.font_size if mask else 0,
            maxFontSize=mask.max_font_size if mask else 0,
            error=self._text_mask_error,
        )

    @Slot()
    def clearTextMaskPreview(self) -> None:
        if self._text_mask is not None or self._text_mask_error:
            self._text_mask = None
            self._text_mask_recipe = None
            self._text_mask_error = ""
            self.images.frames.pop("text-mask", None)
            self.textMaskChanged.emit()

    @Slot(result="QVariantMap")
    def textMaskDefaults(self) -> dict:
        width, height = self.options.canvas()
        saved = self._workspace.get("text_mask")
        defaults = dict(
            text="",
            font_path=self.options.font,
            width=width,
            height=height,
            font_size=None,
            bold=False,
            italic=False,
        )
        return {**defaults, **saved} if isinstance(saved, dict) else defaults

    @Slot(str, str, int, int, int, bool, bool)
    def rememberTextMask(
        self,
        text: str,
        font_path: str,
        width: int,
        height: int,
        font_size: int,
        bold: bool = False,
        italic: bool = False,
    ) -> None:
        settings = dict(
            text=text,
            font_path=font_path,
            width=width,
            height=height,
            font_size=font_size or None,
            bold=bold,
            italic=italic,
        )
        if settings != self._workspace.get("text_mask"):
            self._remember(text_mask=settings)

    @Slot(str, str, int, int, int, bool, bool)
    def previewTextMask(
        self,
        text: str,
        font_path: str,
        width: int,
        height: int,
        font_size: int,
        bold: bool = False,
        italic: bool = False,
    ) -> None:
        if self.job or self.closing:
            return
        self.clearTextMaskPreview()
        self.rememberTextMask(text, font_path, width, height, font_size, bold, italic)

        def render(
            _: Event, _progress: AnalysisProgressCallback
        ) -> TextMaskResult | str:
            try:
                return generate_text_mask(
                    text,
                    Path(font_path),
                    width,
                    height,
                    font_size=font_size or None,
                    bold=bold,
                    italic=italic,
                )
            except (OSError, ValueError) as error:
                return str(error)

        def done(result: TextMaskResult | str) -> None:
            if isinstance(result, str):
                self._text_mask_error = result
                self._post_status()
            else:
                self._text_mask = result
                self._text_mask_recipe = dict(
                    text=text,
                    font_path=font_path,
                    width=width,
                    height=height,
                    font_size=result.font_size if font_size else None,
                    bold=bold,
                    italic=italic,
                )
                if self._text_mask_recipe != self._workspace.get("text_mask"):
                    self._remember(text_mask=self._text_mask_recipe)
                self._text_mask_version += 1
                self.images.frames["text-mask"] = QImage.fromData(result.png, "PNG")
                self.status = "文字蒙版已预览"
            self.textMaskChanged.emit()

        self._start("text-mask", "正在生成文字蒙版预览…", render, done)

    @Slot(result=bool)
    def applyTextMask(self) -> bool:
        preview = self._text_mask
        recipe = self._text_mask_recipe
        if preview is None or recipe is None or self.job or self.closing:
            return False
        self.options.mask = MaskImage(
            "文字蒙版", preview.width, preview.height, preview.png, preview.glyphs
        )
        self._mask_version += 1
        self._remember(mask={"kind": "text", "settings": recipe})
        self.images.frames["mask"] = self.images.frames["text-mask"]
        self.clearTextMaskPreview()
        self.status = "文字蒙版已应用"
        self.cloudChanged.emit()
        self.changed.emit()
        return True

    @Slot()
    def generate(self) -> None:
        result = self.details.analysis
        if self.job or not self._fresh() or not result or not result.terms:
            return
        try:
            config = self.options.config()
        except ValueError as error:
            self._error(str(error))
            return
        mask = self.options.mask
        frequencies = result.frequencies

        def render(_: Event, _on_progress: AnalysisProgressCallback) -> WordCloudResult:
            return generate_wordcloud(
                frequencies, config, mask=mask.read_bytes() if mask else None
            )

        def done(output: WordCloudResult) -> None:
            self.output_spec = (config, mask)
            self._set_output(output)
            self.status = "词云已生成"

        self._start("generate", "正在生成词云…", render, done)

    def _set_output(self, output: WordCloudResult | None) -> None:
        self.output = output
        self.image_version += 1
        if output is None:
            self.output_spec = None
            self.images.frames.pop("cloud", None)
        else:
            self.images.frames["cloud"] = QImage.fromData(output.png, "PNG")
        self.cloudChanged.emit()

    @Slot()
    def openShare(self) -> None:
        terms = self.annual_result.terms if self.annual_result else ()
        self.share_term = self.keyword or (terms[0] if terms else None)
        self.renderShare(False)

    @Slot(bool)
    def renderShare(self, include: bool) -> None:
        self.share_error = self.share_url = ""
        self.images.frames.pop("share", None)
        try:
            self.images.frames["share"] = render_card(
                self.year, self.summary, self.share_term if include else None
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
        if share:
            data = self.images.frames.get("share")
        else:
            data = self.output.png if self.output and self._cloud_fresh() else None
        if data is None:
            return False
        path = Path(url.toLocalFile())
        if path.suffix.lower() != ".png":
            path = path.with_name(path.name + ".png")
        try:
            self._save_export(path, data)
        except OSError as error:
            message = f"无法导出 PNG：{error}"
            if share:
                self.share_error = message
                self.shareChanged.emit()
            else:
                self._error(message)
            return False
        self.status = f"已保存 · {path.name}"
        self.changed.emit()
        return True

    @Slot(QUrl)
    def exportGlyphZip(self, url: QUrl) -> None:
        output, spec = self.output, self.output_spec
        if (
            not url.isLocalFile()
            or output is None
            or spec is None
            or not self._cloud_fresh()
        ):
            return
        config, mask = spec
        if not mask or not mask.glyphs:
            return
        path = Path(url.toLocalFile())
        if path.suffix.lower() != ".zip":
            path = path.with_name(path.name + ".zip")

        def pack(_: Event, _progress: AnalysisProgressCallback) -> bytes:
            return export_glyph_zip(output.png, mask.glyphs, config.scale)

        def done(data: bytes) -> None:
            self._save_export(path, data)
            self.status = f"已保存 · {path.name}"

        self._start("export", "正在按字导出 ZIP…", pack, done)

    @staticmethod
    def _save_export(path: Path, data: bytes | QImage) -> None:
        file = QSaveFile(str(path))
        if not file.open(QSaveFile.OpenModeFlag.WriteOnly):
            raise OSError(file.errorString())
        written = (
            data.save(file, "PNG")
            if isinstance(data, QImage)
            else file.write(data) == len(data)
        )
        if not written:
            file.cancelWriting()
            raise OSError(file.errorString())
        if not file.commit():
            raise OSError(file.errorString())

    @Slot(bool, result=QUrl)
    def pngDestination(self, share: bool) -> QUrl:
        directory = QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.DocumentsLocation
        )
        filename = f"Wordkeep-{self.year}.png" if share else "Wordkeep.png"
        return QUrl.fromLocalFile(str(Path(directory) / filename))

    @Slot(result=QUrl)
    def glyphZipDestination(self) -> QUrl:
        return QUrl.fromLocalFile(
            str(
                Path(self.pngDestination(False).toLocalFile()).with_name(
                    "Wordkeep-按字.zip"
                )
            )
        )

    def _read_word_lists(self) -> None:
        for name in ("dictionary", "stopwords"):
            try:
                self.word_sets[name] = load_word_list(self.preferences.word_path(name))
            except OSError, ValueError:
                self.word_sets[name] = frozenset()

    @Slot(int, str)
    def openSettings(self, section: int, word: str) -> None:
        if self.job is None:
            self.in_settings = True
            self._settings.open(section, word)
            self.changed.emit()

    def _leave_settings(self) -> None:
        self.in_settings = False
        self.changed.emit()
        self._maybe_annual()

    def _settings_saved(self) -> None:
        self.closeReader()
        self.analysis_period = None
        self._read_word_lists()
        self.annual_results.clear()
        self._set_annual(None)
        self.status = "设置已保存"
        self.changed.emit()
        self.termChanged.emit()
        self.cloudChanged.emit()

    def _reset_splits(self) -> None:
        self.resetSplits.emit()

    def _clear_cache(self) -> None:
        self.backend.clear_cache()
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
            self._error(str(error))
            return {}

    @Slot(str, "QVariant")
    def saveSplit(self, name: str, ratio: float | None) -> None:
        try:
            self.preferences.set_split(name, ratio)
        except (OSError, ValueError) as error:
            self._error(str(error))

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
            not self.closing
            and self.in_settings
            and self._settings.draft != self._settings.saved
        ):
            self._settings.navigate(-2)
            return False
        self.closing = True
        if self.job is not None:
            self.cancel()
        if self.resources is not None:
            self.resources.cancelled.set()
        if self._mask_preview_job is not None:
            self._mask_preview_job.cancelled.set()
        return (
            self.job is None
            and self.resources is None
            and self._mask_preview_job is None
        )

    def _quit_after_settings(self) -> None:
        if self.requestClose():
            self.closeReady.emit()

    def _complete_close(self) -> None:
        if (
            self.job is None
            and self.resources is None
            and self._mask_preview_job is None
        ):
            QTimer.singleShot(0, self, self.closeReady.emit)

    def shutdown(self) -> None:
        self.pool.waitForDone()
        self.backend.clear_cache()
