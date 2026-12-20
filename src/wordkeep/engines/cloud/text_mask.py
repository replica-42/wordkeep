"""根据文字的实际笔画范围生成居中的词云蒙版。"""

import logging
from dataclasses import dataclass
from math import ceil, floor, modf
from pathlib import Path
from time import perf_counter
from typing import TYPE_CHECKING
from unicodedata import category, name

from wordkeep.engines.cloud.images import encode_png

if TYPE_CHECKING:
    from PIL.Image import Image
    from PIL.ImageFont import FreeTypeFont

logger = logging.getLogger(__name__)

MAX_SIDE = 65_535
MAX_PIXELS = 32 * 1024 * 1024
ITALIC_SHEAR = 0.21


@dataclass(frozen=True, slots=True)
class TextMaskGlyph:
    """单字的紧边界蒙版，x 和 y 为左上角在未缩放画布上的坐标。

    png 中的白色标记需要保留的笔画，供按字导出时裁剪。
    """

    text: str
    x: int
    y: int
    png: bytes


@dataclass(frozen=True, slots=True)
class TextMaskResult:
    """包含黑字白底的整图蒙版、实际字号和画布可容纳的最大字号。

    glyphs 按原文顺序保存可单独裁剪的字形，空元组表示仅支持整图。
    """

    png: bytes
    width: int
    height: int
    font_size: int
    max_font_size: int
    glyphs: tuple[TextMaskGlyph, ...] = ()


@dataclass(frozen=True, slots=True)
class _TextInk:
    """记录裁边后的笔画和裁边前的定位信息，供逐字还原整行排版。"""

    image: Image
    origin: tuple[int, int]
    bounds: tuple[int, int, int, int]
    shear_offset: int


def _glyph_tile(
    text: str,
    font: FreeTypeFont,
    position: tuple[float, float],
    stroke: int,
    shear_offset: int,
) -> tuple[Image, int, int]:
    """按整行使用的基线、描边和倾斜量绘制单字，返回笔画和左上角。"""
    from PIL import Image

    x, y = position
    mask, (left, top) = font.getmask2(
        text,
        mode="L",
        stroke_width=stroke,
        anchor="la",
        start=(modf(x)[0], modf(y)[0]),
        stroke_filled=True,
    )
    glyph = Image.frombytes("L", mask.size, bytes(mask))
    left += int(x)
    top += int(y)
    if shear_offset:
        # 斜体位移取决于字形在整幅文字中的高度，逐字变换时保留这个基准。
        row_shift = shear_offset - ITALIC_SHEAR * top
        slanted_left = floor(left + row_shift - ITALIC_SHEAR * glyph.height)
        slanted_right = ceil(left + glyph.width + row_shift)
        glyph = glyph.transform(
            (slanted_right - slanted_left, glyph.height),
            Image.Transform.AFFINE,
            (1, ITALIC_SHEAR, slanted_left - left - row_shift, 0, 1, 0),
            resample=Image.Resampling.BILINEAR,
        )
        left = slanted_left
    return glyph.point(lambda coverage: 255 if coverage >= 128 else 0), left, top


def _glyphs(
    text: str,
    font: FreeTypeFont,
    spacing: int,
    stroke: int,
    ink: _TextInk,
    offset: tuple[int, int],
) -> tuple[Image, tuple[TextMaskGlyph, ...]]:
    """将整行排版拆为单字蒙版，用画布偏移量把字形坐标换算到整图。"""
    from PIL import Image, ImageChops

    # 需要上下文塑形的文字交给 Pillow 整段绘制，跳过逐字裁剪。
    if not all(
        char.isspace()
        or (char.isascii() and char.isprintable())
        or category(char)[0] in "NPS"
        or name(char, "").startswith(("CJK ", "IDEOGRAPHIC "))
        for char in text
    ):
        return ink.image, ()

    lines = text.split("\n")
    widths = [font.getlength(line) for line in lines]
    widest = max(widths)
    line_height = font.getbbox("A", stroke_width=stroke)[3] + stroke + spacing
    ink_left, ink_top, ink_right, ink_bottom = ink.bounds
    full_ink = ink.image.convert("L")
    combined = Image.new("L", ink.image.size)
    glyphs: list[TextMaskGlyph] = []
    for row, (line, width) in enumerate(zip(lines, widths, strict=True)):
        x = ink.origin[0] + (widest - width) / 2
        y = ink.origin[1] + row * line_height
        for index, char in enumerate(line):
            position = x, y
            next_char = line[index + 1 : index + 2]
            # 连测相邻两字再减去后一字的宽度，保留字体对字距的调整。
            x += font.getlength(char + next_char) - font.getlength(next_char)
            if char.isspace():
                continue
            tile, left, top = _glyph_tile(
                char, font, position, stroke, ink.shear_offset
            )
            x0, y0 = max(left, ink_left), max(top, ink_top)
            x1 = min(left + tile.width, ink_right)
            y1 = min(top + tile.height, ink_bottom)
            if x0 >= x1 or y0 >= y1:
                continue
            area = (x0 - ink_left, y0 - ink_top, x1 - ink_left, y1 - ink_top)
            tile = tile.crop((x0 - left, y0 - top, x1 - left, y1 - top))
            tile = ImageChops.multiply(tile, full_ink.crop(area))
            bounds = tile.getbbox()
            if bounds is None:
                continue
            combined.paste(255, area, tile)
            glyphs.append(
                TextMaskGlyph(
                    char,
                    offset[0] + area[0] + bounds[0],
                    offset[1] + area[1] + bounds[1],
                    encode_png(tile.crop(bounds).convert("1")),
                )
            )

    # 用单字的二值笔画重建整图，使按字导出和排版使用同一组边界。
    return (combined.convert("1"), tuple(glyphs)) if glyphs else (ink.image, ())


