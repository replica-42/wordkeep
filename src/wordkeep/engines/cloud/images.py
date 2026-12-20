"""提供词云和蒙版共用的图像编码、解码与缩放操作。"""

from io import BytesIO
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import numpy as np
    from numpy.typing import NDArray
    from PIL.Image import Image

    from wordkeep.engines.cloud.types import WordCloudLayout


def encode_png(image: Image) -> bytes:
    """将 Pillow 图像编码成可直接保存或传递的 PNG 字节。"""
    output = BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()


def clip_to_mask(image: Image, layout: WordCloudLayout) -> None:
    """按排版保留的笔画范围裁掉越界像素，让预览和成图共用透明度规则。"""
    from PIL import Image, ImageChops

    if layout.stencil is None:
        return
    stencil = Image.frombytes(
        "1", (layout.width, layout.height), layout.stencil
    ).convert("L")
    if layout.scale != 1:
        stencil = scale_stencil(stencil, image.size, layout.scale)
    image.putalpha(ImageChops.multiply(image.getchannel("A"), stencil))


def decode_mask(data: bytes, *, max_side: int | None = None) -> NDArray[np.uint8]:
    """将蒙版合成到白底上，返回按行、列、RGB 通道排列的数组。

    纯白像素禁止放词，完全透明的区域也按白色处理。指定 max_side 时
    等比例缩小超限图片，使用最近邻采样以保留蒙版边界。

    >>> from PIL import Image
    >>> mask = Image.new("RGBA", (2, 1), (0, 0, 0, 0))
    >>> mask.putpixel((1, 0), (0, 0, 0, 255))
    >>> decode_mask(encode_png(mask))[0].tolist()
    [[255, 255, 255], [0, 0, 0]]
    """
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


def scale_stencil(
    stencil: Image,
    size: tuple[int, int],
    scale: float,
    offset: tuple[float, float] = (0, 0),
) -> Image:
    """将目标像素映射回原蒙版，offset 是原图坐标系中的采样起点。"""
    from PIL import Image

    return stencil.transform(
        size,
        Image.Transform.AFFINE,
        (1 / scale, 0, offset[0], 0, 1 / scale, offset[1]),
        resample=Image.Resampling.NEAREST,
    )
