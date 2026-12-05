"""Render centered text into an in-memory word cloud mask."""

from dataclasses import dataclass
from io import BytesIO
from math import ceil, floor
from pathlib import Path

MAX_SIDE = 65_535
MAX_PIXELS = 32 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class TextMaskResult:
    png: bytes
    width: int
    height: int
    font_size: int
    max_font_size: int


def generate_text_mask(
    text: str, font_path: Path, width: int, height: int, *, font_size: int | None = None
) -> TextMaskResult:
    """Fit the visible glyphs, then return a black-on-white PNG mask."""
    from PIL import Image, ImageDraw, ImageFont

    text = text.strip()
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
    if not font_path.is_absolute():
        raise ValueError("请选择系统字体或导入字体文件。")

    face = ImageFont.truetype(font_path, size=1)
    measure = ImageDraw.Draw(Image.new("L", (1, 1)))

    def fitted_ink(size: int) -> Image.Image | None:
        font = face.font_variant(size=size)
        spacing = size // 8
        left, top, right, bottom = measure.textbbox(
            (0, 0), text, font=font, align="center", spacing=spacing
        )
        x, y = floor(left), floor(top)
        region = max(1, ceil(right) - x), max(1, ceil(bottom) - y)
        # A trial size can exceed the target before its visible bounds are known.
        if region[0] * region[1] > MAX_PIXELS * 2:
            return None
        ink = Image.new("L", region)
        ImageDraw.Draw(ink).text(
            (-x, -y), text, fill=255, font=font, align="center", spacing=spacing
        )
        ink = ink.point(lambda coverage: 255 if coverage >= 128 else 0, mode="1")
        bounds = ink.getbbox()
        if bounds is None:
            return ink.crop((0, 0, 0, 0))
        if bounds[2] - bounds[0] > width or bounds[3] - bounds[1] > height:
            return None
        return ink.crop(bounds)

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

    if largest is None or not largest.width:
        raise ValueError("当前画布或字体无法渲染这段文字。")
    size = maximum if font_size is None else min(font_size, maximum)
    ink = largest if size == maximum else fitted_ink(size)
    if ink is None or not ink.width:
        raise ValueError("这个字号无法显示文字，请调大字号。")

    mask = Image.new("1", (width, height), 1)
    mask.paste(0, ((width - ink.width) // 2, (height - ink.height) // 2), ink)
    output = BytesIO()
    mask.save(output, format="PNG")
    return TextMaskResult(output.getvalue(), width, height, size, maximum)
