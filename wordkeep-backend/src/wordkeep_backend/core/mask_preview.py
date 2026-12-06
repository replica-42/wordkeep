"""Sample word clouds for previewing a mask and palette together."""

from collections.abc import Callable, Hashable, Iterable
from io import BytesIO
from itertools import chain
from pathlib import Path
from random import Random
from threading import Lock
from typing import TYPE_CHECKING

from wordkeep_backend.core.cloud import SystemFont, _load_mask

if TYPE_CHECKING:
    from PIL.Image import Image
    from wordcloud import WordCloud  # type: ignore[import-untyped]

PREVIEW_MAX_SIDE = 768
PREVIEW_MAX_WORDS = 864

SAMPLE_WORDS = (
    "日常",
    "散步",
    "山谷",
    "海边",
    "月光",
    "大街",
    "午后",
    "雨声",
    "书店",
    "电影",
    "写字",
    "咖啡",
    "黄昏",
    "晚风",
    "日落",
    "云朵",
    "展览",
    "远方",
    "窗台",
    "微笑",
    "慢跑",
    "远足",
    "摘星",
    "夜晚",
    "早晨",
    "雪花",
    "夏天",
    "草地",
    "阳光",
    "小巷",
    "树影",
    "城市",
)
SAMPLE_COUNTS = dict(zip(SAMPLE_WORDS, range(len(SAMPLE_WORDS), 0, -1), strict=True))
SAMPLE_CHARACTERS = frozenset("".join(SAMPLE_WORDS))
CHINESE_FONT_HINTS = (
    "pingfang",
    "songti",
    "yahei",
    "simsun",
    "noto sans cjk",
    "noto serif cjk",
    "source han",
    "hiragino sans gb",
    "msyh",
    "微软雅黑",
    "宋体",
    "苹方",
    "思源",
)


def _sample_font(preferred: Path | None, fonts: Iterable[SystemFont]) -> Path | None:
    from matplotlib.ft2font import FT2Font

    candidates = (
        font.path
        for font in fonts
        if any(
            hint in f"{font.name} {font.path.name}".casefold()
            for hint in CHINESE_FONT_HINTS
        )
    )
    for path in chain((preferred,) if preferred is not None else (), candidates):
        try:
            face = FT2Font(str(path))
            if all(face.get_char_index(ord(char)) for char in SAMPLE_CHARACTERS):
                return path
        except OSError, RuntimeError, ValueError:
            continue
    return None


def _sample_layout(mask: bytes, font: Path) -> tuple[WordCloud, Image] | None:
    import numpy as np
    from PIL import Image
    from wordcloud import WordCloud

    try:
        pixels = _load_mask(mask, max_side=PREVIEW_MAX_SIDE)
    except OSError, Image.DecompressionBombError:
        return None
    cloud = WordCloud(
        font_path=str(font),
        mask=pixels,
        mode="RGBA",
        background_color=None,
        prefer_horizontal=1,
        repeat=True,
        margin=0,
        max_words=PREVIEW_MAX_WORDS,
        max_font_size=42,
        random_state=42,
        color_func=lambda *args, **kwargs: "black",
    )
    try:
        cloud.generate_from_frequencies(SAMPLE_COUNTS)
    except ValueError:
        return None
    if not cloud.layout_:
        return None
    return cloud, Image.fromarray(np.any(pixels != 255, axis=-1))


class MaskCloudPreview:
    """Reuse the most recent mask and font layout across palette changes."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._key: tuple[Hashable, Path | None] | None = None
        self._layout: tuple[WordCloud, Image] | None = None

    def render(
        self,
        mask_key: Hashable,
        read_mask: Callable[[], bytes],
        font_path: Path | None,
        fonts: Iterable[SystemFont],
        colormap: str,
    ) -> bytes | None:
        from matplotlib import colormaps
        from PIL import Image

        if colormap not in colormaps:
            raise ValueError(f"unknown colormap: {colormap}")
        palette = colormaps[colormap]

        def color(*, random_state: Random, **kwargs: object) -> tuple[int, ...]:
            return tuple(
                round(component * 255)
                for component in palette(random_state.uniform(0, 1))[:3]
            )

        key = (mask_key, font_path)
        with self._lock:
            if self._key != key:
                font = _sample_font(font_path, fonts)
                if font is None:
                    return None
                self._layout = _sample_layout(read_mask(), font)
                self._key = key
            if self._layout is None:
                return None
            cloud, shape = self._layout
            words = cloud.recolor(color_func=color, random_state=17).to_image()
            output = BytesIO()
            Image.composite(words, Image.new("RGBA", words.size), shape).save(
                output, format="PNG"
            )
            return output.getvalue()
