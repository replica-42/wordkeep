"""工作台的排版偏好、已应用蒙版、成图归属与换色条件。"""

from dataclasses import dataclass, replace
from enum import StrEnum
from pathlib import Path

from wordkeep.engines.cloud import (
    TextMaskGlyph,
    TextMaskResult,
    WordCloudConfig,
    WordCloudResult,
    validate_scale,
)


def _check_canvas(font_path: Path | None, width: int, height: int) -> None:
    if font_path is not None and (
        not isinstance(font_path, Path) or not font_path.is_absolute()
    ):
        raise ValueError("字体必须使用绝对路径")
    if any(type(size) is not int or size < 1 for size in (width, height)):
        raise ValueError("画布尺寸必须是正整数")


@dataclass(frozen=True, slots=True)
class CloudSettings:
    """保存未应用蒙版时的画布和通用排版参数，允许暂未选择字体。"""

    font_path: Path | None = None
    width: int = 1920
    height: int = 1080
    max_words: int = 400
    colormap: str = "ocean"
    scale: float = 1.0

    def __post_init__(self) -> None:
        """校验用户可保存的参数，允许字体和调色盘资源稍后载入。"""
        _check_canvas(self.font_path, self.width, self.height)
        if type(self.max_words) is not int or self.max_words < 1:
            raise ValueError("词数必须是正整数")
        if not isinstance(self.colormap, str) or not self.colormap.strip():
            raise ValueError("调色盘名称不能为空")
        validate_scale(self.scale)


@dataclass(frozen=True, slots=True)
class TextMaskSettings:
    """文字蒙版配方，font_size 为空时按实际笔画自动适配。"""

    text: str = "拾言"
    font_path: Path | None = None
    width: int = 1920
    height: int = 1080
    font_size: int | None = None
    bold: bool = False
    italic: bool = False

    def __post_init__(self) -> None:
        """允许保存未完成的文字草稿，字号和样式仍需有效。"""
        _check_canvas(self.font_path, self.width, self.height)
        if not isinstance(self.text, str):
            raise ValueError("蒙版文字必须是字符串")
        if self.font_size is not None and (
            type(self.font_size) is not int or self.font_size < 1
        ):
            raise ValueError("字号必须是正整数")
        if not isinstance(self.bold, bool) or not isinstance(self.italic, bool):
            raise ValueError("粗体和斜体设置必须为布尔值")


@dataclass(frozen=True, slots=True)
class Mask:
    """已应用的蒙版。图片只持有名称和内容，文字另存生成配方与单字坐标。"""

    name: str
    width: int
    height: int
    data: bytes
    recipe: TextMaskSettings | None = None
    glyphs: tuple[TextMaskGlyph, ...] = ()

    @classmethod
    def from_text(cls, recipe: TextMaskSettings, image: TextMaskResult) -> Mask:
        """绑定已确认预览及其配方，独立于此后未应用的编辑草稿。"""
        if (recipe.width, recipe.height) != (image.width, image.height):
            raise ValueError("文字蒙版与配方尺寸不符")
        return cls(
            "文字蒙版", image.width, image.height, image.png, recipe, image.glyphs
        )


@dataclass(frozen=True, slots=True)
class Layout:
    """当前排版，应用蒙版时只覆盖有效画布，移除后恢复原始尺寸。"""

    settings: CloudSettings = CloudSettings()
    mask: Mask | None = None

    @property
    def canvas(self) -> tuple[int, int]:
        """返回词云实际排版使用的未缩放尺寸。

        >>> plain = Layout(CloudSettings(width=800, height=500))
        >>> replace(plain, mask=Mask("图", 300, 200, b"mask")).canvas
        (300, 200)
        >>> plain.canvas
        (800, 500)
        """
        return (
            (self.mask.width, self.mask.height)
            if self.mask
            else (self.settings.width, self.settings.height)
        )

    def config(self) -> WordCloudConfig:
        """生成引擎参数，文字蒙版使用透明背景，其余使用白底。"""
        if self.settings.font_path is None:
            raise ValueError("请选择字体")
        return WordCloudConfig(
            self.settings.font_path,
            *self.canvas,
            self.settings.max_words,
            self.settings.colormap,
            self.settings.scale,
            None if self.mask and self.mask.recipe else "white",
            1,
        )


class OutputStatus(StrEnum):
    """成图是否可导出，以及重新生成的原因。"""

    EMPTY = "empty"
    ANALYSIS = "analysis"
    SCALE = "scale"
    LAYOUT = "layout"
    CURRENT = "current"


@dataclass(frozen=True, slots=True)
class CloudOutput:
    """保存成图实际使用的参数，允许用户还原排版后直接恢复导出。"""

    result: WordCloudResult
    config: WordCloudConfig
    mask: Mask | None
    source_count: int

    def status(self, layout: Layout) -> OutputStatus:
        """比较实际画布与蒙版内容，区分倍率变化和其他排版变化。"""
        if layout.mask == self.mask and layout.settings.font_path:
            current = layout.config()
            if current == self.config:
                return OutputStatus.CURRENT
            if current == replace(self.config, scale=current.scale):
                return OutputStatus.SCALE
        return OutputStatus.LAYOUT

    def can_recolor(self, layout: Layout) -> bool:
        """仅配色发生变化时可以复用排版。"""
        changed = replace(self.config, colormap=layout.settings.colormap)
        return bool(
            layout.settings.font_path
            and layout.mask == self.mask
            and changed != self.config
            and changed == layout.config()
        )
