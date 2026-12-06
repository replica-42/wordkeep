"""Render centered text into an in-memory word cloud mask."""

from dataclasses import dataclass
from io import BytesIO
from math import ceil, floor, modf
from pathlib import Path
from typing import TYPE_CHECKING
from unicodedata import category, name

if TYPE_CHECKING:
    from PIL.Image import Image
    from PIL.ImageFont import FreeTypeFont

MAX_SIDE = 65_535
MAX_PIXELS = 32 * 1024 * 1024
ITALIC_SHEAR = 0.21


@dataclass(frozen=True, slots=True)
class TextMaskGlyph:
    text: str
    x: int
    y: int
    png: bytes


@dataclass(frozen=True, slots=True)
class TextMaskResult:
    png: bytes
    width: int
    height: int
    font_size: int
    max_font_size: int
    glyphs: tuple[TextMaskGlyph, ...] = ()


@dataclass(frozen=True, slots=True)
class _TextInk:
    image: Image
    origin: tuple[int, int]
    bounds: tuple[int, int, int, int]
    shear_offset: int


def _png(image: Image) -> bytes:
    output = BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()


def _glyph_tile(
    text: str,
    font: FreeTypeFont,
    position: tuple[float, float],
    stroke: int,
    shear_offset: int,
) -> tuple[Image, int, int]:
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
    from PIL import Image, ImageChops

    # Keep Pillow's whole-string shaping for scripts outside this glyph layout.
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
                    _png(tile.crop(bounds).convert("1")),
                )
            )

    # The mask and the slices use the same thresholded glyph coverage.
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
    """Fit the visible glyphs, then return a black-on-white PNG mask."""
    from PIL import Image, ImageDraw, ImageFont

    text = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        raise ValueError("请输入蒙版文字。")
    if type(width) is not int or type(height) is not int:
        raise ValueError("蒙版宽高必须是整数。")
    if not (
        1 <= width <= MAX_SIDE
        and 1 <= height <= MAX_SIDE
        and width * height <= MAX_PIXELS
    ):
        raise ValueError(
            "蒙版宽高须为正整数，单边不超过 65535 px，总像素不超过 33554432。"
        )
    if font_size is not None and (type(font_size) is not int or font_size < 1):
        raise ValueError("字号必须是大于 0 的整数。")
    if not isinstance(bold, bool) or not isinstance(italic, bool):
        raise ValueError("粗体和斜体设置必须为布尔值。")
    if not font_path.is_absolute():
        raise ValueError("请选择系统字体或导入字体文件。")

    face = ImageFont.truetype(font_path, size=1)
    measure = ImageDraw.Draw(Image.new("L", (1, 1)))

    def fitted_ink(size: int) -> _TextInk | None:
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
        # A trial size can exceed the target before its visible bounds are known.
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
        raise ValueError("当前画布或字体无法渲染这段文字。")
    size = maximum if font_size is None else min(font_size, maximum)
    ink = largest if size == maximum else fitted_ink(size)
    if ink is None or not ink.image.width:
        raise ValueError("这个字号无法显示文字，请调大字号。")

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
    return TextMaskResult(_png(mask), width, height, size, maximum, glyphs)