def generate_text_mask(
    text: str,
    font_path: Path,
    width: int,
    height: int,
    *,
    font_size: int | None = None,
    bold: bool = False,
    italic: bool = False,
) -> TextMaskResult:
    """按实际笔画范围居中文字，返回黑字白底的 PNG 蒙版。

    font_path 使用绝对路径。省略 font_size 时自动选取可容纳的最大字号，
    手动字号也受该上限约束。粗体与斜体可同时启用，二者都参与尺寸计算。
    文字为空、画布超限或指定字体和尺寸下没有可见笔画时抛出 ValueError。

    >>> from wordcloud.wordcloud import FONT_PATH
    >>> mask = generate_text_mask("W K", Path(FONT_PATH), 240, 120, bold=True)
    >>> mask.font_size == mask.max_font_size
    True
    >>> [glyph.text for glyph in mask.glyphs]
    ['W', 'K']
    """
    from PIL import Image, ImageDraw, ImageFont

    text = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        raise ValueError("mask text must be nonempty")
    if type(width) is not int or type(height) is not int:
        raise ValueError("mask dimensions must be integers")
    if not (
        1 <= width <= MAX_SIDE
        and 1 <= height <= MAX_SIDE
        and width * height <= MAX_PIXELS
    ):
        raise ValueError("mask dimensions exceed the supported range")
    if font_size is not None and (type(font_size) is not int or font_size < 1):
        raise ValueError("font_size must be a positive integer")
    if not isinstance(bold, bool) or not isinstance(italic, bool):
        raise ValueError("bold and italic must be booleans")
    if not font_path.is_absolute():
        raise ValueError("font_path must be absolute")

    started = perf_counter()
    face = ImageFont.truetype(font_path, size=1)
    loaded = perf_counter()
    measure = ImageDraw.Draw(Image.new("L", (1, 1)))

    def fitted_ink(size: int) -> _TextInk | None:
        """试绘指定字号，按描边和倾斜后的实际笔画裁边，超出限制时返回 None。"""
        font = face.font_variant(size=size)
        spacing = size // 8
        stroke = max(1, round(size * 0.025)) if bold else 0
        left, top, right, bottom = measure.textbbox(
            (0, 0),
            text,
            font=font,
            align="center",
            spacing=spacing,
            stroke_width=stroke,
        )
        x, y = floor(left), floor(top)
        region = max(1, ceil(right) - x), max(1, ceil(bottom) - y)
        # 试排时只有渲染后才能量出笔画边界，先限制临时图像的像素数。
        if region[0] * region[1] > MAX_PIXELS * 2:
            return None
        ink = Image.new("L", region)
        ImageDraw.Draw(ink).text(
            (-x, -y),
            text,
            fill=255,
            font=font,
            align="center",
            spacing=spacing,
            stroke_width=stroke,
        )
        shift = ceil(ink.height * ITALIC_SHEAR) if italic else 0
        if shift:
            slanted_size = (ink.width + shift, ink.height)
            if slanted_size[0] * slanted_size[1] > MAX_PIXELS * 2:
                return None
            ink = ink.transform(
                slanted_size,
                Image.Transform.AFFINE,
                (1, ITALIC_SHEAR, -shift, 0, 1, 0),
                resample=Image.Resampling.BILINEAR,
            )
        ink = ink.point(lambda coverage: 255 if coverage >= 128 else 0, mode="1")
        bounds = ink.getbbox()
        if bounds is None:
            bounds = (0, 0, 0, 0)
        if bounds[2] - bounds[0] > width or bounds[3] - bounds[1] > height:
            return None
        return _TextInk(ink.crop(bounds), (-x, -y), bounds, shift)

    # 先倍增字号找到放不下的上界，再二分查找可用字号，保留已渲染的结果。
    maximum = 0
    upper = 1
    largest = None
    while upper <= MAX_SIDE:
        ink = fitted_ink(upper)
        if ink is None:
            break
        maximum, largest = upper, ink
        upper *= 2
    while min(upper, MAX_SIDE + 1) - maximum > 1:
        size = (maximum + min(upper, MAX_SIDE + 1)) // 2
        ink = fitted_ink(size)
        if ink is None:
            upper = size
        else:
            maximum, largest = size, ink

    if largest is None or not largest.image.width:
        raise ValueError("text cannot fit the requested canvas or font")
    size = maximum if font_size is None else min(font_size, maximum)
    ink = largest if size == maximum else fitted_ink(size)
    if ink is None or not ink.image.width:
        raise ValueError("no visible glyphs at this font size")

    fitted = perf_counter()
    mask = Image.new("1", (width, height), 1)
    offset = ((width - ink.image.width) // 2, (height - ink.image.height) // 2)
    visible, glyphs = _glyphs(
        text,
        face.font_variant(size=size),
        size // 8,
        max(1, round(size * 0.025)) if bold else 0,
        ink,
        offset,
    )
    mask.paste(0, offset, visible)
    drawn = perf_counter()
    png = encode_png(mask)
    finished = perf_counter()
    logger.log(
        logging.WARNING if finished - started >= 1 else logging.INFO,
        "文字蒙版 画布=%dx%d 字体加载=%.1fms 字号试排=%.1fms "
        "单字蒙版=%.1fms 整图PNG编码=%.1fms",
        width,
        height,
        (loaded - started) * 1000,
        (fitted - loaded) * 1000,
        (drawn - fitted) * 1000,
        (finished - drawn) * 1000,
    )
    return TextMaskResult(png, width, height, size, maximum, glyphs)
