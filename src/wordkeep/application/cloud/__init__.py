"""组织词云排版、蒙版预览、生成和导出。

CloudCommands 从当前工作区读取词频和排版，生成与导出返回 Operation。
SavedLayout.capture(workspace) 提取普通排版与已应用的文字蒙版配方。
WorkspaceStore 按分区读取和保存。
load_resources 从用户目录读取字体目录并生成配色样本。
apply_resources 用已发现的字体和配色补齐工作区默认选项。

read_mask(path) 读取图片，render_mask(recipe) 绘制文字，两者均返回 Mask。
preview_text_mask 返回文字试排结果，包含实际字号和最大字号。
preview_mask 接收蒙版字节、首选字体、候选字体和调色盘，返回 PNG 字节，
无法排版时返回 None。传入同一个 MaskLayoutCache 可在换色时复用预览布局。
"""

from wordkeep.application.cloud.commands import CloudCommands
from wordkeep.application.cloud.layout import SavedLayout, WorkspaceStore
from wordkeep.application.cloud.masks import preview_text_mask, read_mask, render_mask
from wordkeep.application.cloud.preview import MaskLayoutCache, preview_mask
from wordkeep.application.cloud.resources import (
    CloudResources,
    apply_resources,
    load_resources,
)

__all__ = [
    "CloudCommands",
    "MaskLayoutCache",
    "SavedLayout",
    "WorkspaceStore",
    "apply_resources",
    "CloudResources",
    "load_resources",
    "preview_mask",
    "preview_text_mask",
    "read_mask",
    "render_mask",
]
