"""Generate PNG word clouds using supplied counts and layout settings."""

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import TYPE_CHECKING

from wordkeep_backend.core.config import WordCloudConfig

if TYPE_CHECKING:
    from random import Random

    import numpy as np
    from numpy.typing import NDArray
    from PIL.Image import Image

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class SystemFont:
    name: str
    path: Path


@dataclass(frozen=True, slots=True)
class Placement:
    word: str
    weight: float
    size: int
    row: int
    column: int
    rotation: int | None


@dataclass(frozen=True, slots=True)
class WordCloudResult:
    png: bytes
    width: int
    height: int
    rendered_words: tuple[str, ...]
    layout: tuple[Placement, ...] = ()


def list_system_fonts() -> tuple[SystemFont, ...]:
    """List usable system font files with the name of the face Pillow will render."""
    from matplotlib.font_manager import findSystemFonts
    from PIL import ImageFont

    fonts = []
    paths = {Path(path).resolve() for path in findSystemFonts()}
    for path in sorted(paths):
        try:
            family, style = ImageFont.truetype(str(path)).getname()
        except OSError as error:
            logger.warning("Cannot open system font %s: %s", path, error)
            continue
        name = " ".join(part for part in (family, style) if part) or path.stem
        fonts.append(SystemFont(name, path))
    return tuple(sorted(fonts, key=lambda font: (font.name.casefold(), str(font.path))))


def list_colormaps() -> tuple[str, ...]:
    """Available names for the application's colormap selector."""
    from matplotlib import colormaps

    return tuple(sorted(colormaps))


def colormap_samples(names: tuple[str, ...]) -> dict[str, list[str]]:
    """Sample the colormaps used by word clouds for the desktop selectors."""
    from matplotlib import colormaps
    from matplotlib.colors import to_hex

    previews = {}
    for name in names:
        palette = colormaps[name]
        previews[name] = [to_hex(palette(step / 11)) for step in range(12)]
    return previews


def _palette_color_func(name: str) -> Callable[..., tuple[int, ...]]:
    from matplotlib import colormaps

    if name not in colormaps:
        raise ValueError(f"unknown colormap: {name}")
    palette = colormaps[name]

    def color(
        *_args: object, random_state: Random, **_kwargs: object
    ) -> tuple[int, ...]:
        return tuple(
            round(component * 255)
            for component in palette(random_state.uniform(0, 1))[:3]
        )

    return color


def _load_mask(data: bytes, *, max_side: int | None = None) -> NDArray[np.uint8]:
    import numpy as np
    from PIL import Image

    if not isinstance(data, bytes):
        raise TypeError("mask must contain encoded image bytes")
    with Image.open(BytesIO(data)) as source:
        if max_side is not None:
            source.thumbnail((max_side, max_side), Image.Resampling.NEAREST)
        rgba = source.convert("RGBA")
        background = Image.new("RGBA", rgba.size, "white")
        rgb = Image.alpha_composite(background, rgba).convert("RGB")
        return np.array(rgb, dtype=np.uint8)


def _scale_stencil(
    stencil: Image,
    size: tuple[int, int],
    scale: float,
    offset: tuple[float, float] = (0, 0),
) -> Image:
    from PIL import Image

    return stencil.transform(
        size,
        Image.Transform.AFFINE,
        (1 / scale, 0, offset[0], 0, 1 / scale, offset[1]),
        resample=Image.Resampling.NEAREST,
    )


def generate_wordcloud(
    frequencies: Mapping[str, int],
    config: WordCloudConfig,
    *,
    mask: bytes | None = None,
) -> WordCloudResult:
    """Render supplied counts; optional mask bytes set canvas size."""
    if not frequencies:
        raise ValueError("wordcloud needs at least one word")
    for word, count in frequencies.items():
        if not isinstance(word, str) or not word.strip():
            raise ValueError("wordcloud terms must be nonempty strings")
        if type(count) is not int or count < 1:
            raise ValueError(f"frequency for {word!r} must be a positive integer")
    return _render(config, mask, frequencies=frequencies)


def recolor_wordcloud(
    layout: tuple[Placement, ...], config: WordCloudConfig, *, mask: bytes | None = None
) -> WordCloudResult:
    """Paint the stored glyph positions without running word placement again."""
    if not layout:
        raise ValueError("no word layout to recolor")
    return _render(config, mask, layout=layout)


def _render(
    config: WordCloudConfig,
    mask: bytes | None,
    *,
    frequencies: Mapping[str, int] | None = None,
    layout: tuple[Placement, ...] = (),
) -> WordCloudResult:
    color = _palette_color_func(config.colormap)
    if not config.font_path.is_file():
        raise FileNotFoundError(f"font file is missing: {config.font_path}")

    from wordcloud import WordCloud  # type: ignore[import-untyped]

    mask_array = _load_mask(mask) if mask is not None else None
    transparent = config.background_color is None
    cloud = WordCloud(
        font_path=str(config.font_path),
        width=config.width,
        height=config.height,
        mask=mask_array,
        max_words=config.max_words,
        # WordCloud supports float scale; Pylance infers int from its untyped default.
        scale=config.scale,  # pyright: ignore[reportArgumentType]
        colormap=config.colormap,
        color_func=color,
        prefer_horizontal=config.prefer_horizontal,
        background_color=config.background_color,
        mode="RGBA" if transparent else "RGB",
    )
    if frequencies is not None:
        ordered = dict(
            sorted(frequencies.items(), key=lambda item: (-item[1], item[0]))
        )
        cloud.generate_from_frequencies(ordered)
        if not cloud.layout_:
            raise ValueError("no words fit in the canvas or mask")
        layout = tuple(
            Placement(word, float(weight), int(size), int(row), int(col), rotation)
            for (word, weight), size, (row, col), rotation, _ in cloud.layout_
        )
    else:
        cloud.layout_ = [
            ((p.word, p.weight), p.size, (p.row, p.column), p.rotation, "black")
            for p in layout
        ]
        cloud.recolor(color_func=color, random_state=17)
    image = cloud.to_image()
    if transparent and mask_array is not None:
        import numpy as np
        from PIL import Image, ImageChops

        stencil = Image.fromarray(np.any(mask_array != 255, axis=-1)).convert("L")
        if config.scale != 1:
            stencil = _scale_stencil(stencil, image.size, config.scale)
        image.putalpha(ImageChops.multiply(image.getchannel("A"), stencil))
    output = BytesIO()
    image.save(output, format="PNG")
    return WordCloudResult(
        png=output.getvalue(),
        width=image.width,
        height=image.height,
        rendered_words=tuple(p.word for p in layout),
        layout=layout,
    )
