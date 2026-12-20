"""组织词云排版、蒙版预览、生成和导出。

CloudCommands 从当前工作区读取词频和排版，生成与导出返回 Operation。
正式生成和重新排版各使用一次性进程，取消或关闭工作台时终止该进程。
子进程只返回 PNG 和布局。首次换色在工作线程准备字形，后续随当前成图复用。
SavedLayout.capture(workspace) 提取普通排版与已应用的文字蒙版配方。
WorkspaceStore(profile).read() 返回 SavedLayout。save(state, *sections)
可指定 "cloud" 或 "mask" 分区，省略分区名时保存两者。
load_resources(profile) 返回 CloudResources，包含字体元组和按调色盘名称
索引的预览色值。
apply_resources 用已发现的字体和配色补齐工作区默认选项。

prepare_mask(value) 根据输入类型调用以下两种方法。
read_mask(path) 读取图片，render_mask(recipe) 绘制文字，两者均返回 Mask。
preview_text_mask 返回文字试排结果，包含实际字号和最大字号。
preview_mask 接收蒙版字节、首选字体、候选字体和调色盘，返回 PNG 字节，
无法排版时返回 None。传入同一个 MaskLayoutCache 可在换色时复用布局和字形。
桌面端将蒙版字节、首选字体和候选字体组成 MaskLayoutKey，后台调用
MaskLayoutCache.prepare(key, cancelled) 在一次性进程排版。窗口接收当前请求
返回的缓存后，调用 png(colormap) 绘制最新配色。

>>> from pathlib import Path
>>> from tempfile import TemporaryDirectory
>>> from wordkeep.domain.cloud import CloudSettings
>>> with TemporaryDirectory() as folder:
...     store = WorkspaceStore(Path(folder))
...     store.save(SavedLayout(CloudSettings(width=720, height=360)), "cloud")
...     saved = store.read()
...     saved.cloud.width, saved.cloud.height, saved.mask
(720, 360, None)
"""

from wordkeep.application.cloud.commands import CloudCommands
from wordkeep.application.cloud.layout import SavedLayout, WorkspaceStore
from wordkeep.application.cloud.masks import (
    prepare_mask,
    preview_text_mask,
    read_mask,
    render_mask,
)
from wordkeep.application.cloud.preview import (
    MaskLayoutCache,
    MaskLayoutKey,
    preview_mask,
)
from wordkeep.application.cloud.resources import (
    CloudResources,
    apply_resources,
    load_resources,
)

__all__ = [
    "CloudCommands",
    "MaskLayoutCache",
    "MaskLayoutKey",
    "SavedLayout",
    "WorkspaceStore",
    "apply_resources",
    "CloudResources",
    "load_resources",
    "prepare_mask",
    "preview_mask",
    "preview_text_mask",
    "read_mask",
    "render_mask",
]
