"""从本地偏好组装独立工作区，衔接状态与持久化。"""

import logging
from dataclasses import replace

from wordkeep.domain.analysis import AnalysisInputs
from wordkeep.domain.cloud import Layout, Mask, TextMaskSettings
from wordkeep.domain.wordlists import WordListSnapshot
from wordkeep.domain.workspace import Workspace
from wordkeep.engines.cloud import generate_text_mask
from wordkeep.infrastructure.analysis_cache import AnalysisCache
from wordkeep.infrastructure.fonts import SystemFont
from wordkeep.infrastructure.preferences import Preferences
from wordkeep.infrastructure.workspace import WorkspaceStore

logger = logging.getLogger(__name__)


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


def sync_inputs(
    workspace: Workspace,
    preferences: Preferences,
    lists: WordListSnapshot | None = None,
) -> AnalysisInputs:
    """载入当前分析条件，读取失败时使旧结果失效并向调用方报告原始错误。"""
    try:
        inputs = preferences.inputs(lists)
    except OSError, ValueError:
        workspace.configure(None)
        raise
    workspace.configure(inputs)
    return inputs


def open_workspace(preferences: Preferences) -> Workspace:
    """从原用户目录恢复排版和词表，每个工作区使用独立缓存。"""
    saved = WorkspaceStore(preferences.profile).read()
    settings = saved.cloud
    if settings.font_path and not settings.font_path.is_file():
        settings = replace(settings, font_path=None)
    mask = None
    if saved.mask is not None:
        try:
            mask = render_mask(saved.mask)
        except (ValueError, OSError) as exc:
            logger.warning("无法恢复文字蒙版：%s", exc)
    workspace = Workspace(
        AnalysisCache(),
        layout=Layout(settings, mask),
        text_mask=saved.text_mask,
        zoom=saved.cloud_zoom,
    )
    sync_inputs(workspace, preferences)
    return workspace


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
