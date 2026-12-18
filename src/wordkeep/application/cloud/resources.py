"""根据可用字体和调色盘补齐排版偏好。"""

from dataclasses import replace

from wordkeep.domain.workspace import Workspace
from wordkeep.infrastructure.system import SystemFont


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
