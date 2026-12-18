"""根据可用字体和调色盘补齐排版偏好。"""

from dataclasses import replace
from pathlib import Path

from wordkeep.domain.workspace import Workspace
from wordkeep.engines.cloud import colormap_samples, list_colormaps
from wordkeep.infrastructure.storage import cached_system_fonts
from wordkeep.infrastructure.system import SystemFont

type CloudResources = tuple[tuple[SystemFont, ...], dict[str, list[str]]]


def load_resources(profile: Path) -> CloudResources:
    """按用户目录读取字体缓存，并生成各调色盘的预览色值。"""
    return cached_system_fonts(profile), colormap_samples(list_colormaps())


def apply_resources(
    workspace: Workspace,
    fonts: tuple[SystemFont, ...],
    colormaps: tuple[str, ...],
) -> None:
    """字体目录就绪后补齐默认中文字体，保留用户已选的字体和可用配色。"""
    layout = workspace.layout
    current = layout.settings
    font_path = current.font_path
    if font_path is None:
        families = (
            "pingfang",
            "noto sans cjk",
            "yahei",
            "hiragino sans gb",
            "微软雅黑",
        )
        font_path = next(
            (
                f.path
                for f in fonts
                if any(name in f.name.casefold() for name in families)
            ),
            None,
        )
    palette = current.colormap
    if colormaps and palette not in colormaps:
        palette = colormaps[0]
    settings = replace(current, font_path=font_path, colormap=palette)
    workspace.set_layout(replace(layout, settings=settings))
