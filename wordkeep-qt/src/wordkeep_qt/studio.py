"""Word cloud layout, mask previews, rendering and per-glyph exports."""

import logging
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from threading import Event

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
from .tasks import Job, TaskRunner

logger = logging.getLogger(__name__)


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
    ) -> None:
        super().__init__(jobs)
        self.jobs = jobs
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
        self._text_request = 0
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
        return self.output.png if self.output and self._cloud_fresh() else None

    def _cloud_fresh(self) -> bool:
        return (
            self.output_spec is not None
            and self._current_analysis() is not None
            and bool(self.options.font)
            and self.output_spec == (self.options.config(), self.options.mask)
        )

    @Property(dict, notify=cloudChanged)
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
            previous=self.previous_image,
            recoloring=self.jobs.job_kind == "recolor",
            stale=bool(output) and not fresh,
            ready=has_terms and bool(options.font),
            exportable=fresh,
            hint=(
                "请选择系统字体或导入字体文件。"
                if has_terms and not options.font
                else ""
            ),
        )

    @property
    def previous_image(self) -> str:
        if self.output is not None and not self._cloud_fresh():
            return f"image://wordkeep/cloud/{self.image_version}"
        if self.output is None and "previous" in self.images.frames:
            return f"image://wordkeep/previous/{self.previous_version}"
        return ""

    def _sample_spec(self) -> tuple[int, str, str] | None:
        if self.options.mask is None or self._preview_output() is not None:
            return None
        return self._mask_version, self.options.font, self.options.colormap

    def _preview_output(self) -> WordCloudResult | None:
        if (
            self.output is not None
            and self.options.mask is not None
            and not self._cloud_fresh()
            and self.jobs.job_kind != "recolor"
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
            lambda *_: self._mask_preview.render(
                version, mask.read_bytes, Path(font) if font else None, fonts, palette
            )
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
        spec = self._sample_spec()
        if spec is not None and spec == self._sample_request:
            self._sample_ready = spec if png else None
            self.images.frames.pop("mask-preview", None)
            if png:
                self.images.frames["mask-preview"] = QImage.fromData(png)
                self._sample_version += 1
            self.cloudChanged.emit()
        else:
            self._schedule_mask_preview()

    def project_settings(self) -> dict:
        mask = self.options.mask
        settings: dict = dict(cloud=self.options.remembered(), mask=None)
        if mask and mask.is_text:
            settings["mask"] = self._workspace["mask"]
            settings["text_mask"] = settings["mask"]["settings"]
        elif mask:
            settings["mask"] = dict(kind="file")
        return settings

    def restore(self, mask: MaskImage | None, output: WordCloudResult | None) -> None:
        previous = self.options
        options = CloudOptions()
        if "cloud" in self._workspace:
            options.restore(self._workspace["cloud"])
        original_font = options.font
        if previous.colormaps.get("ocean"):
            fonts = tuple(
                SystemFont(f["name"], Path(f["path"])) for f in previous.fonts
            )
            options.load_resources(fonts, previous.colormaps)
        self.options = options
        self._mask_version += 1
        self.options.mask = mask
        self.images.frames.pop("mask", None)
        if mask and mask.is_text:
            self.images.frames["mask"] = QImage.fromData(mask.read_bytes())
        self._cloud_zoom = self._workspace.get("cloud_zoom", "fit")
        self.output_spec = (
            (options.config(), mask) if output and original_font else None
        )
        self.set_output(output)

    @Slot()
    def load_resources(self) -> None:
        mask_version = self._mask_version
        saved = self._workspace.get("mask")
        self.resources = Job(
            lambda *_: (
                cached_system_fonts(self.profile, list_system_fonts),
                colormap_samples(list_colormaps()),
                mask_version,
                self.restore_mask(saved),
            )
        )
        self.resources.signals.finished.connect(self._resources_loaded)
        self.jobs.pool.start(self.resources)

    @Slot(object, object)
    def _resources_loaded(self, result, error) -> None:
        self.resources = None
        if self.jobs.closing:
            self.stopped.emit()
        elif result is not None:
            fonts, colormaps, mask_version, mask = result
            self.options.load_resources(fonts, colormaps)
            self._sample_request = None
            if mask is not None and mask_version == self._mask_version:
                self.options.mask = mask
                if isinstance(mask.source, bytes):
                    self.images.frames["mask"] = QImage.fromData(mask.source)
            self.cloudChanged.emit()
        else:
            self.jobs.report_error(f"无法读取系统字体，可选择字体文件。{error}")

    @staticmethod
    def restore_mask(saved: object) -> MaskImage | None:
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

    @Slot(str, "QVariant")
    def setCloud(self, key: str, value: str | int | float) -> None:
        if (
            key in ("font", "colormap", "width", "height", "words", "scale")
            and self.jobs.job is None
        ):
            if key in ("width", "height", "words"):
                value = int(value)
            elif key == "scale":
                value = float(value)
            if getattr(self.options, key) == value:
                return
            setattr(self.options, key, value)
            self._remember(cloud=self.options.remembered())
            if key == "colormap":
                self._recolor()
            self.cloudChanged.emit()

    def _recolor(self) -> None:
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

        def done(result: WordCloudResult) -> None:
            self.output_spec = (config, mask)
            self.set_output(result)
            self.jobs.status = "已换色 · 保留原布局"

        self.jobs.start(
            "recolor",
            "正在保持布局换色…",
            lambda *_: recolor_wordcloud(
                output.layout, config, mask=mask.read_bytes() if mask else None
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
                self.jobs.report_error(str(error))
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
                self.jobs.restoreStatus.emit()
                return
            if isinstance(result, str):
                self._text_mask_error = result
                self.jobs.restoreStatus.emit()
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
                self.jobs.status = "文字蒙版已预览"
            self.textMaskChanged.emit()

        self.jobs.start("text-mask", "正在生成文字蒙版预览…", render, done)

    @Slot(result=bool)
    def applyTextMask(self) -> bool:
        preview = self._text_mask
        recipe = self._text_mask_recipe
        if preview is None or recipe is None or self.jobs.job or self.jobs.closing:
            return False
        self.options.mask = MaskImage(
            "文字蒙版", preview.width, preview.height, preview.png, preview.glyphs
        )
        self._mask_version += 1
        self._remember(mask={"kind": "text", "settings": recipe})
        self.images.frames["mask"] = self.images.frames["text-mask"]
        self.clearTextMaskPreview()
        self.jobs.status = "文字蒙版已应用"
        self.cloudChanged.emit()
        self.jobs.changed.emit()
        return True

    @Slot()
    def generate(self) -> None:
        result = self._current_analysis()
        if self.jobs.job or not result or not result.terms:
            return
        try:
            config = self.options.config()
        except ValueError as error:
            self.jobs.report_error(str(error))
            return
        mask = self.options.mask
        frequencies = result.frequencies

        def render(_: Event, _on_progress: AnalysisProgressCallback) -> WordCloudResult:
            return generate_wordcloud(
                frequencies, config, mask=mask.read_bytes() if mask else None
            )

        def done(output: WordCloudResult) -> None:
            self.output_spec = (config, mask)
            self.set_output(output)
            self.jobs.status = "词云已生成"

        self.jobs.start("generate", "正在生成词云…", render, done)

    def set_output(
        self, output: WordCloudResult | None, *, keep_previous: bool = False
    ) -> None:
        if keep_previous and "cloud" in self.images.frames:
            self.previous_version += 1
            self.images.frames["previous"] = self.images.frames["cloud"]
        elif not keep_previous:
            self.images.frames.pop("previous", None)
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
            or not self._cloud_fresh()
        ):
            return
        config, mask = spec
        if not mask or not mask.glyphs:
            return
        path = export_path(url, ".zip")

        def pack(_: Event, _progress: AnalysisProgressCallback) -> bytes:
            return export_glyph_zip(output.png, mask.glyphs, config.scale)

        def done(data: bytes) -> None:
            save_export(path, data)
            self.jobs.status = f"已保存 · {path.name}"

        self.jobs.start("export", "正在按字导出 ZIP…", pack, done)
