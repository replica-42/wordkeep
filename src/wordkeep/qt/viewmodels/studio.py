"""词云排版控件、蒙版预览与导出对话框。"""

import logging
from pathlib import Path
from typing import Any

from PySide6.QtCore import Property, QObject, QUrl, Signal, Slot
from PySide6.QtGui import QImage

from wordkeep.application import Reason, Revision, Snapshot, Status, WorkbenchAPI
from wordkeep.application.cloud import (
    CloudResources,
    MaskLayoutCache,
    MaskLayoutKey,
    load_resources,
    preview_text_mask,
)
from wordkeep.domain.cloud import Mask, TextMaskSettings
from wordkeep.engines.cloud import MAX_SCALE, TextMaskResult
from wordkeep.infrastructure.system import SystemFont
from wordkeep.qt.adapters import Dispatcher, Images, Previews, destination

logger = logging.getLogger(__name__)


class CloudStudio(QObject):
    """将工作台排版与图片投影为预览控件所需的属性。"""

    cloudChanged = Signal()
    textMaskChanged = Signal()
    saved = Signal(str)
    failed = Signal(str)
    applying = Signal(bool)

    def __init__(
        self, api: WorkbenchAPI, images: Images, dispatcher: Dispatcher
    ) -> None:
        """使用主窗口的图像提供器与回调队列，创建本窗口的预览缓存。"""
        super().__init__()
        self.api = api
        self.images = images
        self.previews = Previews(dispatcher)
        self.fonts: tuple[SystemFont, ...] = ()
        self.palettes: dict[str, list[str]] = {"ocean": []}
        self._ready = False
        self._cache = MaskLayoutCache()
        self._revision: Revision | None = None
        self._png: Revision | None = None
        self._zip: Revision | None = None
        self._sample: tuple[MaskLayoutKey, str] | None = None
        self._paused = False
        self._urls: dict[str, str] = {}
        self._counter = 0
        self._mask: Mask | None = None
        self._draft: tuple[TextMaskSettings, TextMaskResult] | None = None
        self._error = ""
        self._rendering = False
        self.refresh()

    @property
    def idle(self) -> bool:
        """确认后台预览已交付或取消。"""
        return self.previews.idle

    def clear_cache(self) -> None:
        """撤销进行中的计算，保留已经显示的图片，下一次换色重新排版。"""
        self.previews.cancel("example")
        self.previews.cancel("paint")
        self._cache = MaskLayoutCache()
        self.cloudChanged.emit()

    def load_resources(self) -> None:
        """在后台枚举系统字体和调色盘。"""
        profile = self.api.preferences.profile
        self.previews.submit(
            "resources",
            lambda _: load_resources(profile),
            self._loaded,
            self._resources_failed,
        )

    def _resources_failed(self, message: str) -> None:
        """资源加载失败后结束等待，刷新现有画布并报告错误。"""
        self._ready = True
        self.refresh(force=True)
        self.failed.emit(message)

    def _loaded(self, result: CloudResources) -> None:
        """用字体和配色初始化工作台，排版未变时主动刷新预览。"""
        self.fonts, self.palettes = result
        self._ready = True
        before = self.api.revision
        self.api.initialize_layout(self.fonts, tuple(self.palettes))
        if before == self.api.revision:
            self.refresh(force=True)

    def _image(self, name: str, data: bytes | None) -> None:
        """替换预览图并用新地址触发 QML 刷新，空数据清除已有图像。"""
        if data:
            self._counter += 1
            self.images.frames[name] = QImage.fromData(data)
            self._urls[name] = f"image://wordkeep/{name}/{self._counter}"
        else:
            self.images.frames.pop(name, None)
            self._urls.pop(name, None)

    def refresh(self, state: Snapshot | None = None, *, force: bool = False) -> None:
        """只替换已变更的图片，蒙版可用且尚未成图时请求填充示例。"""
        state = state or self.api.snapshot()
        # 生成开始和取消都可能不改变修订号，界面和 MCP 共用任务快照。
        paused = state.closing or bool(
            state.task and state.task.kind in ("generate", "recolor")
        )
        w = self.api.workspace
        previous = self._revision
        revision = w.revision
        if previous == revision and paused == self._paused and not force:
            return
        self._paused = paused
        self._revision = revision
        if previous is None or revision.image != previous.image:
            self._image("cloud", w.output.png if w.output else None)
        mask = w.layout.mask
        if mask is not self._mask:
            self._mask = mask
            self._image("mask", mask.data if mask else None)
        settings = w.layout.settings
        if mask and self._ready and not w.output and not paused:
            key = (mask.data, settings.font_path, self.fonts)
            self._request_sample(key, settings.colormap)
        else:
            self._request_sample(None, "")
            if mask is None:
                self._cache.clear()
        self.cloudChanged.emit()

    def _request_sample(self, key: MaskLayoutKey | None, palette: str) -> None:
        """换蒙版或字体时取消旧排版。同一排版期间只更新待绘制的配色。"""
        request = (key, palette) if key is not None else None
        if request == self._sample:
            return
        previous, self._sample = self._sample, request
        self._image("example", None)
        self.previews.cancel("paint")
        if previous and previous[0] != key:
            self.previews.cancel("example")
        if key is None or self.previews.pending("example"):
            return
        if self._cache.matches(key):
            logger.info("配色示例 缓存命中")
            self._paint(self._cache, palette)
            return
        self.previews.submit(
            "example",
            lambda stop: MaskLayoutCache.prepare(key, stop),
            self._accept_layout,
            lambda _: self._show_sample(None),
        )

    def _accept_layout(self, cache: MaskLayoutCache) -> None:
        """排版回到窗口线程后，再按当前请求接收字形、选择最新配色。"""
        if self._sample and cache.matches(self._sample[0]):
            self._cache = cache
            self._paint(cache, self._sample[1])

    def _paint(self, cache: MaskLayoutCache, palette: str) -> None:
        """用已确认的缓存换色，连续操作只交付最新一张图片。"""
        self.previews.submit(
            "paint",
            lambda _: cache.png(palette),
            self._show_sample,
            lambda _: self._show_sample(None),
        )

    def _show_sample(self, data: bytes | None) -> None:
        """把配色示例交给预览区，保留工作台的正式成图。"""
        self._image("example", data)
        self.cloudChanged.emit()

    @Property(dict, notify=cloudChanged)
    def cloud(self) -> dict[str, Any]:
        """返回当前画布、字体、配色、蒙版与可导出的成图信息。"""
        state = self.api.snapshot()
        layout = state.layout
        output = state.output
        mask = self._mask
        width, height = layout.width, layout.height
        target = int(width * layout.scale), int(height * layout.scale)
        preview_size = (output.width, output.height) if output else None
        fonts = [dict(name=f.name, path=str(f.path)) for f in self.fonts]
        for path in (
            layout.font,
            str(mask.recipe.font_path) if mask and mask.recipe else "",
        ):
            if path and not any(f["path"] == path for f in fonts):
                fonts.append(dict(name=Path(path).stem, path=path))
        return dict(
            fonts=fonts,
            colormaps=self.palettes,
            font=layout.font,
            width=width,
            height=height,
            colormap=layout.colormap,
            words=layout.max_words,
            scale=layout.scale,
            maxScale=MAX_SCALE,
            mask=layout.mask or "",
            textMaskApplied=layout.mask_kind == "text",
            hasMaskGlyphs=bool(mask and mask.glyphs),
            maskImage=self._urls.get("mask", ""),
            maskPreview=self._urls.get("example", ""),
            maskPreviewPending=bool(
                mask
                and not output
                and not self._paused
                and (
                    not self._ready
                    or self.previews.pending("example")
                    or self.previews.pending("paint")
                )
            ),
            target=f"输出 {target[0]} × {target[1]} px"
            if target not in ((width, height), preview_size)
            else "",
            image=self._urls.get("cloud", ""),
            imageWidth=output.width if output else 0,
            imageHeight=output.height if output else 0,
            wordCount=output.rendered_words if output else 0,
            exportable=bool(output),
            hint="请选择系统字体或导入字体文件。"
            if state.term_count and not layout.font
            else "",
        )

    @Slot(str, "QVariant")
    def setCloud(self, key: str, value: str | int | float) -> None:
        """提交用户修改的单个排版选项。"""
        self.api.set_layout("max_words" if key == "words" else key, value)

    @Slot(QUrl)
    def chooseFont(self, url: QUrl) -> None:
        """选用本地字体文件。"""
        if url.isLocalFile():
            self.api.set_layout("font", url.toLocalFile())

    @Slot(QUrl)
    def chooseMask(self, url: QUrl) -> None:
        """将选择的图片路径交给工作台读取。"""
        if url.isLocalFile():
            self.api.set_mask(Path(url.toLocalFile()))

    @Slot()
    def removeMask(self) -> None:
        """回到无蒙版的普通画布。"""
        self.api.set_mask(None)

    @Property(dict, notify=textMaskChanged)
    def textMask(self) -> dict[str, Any]:
        """返回手动试排结果、实际字号及错误信息。"""
        result = self._draft[1] if self._draft else None
        return dict(
            image=self._urls.get("text-mask", ""),
            fontSize=result.font_size if result else 0,
            maxFontSize=result.max_font_size if result else 0,
            error=self._error,
            rendering=self._rendering,
        )

    @Slot()
    def clearTextMaskPreview(self) -> None:
        """清空试排，丢弃仍在计算的旧草稿。"""
        self.previews.cancel("text")
        self._draft = None
        self._error = ""
        self._rendering = False
        self._image("text-mask", None)
        self.textMaskChanged.emit()

    @Slot(result="QVariantMap")
    def textMaskDefaults(self) -> dict[str, Any]:
        """返回已应用的文字配方或按当前画布生成的初值。"""
        recipe = self.api.workspace.mask_defaults()
        return dict(
            text=recipe.text,
            font_path=str(recipe.font_path or ""),
            width=recipe.width,
            height=recipe.height,
            font_size=recipe.font_size or 0,
            bold=recipe.bold,
            italic=recipe.italic,
        )

    @Slot(str, str, int, int, int, bool, bool)
    def previewTextMask(
        self,
        text: str,
        font_path: str,
        width: int,
        height: int,
        font_size: int,
        bold: bool,
        italic: bool,
    ) -> None:
        """按当前输入手动试排，完成后展示可应用的蒙版。"""
        self.clearTextMaskPreview()
        try:
            recipe = TextMaskSettings(
                text, Path(font_path), width, height, font_size or None, bold, italic
            )
        except ValueError as exc:
            self._preview_error(str(exc))
            return
        self._rendering = True
        self.textMaskChanged.emit()

        def done(result: TextMaskResult) -> None:
            """将试排结果绑定到这次预览的文字配方，供确认应用时使用。"""
            self._draft = recipe, result
            self._rendering = False
            self._image("text-mask", result.png)
            self.textMaskChanged.emit()

        self.previews.submit(
            "text", lambda _: preview_text_mask(recipe), done, self._preview_error
        )

    def _preview_error(self, message: str) -> None:
        """结束本次试排并在蒙版编辑区显示错误。"""
        self._rendering = False
        self._error = message
        self.textMaskChanged.emit()

    @Slot(result=bool)
    def applyTextMask(self) -> bool:
        """仅将最近一次成功试排的文字蒙版交给工作台。"""
        if not self._draft:
            return False
        self.applying.emit(True)
        try:
            op = self.api.set_mask(Mask.from_text(*self._draft))
        finally:
            self.applying.emit(False)
        if op.status == Status.SUCCEEDED:
            return True
        self._preview_error(op.error or "请稍后再试。")
        return False

    @Slot()
    def generate(self) -> None:
        """生成词云，对已有成图请求重新排版。"""
        self.api.generate_cloud(force=self.api.workspace.output is not None)

    @Slot(result=QUrl)
    def pngDestination(self) -> QUrl:
        """在打开保存对话框时记录当前成图版本。"""
        self._png = self.api.revision
        return destination("Wordkeep.png")

    @Slot(QUrl, result=bool)
    def exportPng(self, url: QUrl) -> bool:
        """按打开保存对话框时的成图版本导出 PNG。"""
        if not url.isLocalFile():
            return False
        path = Path(url.toLocalFile())
        op = self.api.export_png(path, expected=self._png)
        if op.reason == Reason.REVISION_CHANGED:
            self.failed.emit("成图已更新，请重新导出。")
        if op.status != Status.SUCCEEDED:
            return False
        self.saved.emit(f"已保存 · {path.name}")
        return True

    @Slot(result=QUrl)
    def glyphZipDestination(self) -> QUrl:
        """记录待按字导出的版本并返回建议路径。"""
        self._zip = self.api.revision
        return destination("Wordkeep.zip")

    @Slot(QUrl)
    def exportGlyphZip(self, url: QUrl) -> None:
        """使用选择路径时记录的成图版本导出字形。"""
        if not url.isLocalFile():
            return
        path = Path(url.toLocalFile())
        op = self.api.export_glyph_zip(path, expected=self._zip)
        if op.reason == Reason.REVISION_CHANGED:
            self.failed.emit("成图已更新，请重新导出。")
        elif op.status == Status.RUNNING:

            def finished() -> None:
                """导出成功后向窗口报告实际保存的文件名。"""
                if op.status == Status.SUCCEEDED:
                    self.saved.emit(f"已保存 · {path.name}")

            op.changed.connect(finished)
