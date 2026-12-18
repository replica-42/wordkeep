"""将词云排版与绘制分开，换色时复用已有布局。"""

from collections.abc import Mapping
from pathlib import Path
from typing import TYPE_CHECKING

from wordkeep.engines.cloud.images import decode_mask, encode_png, scale_stencil
from wordkeep.engines.cloud.palette import palette_color_func
from wordkeep.engines.cloud.types import (
    Placement,
    WordCloudConfig,
    WordCloudLayout,
    WordCloudResult,
)

if TYPE_CHECKING:
    from wordcloud import WordCloud  # type: ignore[import-untyped]


def _ordered(frequencies: Mapping[str, int]) -> dict[str, int]:
    """校验正整数词频，按频次降序、同频词按词语升序排列。

    >>> list(_ordered({"散步": 2, "读书": 3, "咖啡": 2}))
    ['读书', '咖啡', '散步']
    """
    if not frequencies:
        raise ValueError("wordcloud needs at least one word")
    for word, count in frequencies.items():
        if not isinstance(word, str) or not word.strip():
            raise ValueError("wordcloud terms must be nonempty strings")
        if type(count) is not int or count < 1:
            raise ValueError(f"frequency for {word!r} must be a positive integer")
    return dict(sorted(frequencies.items(), key=lambda item: (-item[1], item[0])))


def _place(cloud: WordCloud, frequencies: Mapping[str, int]) -> WordCloudLayout:
    """提取实际放入画布的词语和蒙版，供后续绘制与换色共用。"""
    import numpy as np
    from PIL import Image

    cloud.generate_from_frequencies(_ordered(frequencies))
    if not cloud.layout_:
        raise ValueError("no words fit in the canvas or mask")
    placements = tuple(
        Placement(word, float(weight), int(size), int(row), int(col), rotation)
        for (word, weight), size, (row, col), rotation, _ in cloud.layout_
    )
    stencil = None
    if cloud.background_color is None and cloud.mask is not None:
        # 与排版器的纯白排除规则保持一致，换色时只需还原这一位掩码。
        stencil = Image.fromarray(np.any(cloud.mask != 255, axis=-1)).tobytes()
    return WordCloudLayout(
        placements,
        Path(cloud.font_path),
        cloud.width,
        cloud.height,
        cloud.scale,
        cloud.background_color,
        stencil,
    )


def _paint(cloud: WordCloud, layout: WordCloudLayout) -> WordCloudResult:
    """按成图倍率绘制词语，并用蒙版裁掉越过边界的像素。"""
    from PIL import Image, ImageChops

    image = cloud.to_image()
    if layout.stencil is not None:
        stencil = Image.frombytes(
            "1", (layout.width, layout.height), layout.stencil
        ).convert("L")
        if layout.scale != 1:
            stencil = scale_stencil(stencil, image.size, layout.scale)
        image.putalpha(ImageChops.multiply(image.getchannel("A"), stencil))
    return WordCloudResult(encode_png(image), image.width, image.height, layout)


def generate_wordcloud(
    frequencies: Mapping[str, int],
    config: WordCloudConfig,
    *,
    mask: bytes | None = None,
    seed: int | None = None,
) -> WordCloudResult:
    """用正整数词频生成词云，返回 PNG 和可复用的布局。

    传入 mask 时用图片尺寸作为画布，纯白和完全透明的区域留空。
    默认随机排版，指定 seed 可在相同条件下复现结果。词频为空或画布
    放不下任何词语时抛出 ValueError。

    下例用 wordcloud 自带的字体成图，再沿用原布局换色。

    >>> from wordcloud.wordcloud import FONT_PATH
    >>> config = WordCloudConfig(
    ...     font_path=Path(FONT_PATH),
    ...     width=240,
    ...     height=120,
    ...     max_words=10,
    ...     colormap="viridis",
    ...     scale=1.5,
    ...     background_color=None,
    ...     prefer_horizontal=1,
    ... )
    >>> first = generate_wordcloud({"cloud": 2}, config, seed=1)
    >>> first.width, first.height, first.rendered_words
    (360, 180, ('cloud',))
    >>> second = recolor_wordcloud(first.layout, "ocean")
    >>> second.layout is first.layout and second.png != first.png
    True
    """
    from wordcloud import WordCloud

    if not config.font_path.is_file():
        raise FileNotFoundError(f"font file is missing: {config.font_path}")
    cloud = WordCloud(
        font_path=str(config.font_path),
        width=config.width,
        height=config.height,
        mask=decode_mask(mask) if mask is not None else None,
        max_words=config.max_words,
        scale=config.scale,
        color_func=palette_color_func(config.colormap),
        prefer_horizontal=config.prefer_horizontal,
        background_color=config.background_color,
        mode="RGBA" if config.background_color is None else "RGB",
        random_state=seed,
    )
    return _paint(cloud, _place(cloud, frequencies))


def layout_mask(
    frequencies: Mapping[str, int],
    mask: bytes,
    font_path: Path,
    *,
    max_side: int,
    max_words: int,
    max_font_size: int,
    repeat: bool,
    margin: int,
    prefer_horizontal: float,
    seed: int,
) -> WordCloudLayout:
    """在最长边受 max_side 限制的蒙版内排版，直接返回布局。

    repeat 允许重复放置样例词以填充笔画。布局完成后由调用方选色并绘制。
    """
    from wordcloud import WordCloud

    cloud = WordCloud(
        font_path=str(font_path),
        mask=decode_mask(mask, max_side=max_side),
        mode="RGBA",
        background_color=None,
        prefer_horizontal=prefer_horizontal,
        repeat=repeat,
        margin=margin,
        max_words=max_words,
        max_font_size=max_font_size,
        random_state=seed,
        color_func=lambda *args, **kwargs: "black",
    )
    return _place(cloud, frequencies)


def recolor_wordcloud(layout: WordCloudLayout, colormap: str) -> WordCloudResult:
    """按新调色盘绘制原布局，保留词语位置、输出倍率和蒙版。"""
    from wordcloud import WordCloud

    color = palette_color_func(colormap)
    cloud = WordCloud(
        font_path=str(layout.font_path),
        width=layout.width,
        height=layout.height,
        scale=layout.scale,
        background_color=layout.background_color,
        mode="RGBA" if layout.background_color is None else "RGB",
        color_func=color,
    )
    cloud.layout_ = [
        ((p.word, p.weight), p.size, (p.row, p.column), p.rotation, "black")
        for p in layout.placements
    ]
    # 固定取色顺序，切回同一调色盘时每个词能复现上次换色的结果。
    cloud.recolor(color_func=color, random_state=17)
    return _paint(cloud, layout)
