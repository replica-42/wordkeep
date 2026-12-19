"""将本地图片或文字配方转换为工作区蒙版。"""

from pathlib import Path

from wordkeep.domain.cloud import Mask, TextMaskSettings
from wordkeep.engines.cloud import TextMaskResult, generate_text_mask
from wordkeep.infrastructure.imports import read_image


def prepare_mask(value: TextMaskSettings | Path) -> Mask:
    """按完整文字配方或图片路径生成蒙版，预览与应用共用同一入口。"""
    if isinstance(value, TextMaskSettings):
        return render_mask(value)
    return read_mask(value)


def read_mask(path: Path) -> Mask:
    """读取本次会话的图片，按原文件名和像素尺寸创建蒙版。"""
    width, height, data = read_image(path)
    return Mask(path.name, width, height, data)


def preview_text_mask(recipe: TextMaskSettings) -> TextMaskResult:
    """绘制文字并返回适配后的字号和字形，供界面确认或工作区恢复。"""
    if recipe.font_path is None:
        raise ValueError("请选择蒙版字体")
    return generate_text_mask(
        recipe.text,
        recipe.font_path,
        recipe.width,
        recipe.height,
        font_size=recipe.font_size,
        bold=recipe.bold,
        italic=recipe.italic,
    )


def render_mask(recipe: TextMaskSettings) -> Mask:
    """根据已选字体和文字配方重建可供排版和按字导出的蒙版。"""
    return Mask.from_text(recipe, preview_text_mask(recipe))
