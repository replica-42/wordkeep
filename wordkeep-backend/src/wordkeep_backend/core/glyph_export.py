"""Cut one already-rendered word cloud into an archive of glyph images."""

from collections.abc import Sequence
from io import BytesIO
from math import ceil, floor
from zipfile import ZipFile

from wordkeep_backend.core.cloud import _scale_stencil
from wordkeep_backend.core.config import _validate_scale
from wordkeep_backend.core.text_mask import TextMaskGlyph


def export_glyph_zip(
    png: bytes, glyphs: Sequence[TextMaskGlyph], scale: float
) -> bytes:
    """Keep the original colors and pixel positions within each glyph's stencil."""
    from PIL import Image, ImageChops

    if not glyphs:
        raise ValueError("当前文字蒙版没有可导出的独立字形。")
    scale = _validate_scale(scale)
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
            left, top = floor(glyph.x * scale), floor(glyph.y * scale)
            right = min(canvas.width, ceil((glyph.x + stencil.width) * scale))
            bottom = min(canvas.height, ceil((glyph.y + stencil.height) * scale))
            if not (0 <= left < right and 0 <= top < bottom):
                raise ValueError("文字蒙版的字形坐标超出词云画布。")
            part = canvas.crop((left, top, right, bottom))
            if scale != 1:
                stencil = _scale_stencil(
                    stencil,
                    part.size,
                    scale,
                    (left / scale - glyph.x, top / scale - glyph.y),
                )
            elif stencil.size != part.size:
                raise ValueError("文字蒙版的字形尺寸与词云画布不符。")
            if part.mode == "RGBA":
                part.putalpha(ImageChops.multiply(part.getchannel("A"), stencil))
            else:
                part = Image.composite(
                    part, Image.new("RGB", part.size, "white"), stencil
                )
            output = BytesIO()
            part.save(output, format="PNG")
            char = glyph.text
            label = f"U+{ord(char):04X}" if char in '<>:"/\\|?*' else char
            zip_file.writestr(f"{index:0{digits}d}-{label}.png", output.getvalue())
    return archive.getvalue()
