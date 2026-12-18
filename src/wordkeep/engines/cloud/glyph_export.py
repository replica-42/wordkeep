"""按文字蒙版中的字形裁剪词云，将每个字的图片写入同一份 ZIP。"""

from collections.abc import Sequence
from io import BytesIO
from math import ceil, floor
from zipfile import ZipFile, ZipInfo

from wordkeep.engines.cloud.images import encode_png, scale_stencil
from wordkeep.engines.cloud.text_mask import TextMaskGlyph
from wordkeep.engines.cloud.types import validate_scale


def export_glyph_zip(
    png: bytes, glyphs: Sequence[TextMaskGlyph], scale: float
) -> bytes:
    """从成图逐字裁剪 PNG，返回按原文顺序编号的 ZIP 字节。

    glyphs 来自生成这张词云的文字蒙版，scale 取自成图的 layout.scale。
    透明成图保留笔画内的透明度，RGB 成图在笔画外填白。
    缺少字形或裁剪区域与画布无交集时抛出 ValueError。
    文件名按顺序编号，文件名中的保留字符用 Unicode 码位表示。

    >>> from PIL import Image
    >>> image = encode_png(Image.new("RGB", (2, 1), "green"))
    >>> pixel = encode_png(Image.new("L", (1, 1), 255))
    >>> glyphs = [TextMaskGlyph("拾", 0, 0, pixel), TextMaskGlyph("/", 1, 0, pixel)]
    >>> with ZipFile(BytesIO(export_glyph_zip(image, glyphs, 1))) as archive:
    ...     archive.namelist()
    ['01-拾.png', '02-U+002F.png']
    """
    from PIL import Image, ImageChops

    if not glyphs:
        raise ValueError("no individual glyphs to export")
    scale = validate_scale(scale)
    archive = BytesIO()
    digits = max(2, len(str(len(glyphs))))
    with (
        Image.open(BytesIO(png), formats=["PNG"]) as source,
        ZipFile(archive, "w") as zip_file,
    ):
        canvas = source if source.mode in ("RGB", "RGBA") else source.convert("RGB")
        for index, glyph in enumerate(glyphs, start=1):
            with Image.open(BytesIO(glyph.png), formats=["PNG"]) as image:
                stencil = image.convert("L")
            # 非整数倍率下向外取整保留边缘像素，采样时再补偿左上角的小数偏移。
            left, top = floor(glyph.x * scale), floor(glyph.y * scale)
            right = min(canvas.width, ceil((glyph.x + stencil.width) * scale))
            bottom = min(canvas.height, ceil((glyph.y + stencil.height) * scale))
            if not (0 <= left < right and 0 <= top < bottom):
                raise ValueError("glyph coordinates outside the canvas")
            part = canvas.crop((left, top, right, bottom))
            if scale != 1:
                stencil = scale_stencil(
                    stencil,
                    part.size,
                    scale,
                    (left / scale - glyph.x, top / scale - glyph.y),
                )
            elif stencil.size != part.size:
                raise ValueError("glyph dimensions outside the canvas")
            if part.mode == "RGBA":
                part.putalpha(ImageChops.multiply(part.getchannel("A"), stencil))
            else:
                part = Image.composite(
                    part, Image.new("RGB", part.size, "white"), stencil
                )
            char = glyph.text
            label = f"U+{ord(char):04X}" if char in '<>:"/\\|?*' else char
            zip_file.writestr(
                ZipInfo(f"{index:0{digits}d}-{label}.png"), encode_png(part)
            )
    return archive.getvalue()
