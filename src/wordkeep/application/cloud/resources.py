"""根据可用字体和调色盘补齐排版偏好。"""

import logging
from dataclasses import replace
from pathlib import Path
from time import perf_counter

from wordkeep.domain.workspace import Workspace
from wordkeep.engines.cloud import colormap_samples, list_colormaps
from wordkeep.infrastructure.storage import cached_system_fonts
from wordkeep.infrastructure.system import SystemFont

logger = logging.getLogger(__name__)

type CloudResources = tuple[tuple[SystemFont, ...], dict[str, list[str]]]


def load_resources(profile: Path) -> CloudResources:
    """按用户目录读取字体缓存，并生成各调色盘的预览色值。"""
    started = perf_counter()
    fonts = cached_system_fonts(profile)
    loaded = perf_counter()
    palettes = colormap_samples(list_colormaps())
    finished = perf_counter()
    logger.log(
        logging.WARNING if finished - started >= 1 else logging.INFO,
        "预览资源 字体数=%d 字体清单=%.1fms 调色盘=%.1fms",
        len(fonts),
        (loaded - started) * 1000,
        (finished - loaded) * 1000,
    )
    return fonts, palettes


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
