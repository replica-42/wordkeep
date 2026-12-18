"""将本地图片或文字配方转换为工作区蒙版。"""

from pathlib import Path

from wordkeep.domain.cloud import Mask, TextMaskSettings
from wordkeep.engines.cloud import generate_text_mask
from wordkeep.infrastructure.imports import read_image


def read_mask(path: Path) -> Mask:
    """读取本次会话的图片，按原文件名和像素尺寸创建蒙版。"""
    width, height, data = read_image(path)
    return Mask(path.name, width, height, data)


def render_mask(recipe: TextMaskSettings) -> Mask:
    """根据已选字体和文字配方重建可供排版和按字导出的蒙版。"""
    if recipe.font_path is None:
        raise ValueError("请选择蒙版字体")
    image = generate_text_mask(
        recipe.text,
        recipe.font_path,
        recipe.width,
        recipe.height,
        font_size=recipe.font_size,
        bold=recipe.bold,
        italic=recipe.italic,
    )
    return Mask.from_text(recipe, image)
