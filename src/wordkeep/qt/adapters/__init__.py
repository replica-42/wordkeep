"""提供 Qt 线程投递、图像、平台信息与本地文档。

窗口与预览
    InstanceLock 按配置目录识别桌面实例。Dispatcher.post 将回调交回窗口线程。
    Previews.submit(name, build, display, failed) 在后台调用 build(stop)，
    每个名称只交付最新请求的结果或错误。文字试排独立执行，示例排版允许
    新进程与旧进程的回收重叠。idle 表示当前结果已交付或取消，drained
    表示后台任务已全部退出。close 撤销请求，shutdown 在窗口销毁前回收线程。
    Images 供 QML 按名称读取预览图。

年度回顾与分享
    reading_family() 在 Qt 应用内注册思源宋体 CN 并返回字体族名。
    reading_font(size, bold=False) 按像素字号和字重创建同族字体。
    calendar 和 keyword_layout 返回日历与关键词布局数据，narrative 返回回顾富文本。
    CARD_THEMES 按展示顺序提供插画与主色、强调色。
    render_card 按所选主题绘制 900 × 1350 的 QImage，subject 指定标题与正文中
    的称呼，留空时使用「我」。原文摘句保留原有称呼。
    destination(filename) 提供保存对话框的初始 QUrl。export_path(path, suffix)
    按小写扩展名补齐文件名，save_export(path, data) 将分享卡写入 PNG 文件。

应用信息
    product_info() 返回应用、平台、Qt 版本和 LINKS 中的支持链接。
    FEEDBACK_EMAIL 是邮件反馈和复制邮箱共用的收件地址。
    license_files() 按名称提供本地许可文件路径。
"""

from wordkeep.qt.adapters.about import (
    FEEDBACK_EMAIL,
    LINKS,
    app_version,
    license_files,
    product_info,
)
from wordkeep.qt.adapters.annual import (
    calendar,
    keyword_layout,
    narrative,
    render_card,
)
from wordkeep.qt.adapters.background import Previews
from wordkeep.qt.adapters.card_art import CARD_THEMES
from wordkeep.qt.adapters.dispatch import Dispatcher
from wordkeep.qt.adapters.fonts import reading_family, reading_font
from wordkeep.qt.adapters.images import Images, destination, export_path, save_export
from wordkeep.qt.adapters.instance import InstanceLock

__all__ = [
    "CARD_THEMES",
    "Previews",
    "InstanceLock",
    "Dispatcher",
    "FEEDBACK_EMAIL",
    "LINKS",
    "app_version",
    "product_info",
    "license_files",
    "calendar",
    "narrative",
    "keyword_layout",
    "reading_family",
    "reading_font",
    "render_card",
    "Images",
    "destination",
    "export_path",
    "save_export",
]
