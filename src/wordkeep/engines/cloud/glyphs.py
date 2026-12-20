"""按输出倍率绘制灰度字形，供词云和蒙版示例按原排版顺序着色。"""

import logging
from collections.abc import Iterable
from random import Random
from time import perf_counter

from wordkeep.engines.cloud.images import clip_to_mask, encode_png
from wordkeep.engines.cloud.palette import RECOLOR_SEED, palette_color_func
from wordkeep.engines.cloud.types import WordCloudLayout

logger = logging.getLogger(__name__)


class GlyphRenderer:
    """为一份布局准备灰度笔画，首图与后续换色沿用相同的坐标和裁切规则。"""

    def __init__(self, layout: WordCloudLayout) -> None:
        """按字号分组加载字体，每个词在同一字号和方向下只绘制一次。"""
        from PIL import Image, ImageDraw, ImageFont

        self.layout = layout
        self.size = int(layout.width * layout.scale), int(layout.height * layout.scale)
        started = perf_counter()
        by_size: dict[int, set[tuple[str, int | None]]] = {}
        for p in layout.placements:
            by_size.setdefault(p.size, set()).add((p.word, p.rotation))

        # 每组用完即释放字体，缓存只保留笔画和位置，避免长期占用字体文件。
        font_seconds = 0.0
        glyphs = {}
        for size, words in by_size.items():
            before = perf_counter()
            font = ImageFont.truetype(str(layout.font_path), int(size * layout.scale))
            font_seconds += perf_counter() - before
            for word, rotation in words:
                # 以笔画左上角对齐排版坐标，按目标倍率直接绘制灰度图。
                direction = Image.Transpose(rotation) if rotation is not None else None
                face = ImageFont.TransposedFont(font, orientation=direction)
                _, _, width, height = face.getbbox(word)
                glyph = Image.new("L", (int(width), int(height)))
                ImageDraw.Draw(glyph).text((0, 0), word, font=face, fill=255)
                glyphs[word, size, rotation] = glyph
        self._glyphs = tuple(
            glyphs[p.word, p.size, p.rotation] for p in layout.placements
        )
        elapsed = perf_counter() - started
        logger.log(
            logging.WARNING if elapsed >= 1 else logging.INFO,
            "词云渲染 字号数=%d 字形数=%d 字体加载=%.1fms 字形绘制=%.1fms",
            len(by_size),
            len(glyphs),
            font_seconds * 1000,
            (elapsed - font_seconds) * 1000,
        )

    def png(self, colormap: str) -> bytes:
        """按调色盘给每个位置取色，同一字形可以在不同位置呈现不同颜色。"""
        color = palette_color_func(colormap)
        random = Random(RECOLOR_SEED)
        return self.paint(color(random_state=random) for _ in self._glyphs)

    def paint(self, colors: Iterable[tuple[int, ...]]) -> bytes:
        """依排版顺序合成词语，按蒙版裁切后返回 PNG 字节。"""
        from PIL import Image, ImageDraw

        started = perf_counter()
        layout = self.layout
        mode = "RGBA" if layout.background_color is None else "RGB"
        image = Image.new(mode, self.size, layout.background_color)
        draw = ImageDraw.Draw(image)
        for p, glyph, fill in zip(layout.placements, self._glyphs, colors, strict=True):
            position = int(p.column * layout.scale), int(p.row * layout.scale)
            draw.bitmap(position, glyph, fill=fill)
        clip_to_mask(image, layout)
        painted = perf_counter()
        png = encode_png(image)
        finished = perf_counter()
        logger.log(
            logging.WARNING if finished - started >= 1 else logging.INFO,
            "词云渲染 词数=%d 着色绘制=%.1fms PNG编码=%.1fms",
            len(self._glyphs),
            (painted - started) * 1000,
            (finished - painted) * 1000,
        )
        return png
