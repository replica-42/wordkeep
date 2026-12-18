"""Word cloud layout, mask previews, rendering and per-glyph exports."""

import logging
from collections.abc import Callable
from dataclasses import replace
from math import isfinite
from pathlib import Path
from threading import Event
from typing import TYPE_CHECKING, NamedTuple

from PySide6.QtCore import Property, QObject, QUrl, Signal, Slot
from PySide6.QtGui import QImage
from wordkeep_backend import (
    AnalysisResult,
    SystemFont,
    TextMaskResult,
    WordCloudConfig,
    WordCloudResult,
    export_glyph_zip,
    generate_text_mask,
    generate_wordcloud,
    list_colormaps,
    list_system_fonts,
    recolor_wordcloud,
)
from wordkeep_backend.core.analysis import AnalysisProgressCallback
from wordkeep_backend.core.cloud import colormap_samples
from wordkeep_backend.core.font_catalog import cached_system_fonts
from wordkeep_backend.core.mask_preview import MaskCloudPreview

from .cloud import CloudOptions, MaskImage
from .exports import Images, destination, export_path, save_export
from .operations import Operation, Reason
from .tasks import Job, TaskRunner

if TYPE_CHECKING:
    from .api import WorkbenchAPI

logger = logging.getLogger(__name__)


class OutputStatus(NamedTuple):
    exportable: bool
    hint: str = ""


