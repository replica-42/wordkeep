"""定义词云参数、原始画布上的布局和缩放后的成图。"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from wordkeep.engines.cloud.glyphs import GlyphRenderer

MAX_SCALE = 4


def _positive_integer(value: object, name: str) -> int:
    """校验要求为正整数的排版参数，排除布尔值。"""
    if type(value) is not int or value < 1:
        raise ValueError(f"{name} must be a positive integer")
    return value


def _nonempty_string(value: object, name: str) -> str:
    """拒绝空字符串和纯空白，保留有效字符串的原始内容。"""
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a nonempty string")
    return value


def validate_scale(value: object) -> float:
    """校验 1 到 4 倍的成图倍率，允许小数。

    >>> validate_scale(2)
    2.0
    >>> validate_scale(0.5)
    Traceback (most recent call last):
        ...
    ValueError: scale must be between 1 and 4
    """
    if (
        not isinstance(value, (int, float))
        or isinstance(value, bool)
        or not 1 <= value <= MAX_SCALE
    ):
        raise ValueError(f"scale must be between 1 and {MAX_SCALE}")
    return float(value)


def _validate_orientation(value: object) -> float:
    """将闭区间 [0, 1] 内的横排概率转换为浮点数。"""
    if (
        not isinstance(value, (int, float))
        or isinstance(value, bool)
        or not 0 <= value <= 1
    ):
        raise ValueError("prefer_horizontal must be a number between 0 and 1")
    return float(value)


@dataclass(frozen=True, slots=True)
class WordCloudConfig:
    """指定字体、排版和输出参数。

    font_path 使用绝对路径。width 和 height 是无蒙版时的画布像素尺寸，
    scale 在绘制时生效。background_color 为 None 时输出透明背景。
    prefer_horizontal 是优先尝试横排的概率，取值范围为 [0, 1]。
    """

    font_path: Path
    width: int
    height: int
    max_words: int
    colormap: str
    scale: float
    background_color: str | None
    prefer_horizontal: float

    def __post_init__(self) -> None:
        """检查配置值，字体文件和调色盘的可用性留到生成时检查。"""
        if not isinstance(self.font_path, Path) or not self.font_path.is_absolute():
            raise ValueError("font_path must be an absolute Path")
        for name in ("width", "height", "max_words"):
            _positive_integer(getattr(self, name), name)
        validate_scale(self.scale)
        _nonempty_string(self.colormap, "colormap")
        if self.background_color is not None:
            _nonempty_string(self.background_color, "background_color")
        _validate_orientation(self.prefer_horizontal)


@dataclass(frozen=True, slots=True)
class Placement:
    """记录单个词的相对权重、字号、行列位置和旋转方式。

    row 为纵坐标，column 为横坐标，坐标和字号均以缩放前的像素为单位。
    """

    word: str
    weight: float
    size: int
    row: int
    column: int
    rotation: int | None


@dataclass(frozen=True, slots=True)
class WordCloudLayout:
    """保存换色所需的词语位置、字体和画布信息。

    透明背景且使用蒙版时，stencil 按每像素一位保存允许绘制的区域。
    """

    placements: tuple[Placement, ...]
    font_path: Path
    width: int
    height: int
    scale: float
    background_color: str | None
    stencil: bytes | None

    def __post_init__(self) -> None:
        """直接传入已有排版换色时也遵循成图倍率限制。"""
        validate_scale(self.scale)


@dataclass(frozen=True, slots=True)
class WordCloudResult:
    """包含 PNG、实际尺寸和排版。首次换色后随成图保留可复用的字形。"""

    png: bytes
    width: int
    height: int
    layout: WordCloudLayout
    renderer: GlyphRenderer | None = field(default=None, repr=False, compare=False)

    @property
    def rendered_words(self) -> tuple[str, ...]:
        """按排版顺序返回实际放入画布的词语，保留重复项。"""
        return tuple(p.word for p in self.layout.placements)
