"""读取本地图片并校验图像尺寸。"""

from pathlib import Path


def read_image(path: Path) -> tuple[int, int, bytes]:
    """验证图片格式和尺寸，返回像素宽度、高度和原始文件字节。"""
    from io import BytesIO

    from PIL import Image

    data = path.read_bytes()
    with Image.open(BytesIO(data), formats=["PNG", "JPEG", "BMP", "WEBP"]) as image:
        if max(image.size) > 65_535:
            raise ValueError("蒙版尺寸过大")
        image.load()
        return image.width, image.height, data