class CloudStudio(QObject):
    cloudChanged = Signal()
    textMaskChanged = Signal()
    stopped = Signal()

    def __init__(
        self,
        jobs: TaskRunner,
        images: Images,
        profile: Path,
        workspace: dict,
        remember: Callable,
        current_analysis: Callable[[], AnalysisResult | None],
        api: WorkbenchAPI,
    ) -> None:
        super().__init__(jobs)
        self.jobs = jobs
        self.api = api
        self.layout_revision = 0
        self.images = images
        self.profile = profile
        self._workspace = workspace
        self._remember = remember
        self._current_analysis = current_analysis
        self.resources: Job | None = None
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
        self.output: WordCloudResult | None = None
        self.output_spec: tuple[WordCloudConfig, MaskImage | None] | None = None
        self.image_version = 0
        self.previous_version = 0
        self.source_count = 0
        self._text_request = 0
        self._mask_version = 0
        # The first QML frame precedes the asynchronous resource load.
        self._restoring_mask = self._workspace.get("mask") is not None
        self._mask_preview = MaskCloudPreview()
        self._mask_preview_job: Job | None = None
        self._sample_request: tuple[int, str, str] | None = None
        self._sample_ready: tuple[int, str, str] | None = None
        self._sample_version = 0
        self._text_mask: TextMaskResult | None = None
        self._text_mask_recipe: dict | None = None
        self._text_mask_version = 0
        self._text_mask_error = ""
        self.cloudChanged.connect(self._schedule_mask_preview)

    @property
    def idle(self) -> bool:
        return self.resources is None and self._mask_preview_job is None

    def stop(self) -> None:
        for job in (self.resources, self._mask_preview_job):
            if job:
                job.cancelled.set()

    @property
    def export_png(self) -> bytes | None:
        return (
            self.output.png if self.output and self.output_status.exportable else None
        )

    @property
    def output_status(self) -> OutputStatus:
        """A stale analysis has its own prompt and must be resolved before layout."""
        if (
            self.output is None
            or self.output_spec is None
            or self._current_analysis() is None
            or not self.options.font
        ):
            return OutputStatus(False)
        previous, mask = self.output_spec
        current = self.options.config()
        if mask == self.options.mask:
            if current == previous:
                return OutputStatus(True)
            if current == replace(previous, scale=current.scale):
                return OutputStatus(
                    False, f"导出倍率已改为 {current.scale:g} 倍，请重新生成词云。"
                )
        return OutputStatus(False, "排版已更改，请重新生成词云。")

    def _layout_changed(self, *, recolor: bool = False) -> Operation | None:
        self.layout_revision += 1
        operation = self._recolor() if recolor else None
        self.jobs.clear_notice()
        self.cloudChanged.emit()
        return operation

    @Property(dict, notify=cloudChanged)
    def cloud(self) -> dict:
        options = self.options
        status = self.output_status
        sample = self._sample_spec(status)
        output = None if sample else self.output
        mask = options.mask
        mask_image = f"image://wordkeep/mask/{self._mask_version}" if mask else ""
        has_sample = bool(
            sample and self._sample_ready and sample[:2] == self._sample_ready[:2]
        )
        width, height = options.canvas()
        target = int(width * options.scale), int(height * options.scale)
        preview_size = (output.width, output.height) if output else None
        result = self._current_analysis()
        has_terms = bool(result and result.terms)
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
            maskPreviewPending=(self._restoring_mask and self._mask_version == 0)
            or bool(
                sample
                and not has_sample
                and (
                    self._mask_preview_job is not None or sample != self._sample_request
                )
            ),
            target=f"输出 {target[0]} × {target[1]} px"
            if target not in ((width, height), preview_size)
            else "",
            image=f"image://wordkeep/cloud/{self.image_version}" if output else "",
            imageWidth=output.width if output else 0,
            imageHeight=output.height if output else 0,
            wordCount=len(output.rendered_words) if output else 0,
            hasOutput=self.output is not None,
            previous=self._previous_image(status),
            sourceCount=self.source_count,
            recoloring=self.jobs.job_kind == "recolor",
            stale=bool(output) and not status.exportable,
            ready=has_terms and bool(options.font),
            exportable=status.exportable,
            hint=(
                "请选择系统字体或导入字体文件。"
                if has_terms and not options.font
                else ""
            ),
        )

    def _previous_image(self, status: OutputStatus) -> str:
        if self.output is not None and not status.exportable:
            return f"image://wordkeep/cloud/{self.image_version}"
        if self.output is None and "previous" in self.images.frames:
            return f"image://wordkeep/previous/{self.previous_version}"
        return ""

    def _sample_spec(self, status: OutputStatus) -> tuple[int, str, str] | None:
        if self.options.mask is None:
            return None
        if self.output is not None and (
            status.exportable or self.jobs.job_kind == "recolor"
        ):
            return None
        return self._mask_version, self.options.font, self.options.colormap

    @Slot()
    def _schedule_mask_preview(self) -> None:
        mask, spec = self.options.mask, self._sample_spec(self.output_status)
        if spec is None or mask is None:
            self._sample_request = self._sample_ready = None
            self.images.frames.pop("mask-preview", None)
            return
        if (
            self.jobs.closing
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
            "mask-preview",
            lambda *_: self._mask_preview.render(
                version, mask.data, Path(font) if font else None, fonts, palette
            ),
        )
        self._mask_preview_job = job
        job.signals.finished.connect(self._mask_preview_finished)
        self.jobs.pool.start(job)

    @Slot(object, object)
    def _mask_preview_finished(
        self, png: bytes | None, _error: Exception | None
    ) -> None:
        self._mask_preview_job = None
        if self.jobs.closing:
            self.stopped.emit()
            return
        spec = self._sample_spec(self.output_status)
        if spec is not None and spec == self._sample_request:
            self._sample_ready = spec if png else None
            self.images.frames.pop("mask-preview", None)
            if png:
                self.images.frames["mask-preview"] = QImage.fromData(png)
                self._sample_version += 1
            self.cloudChanged.emit()
        else:
            self._schedule_mask_preview()

    @Slot()
    def load_resources(self) -> None:
        mask_version = self._mask_version
        saved = self._workspace.get("mask")
        self.resources = Job(
            "load-resources",
            lambda *_: (
                cached_system_fonts(self.profile, list_system_fonts),
                colormap_samples(list_colormaps()),
                mask_version,
                self._restore_text_mask(saved),
            ),
        )
        self.resources.signals.finished.connect(self._resources_loaded)
        self.jobs.pool.start(self.resources)

    @Slot(object, object)
    def _resources_loaded(self, result, error) -> None:
        self.resources = None
        self._restoring_mask = False
        if self.jobs.closing:
            self.stopped.emit()
            return
        if result is not None:
            fonts, colormaps, mask_version, mask = result
            old = self.options.remembered()
            self.options.load_resources(fonts, colormaps)
            self._sample_request = None
            restoring = mask is not None and mask_version == self._mask_version
            if restoring:
                self.options.mask = mask
                self.images.frames["mask"] = QImage.fromData(mask.data)
            if restoring or self.options.remembered() != old:
                self.layout_revision += 1
        else:
            self.jobs.report_error(f"无法读取系统字体，可选择字体文件。{error}")
        self.cloudChanged.emit()

    @staticmethod
    def _restore_text_mask(saved: object) -> MaskImage | None:
        if not isinstance(saved, dict):
            return None
        try:
            settings = {
                **saved["settings"],
                "font_path": Path(saved["settings"]["font_path"]),
            }
            return MaskImage.from_text(generate_text_mask(**settings))
        except (OSError, ValueError) as error:
            logger.warning("Cannot restore the last mask: %s", error)
            return None

    @Slot(str, "QVariant")
    def setCloud(self, key: str, value: str | int | float) -> None:
        self.api.set_layout(key, value)

    def update_option(self, key: str, value: str | int | float) -> Operation:
        try:
            if key in ("width", "height", "words"):
                value = int(value)
                if value <= 0:
                    raise ValueError
            elif key == "scale":
                value = float(value)
                if not isfinite(value) or value < 1:
                    raise ValueError
            elif key == "font":
                if not isinstance(value, str) or not Path(value).is_file():
                    raise ValueError
                path = Path(value).absolute()
                self.options.add_font(path.stem, path)
                value = str(path)
            elif key == "colormap":
                if (
                    value not in self.options.colormaps
                    and value not in list_colormaps()
                ):
                    raise ValueError
            else:
                raise ValueError
        except TypeError, ValueError, OverflowError:
            return Operation.blocked(Reason.INVALID_ARGUMENT)
        if getattr(self.options, key) == value:
            return Operation()
        setattr(self.options, key, value)
        self._remember(cloud=self.options.remembered())
        return self._layout_changed(recolor=key == "colormap") or Operation()

    def _recolor(self) -> Operation | None:
        output, spec = self.output, self.output_spec
        if not output or not output.layout or not spec or not self._current_analysis():
            return
        previous, mask = spec
        config = replace(previous, colormap=self.options.colormap)
        if (
            not self.options.font
            or config == previous
            or mask != self.options.mask
            or config != self.options.config()
        ):
            return

        revision = self.api.revision

        def done(result: WordCloudResult) -> Reason | None:
            if self.api.revision != revision:
                return Reason.REVISION_CHANGED
            self.output_spec = (config, mask)
            self.set_output(result)
            self.jobs.notify("已换色 · 保留原布局")

        return self.jobs.start(
            "recolor",
            "正在保持布局换色…",
            lambda *_: recolor_wordcloud(
                output.layout, config, mask=mask.data if mask else None
            ),
            done,
        )

    @Slot(str)
    def setCloudZoom(self, zoom: str) -> None:
        if zoom != self._cloud_zoom:
            self._cloud_zoom = zoom
            self._remember(cloud_zoom=zoom)
            self.cloudChanged.emit()

    @Slot(QUrl)
    def chooseFont(self, url: QUrl) -> None:
        if url.isLocalFile():
            self.api.set_layout("font", url.toLocalFile())

    @Slot(QUrl)
    def chooseMask(self, url: QUrl) -> None:
        if not url.isLocalFile():
            return
        path = Path(url.toLocalFile())
        try:
            data = path.read_bytes()
        except OSError as error:
            self.jobs.report_error(str(error))
            return
        image = QImage.fromData(data)
        if image.isNull() or max(image.width(), image.height()) > 65_535:
            self.jobs.report_error(
                "无法读取蒙版，请选择有效的 PNG、JPEG、BMP 或 WebP 图片。"
            )
            return
        self.options.mask = MaskImage(path.name, image.width(), image.height(), data)
        self.images.frames["mask"] = image
        self._mask_version += 1
        if self._workspace.get("mask") is not None:
            self._remember(mask=None)
        self._layout_changed()

    @Slot()
    def removeMask(self) -> None:
        self.options.mask = None
        self._mask_version += 1
        self._remember(mask=None)
        self.images.frames.pop("mask", None)
        self._layout_changed()

    @Property(dict, notify=textMaskChanged)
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
        self._text_request += 1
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
            text="拾言",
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
        if self.jobs.job or self.jobs.closing:
            return
        self.clearTextMaskPreview()
        request = self._text_request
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
            if request != self._text_request:
                return
            if isinstance(result, str):
                self._text_mask_error = result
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
                self.images.frames["text-mask"] = QImage.fromData(result.png)
            self.textMaskChanged.emit()

        self.jobs.start("text-mask", "正在生成文字蒙版预览…", render, done)

    @Slot(result=bool)
    def applyTextMask(self) -> bool:
        preview = self._text_mask
        recipe = self._text_mask_recipe
        if preview is None or recipe is None or self.jobs.job or self.jobs.closing:
            return False
        self.options.mask = MaskImage.from_text(preview)
        self._mask_version += 1
        self._remember(mask={"kind": "text", "settings": recipe})
        self.images.frames["mask"] = self.images.frames["text-mask"]
        self.clearTextMaskPreview()
        self._layout_changed()
        return True

    @Slot()
    def generate(self) -> None:
        # The same button becomes 换个布局 when the current cloud is ready.
        self.api.generate_cloud(force=True)

    def render(self) -> Operation:
        result = self._current_analysis()
        assert result and result.terms
        try:
            config = self.options.config()
        except ValueError as error:
            self.jobs.report_error(str(error))
            return Operation.failed(str(error))
        mask = self.options.mask
        frequencies = result.frequencies
        revision = self.api.revision

        def render(_: Event, _on_progress: AnalysisProgressCallback) -> WordCloudResult:
            return generate_wordcloud(
                frequencies, config, mask=mask.data if mask else None
            )

        def done(output: WordCloudResult) -> Reason | None:
            if self.api.revision != revision:
                return Reason.REVISION_CHANGED
            self.output_spec = (config, mask)
            self.source_count = result.post_count
            self.set_output(output)
            self.jobs.notify("词云已生成")

        return self.jobs.start("generate", "正在生成词云…", render, done)

    def set_output(
        self, output: WordCloudResult | None, *, keep_previous: bool = False
    ) -> None:
        if keep_previous and "cloud" in self.images.frames:
            self.previous_version += 1
            self.images.frames["previous"] = self.images.frames["cloud"]
        elif not keep_previous:
            self.images.frames.pop("previous", None)
            if output is None:
                self.source_count = 0
        self.output = output
        self.image_version += 1
        if output is None:
            self.output_spec = None
            self.images.frames.pop("cloud", None)
        else:
            self.images.frames["cloud"] = QImage.fromData(output.png)
        self.cloudChanged.emit()

    @Slot(result=QUrl)
    def glyphZipDestination(self) -> QUrl:
        return destination("Wordkeep-按字.zip")

    @Slot(QUrl)
    def exportGlyphZip(self, url: QUrl) -> None:
        output, spec = self.output, self.output_spec
        if (
            not url.isLocalFile()
            or output is None
            or spec is None
            or not self.output_status.exportable
        ):
            return
        config, mask = spec
        if not mask or not mask.glyphs:
            return
        path = export_path(Path(url.toLocalFile()), ".zip")

        def pack(_: Event, _progress: AnalysisProgressCallback) -> bytes:
            return export_glyph_zip(output.png, mask.glyphs, config.scale)

        def done(data: bytes) -> None:
            save_export(path, data)
            self.jobs.notify(f"已保存 · {path.name}")

        self.jobs.start("export", "正在按字导出 ZIP…", pack, done)
