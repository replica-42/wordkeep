"""提供 Qt 线程投递、图像、平台信息与本地文档。

InstanceLock 按配置目录识别桌面实例。
Dispatcher.post 将后台操作交回窗口线程。Images 供 QML 按名称读取预览图。
calendar、keyword_layout 和 narrative 投影年度统计，render_card 生成分享卡。
destination、export_path 与 save_export 处理保存对话框和分享卡文件。
"""

from wordkeep.qt.adapters.about import LINKS, import_prompt, license_files, product_info
from wordkeep.qt.adapters.annual import (
    calendar,
    keyword_layout,
    narrative,
    reading_family,
    render_card,
)
from wordkeep.qt.adapters.background import Previews
from wordkeep.qt.adapters.dispatch import Dispatcher
from wordkeep.qt.adapters.images import Images, destination, export_path, save_export
from wordkeep.qt.adapters.instance import InstanceLock

__all__ = [
    "Previews",
    "InstanceLock",
    "Dispatcher",
    "LINKS",
    "product_info",
    "import_prompt",
    "license_files",
    "calendar",
    "narrative",
    "keyword_layout",
    "reading_family",
    "render_card",
    "Images",
    "destination",
    "export_path",
    "save_export",
]
