"""衔接排版偏好、词云生成、固定布局换色和带修订号的文件导出。"""

from dataclasses import replace
from pathlib import Path

from wordkeep.application.cloud.layout import SavedLayout, WorkspaceStore
from wordkeep.application.cloud.masks import prepare_mask
from wordkeep.application.cloud.runner import generate_in_process
from wordkeep.application.tasks import Operation, Reason, TaskRunner
from wordkeep.domain.cloud import CloudSettings, Layout, Mask, TextMaskSettings
from wordkeep.domain.workspace import Workspace
from wordkeep.engines.cloud import (
    GlyphRenderer,
    WordCloudLayout,
    WordCloudResult,
    export_glyph_zip,
    list_colormaps,
    recolor_wordcloud,
)
from wordkeep.infrastructure.storage import atomic_write


def _updated(
    settings: CloudSettings, key: str, value: str | int | float
) -> CloudSettings:
    """将单个排版选项转换为配置值，校验字体文件或调色盘后返回新设置。"""
    if not isinstance(value, bool):
        if key == "width":
            return replace(settings, width=int(value))
        if key == "height":
            return replace(settings, height=int(value))
        if key == "max_words":
            return replace(settings, max_words=int(value))
        if key == "scale":
            return replace(settings, scale=float(value))
        if key == "font" and isinstance(value, str) and Path(value).is_file():
            return replace(settings, font_path=Path(value).absolute())
        if key == "colormap" and isinstance(value, str) and value in list_colormaps():
            return replace(settings, colormap=value)
    raise ValueError("排版选项无效")


def _destination(path: Path, suffix: str) -> Path:
    """忽略扩展名大小写，缺少目标后缀时保留原文件名并追加后缀。"""
    return path if path.suffix.lower() == suffix else path.with_name(path.name + suffix)


class CloudCommands:
    """准备好只读输入再交给工作线程，成图和文件写入均在所属线程核对版本。"""

    def __init__(
        self, work: Workspace, store: WorkspaceStore, jobs: TaskRunner
    ) -> None:
        """关联工作区、排版存储和前台任务。"""
        self._work = work
        self._store = store
        self._jobs = jobs

    def update(self, key: str, value: str | int | float) -> Operation:
        """只保存实际变化的排版选项，单独修改配色时自动复用布局。"""
        w = self._work
        try:
            settings = _updated(w.layout.settings, key, value)
        except TypeError, ValueError, OverflowError:
            return Operation.blocked(Reason.INVALID_ARGUMENT)
        if settings == w.layout.settings:
            return Operation()
        try:
            self._store.save(SavedLayout(cloud=settings), "cloud")
        except OSError as exc:
            return self._jobs.fail(exc)
        # 排版设置生效时旧图失效。提前取出本次换色需要的字形或布局。
        recolor = None
        if key == "colormap" and w.output is not None:
            recolor = w.output.renderer or w.output.layout
        w.set_layout(replace(w.layout, settings=settings))
        if recolor is not None:
            return self.render(recolor=recolor)
        self._jobs.changed.emit()
        return Operation()

    def mask(self, value: TextMaskSettings | Mask | Path | None) -> Operation:
        """应用文字预览、载入本地图片或移除蒙版，只持久化文字配方。"""
        w = self._work
        try:
            mask = (
                prepare_mask(value)
                if isinstance(value, (Path, TextMaskSettings))
                else value
            )
            if mask == w.layout.mask:
                return Operation()
            recipe = mask.recipe if mask else None
            self._store.save(SavedLayout(mask=recipe), "mask")
        except (OSError, ValueError) as exc:
            return self._jobs.fail(exc)
        w.set_layout(Layout(w.layout.settings, mask))
        self._jobs.changed.emit()
        return Operation()

    def render(
        self, *, recolor: WordCloudLayout | GlyphRenderer | None = None
    ) -> Operation:
        """按当前频次重新排版或仅更换颜色，拒绝覆盖后续修订。"""
        w = self._work
        analysis = w.current_analysis
        assert analysis is not None
        revision, mask = w.revision, w.layout.mask
        try:
            config = w.layout.config()
        except ValueError as exc:
            return self._jobs.fail(exc)

        def accept(result: WordCloudResult) -> Reason | None:
            """核对提交渲染时的版本，丢弃排版或词频更新前生成的图片。"""
            if revision != w.revision:
                return Reason.REVISION_CHANGED
            w.accept_output(revision, result)
            return None

        if recolor is not None:
            return self._jobs.start(
                "recolor",
                lambda *_: recolor_wordcloud(recolor, config.colormap),
                accept,
            )

        return self._jobs.start(
            "generate",
            lambda stop, _: generate_in_process(
                analysis.frequencies,
                config,
                mask=mask.data if mask else None,
                cancelled=stop,
            ),
            accept,
        )

    def export(self, path: Path, *, glyphs: bool, overwrite: bool = True) -> Operation:
        """同步保存 PNG，按字导出时先在后台裁剪，再核对成图版本。"""
        w = self._work
        revision, output = w.revision, w.output
        assert output is not None
        if glyphs:
            mask = w.layout.mask
            if not mask or not mask.glyphs:
                return Operation.blocked(Reason.INVALID_ARGUMENT)
            boxes = mask.glyphs

            def save(data: bytes) -> Reason | None:
                """在写入 ZIP 前再次核对版本，避免用过期图片覆盖目标文件。"""
                if revision != w.revision:
                    return Reason.REVISION_CHANGED
                atomic_write(_destination(path, ".zip"), data)
                return None

            return self._jobs.start(
                "export",
                lambda *_: export_glyph_zip(output.png, boxes, output.layout.scale),
                save,
            )
        try:
            destination = _destination(path, ".png")
            if overwrite:
                atomic_write(destination, output.png)
            else:
                with destination.open("xb") as stream:
                    stream.write(output.png)
        except FileExistsError:
            return Operation.blocked(Reason.FILE_EXISTS)
        except (OSError, ValueError) as exc:
            return self._jobs.fail(exc)
        return Operation()
