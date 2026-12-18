"""验证图片导入返回原始文件内容与像素尺寸。"""

import pytest
from PIL import Image, UnidentifiedImageError

from wordkeep.infrastructure.imports import read_image


@pytest.mark.parametrize("suffix", ["png", "jpg", "bmp", "webp"])
def test_image_keeps_original_bytes_and_dimensions(tmp_path, suffix):
    path = tmp_path / f"蒙版.{suffix}"
    Image.new("RGB", (23, 17), "green").save(path)
    assert read_image(path) == (23, 17, path.read_bytes())


def test_invalid_image_is_rejected(tmp_path):
    path = tmp_path / "损坏.png"
    path.write_bytes(b"broken")
    with pytest.raises(UnidentifiedImageError):
        read_image(path)
