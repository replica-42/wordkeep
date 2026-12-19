"""描述词云排版、蒙版和已生成图片的有效性。

Layout(settings, mask) 接收普通画布参数 CloudSettings 和可选的 Mask。
canvas 给出缩放前的有效尺寸，应用蒙版时采用蒙版的宽高。设置字体后调用
config() 返回引擎所需的 WordCloudConfig，文字蒙版用透明背景，其余用白底。

TextMaskSettings 记录文字、字体、尺寸、字号和粗斜体选项。font_size 为
None 时自动适配。Mask.from_text(recipe, image) 将确认过的配方与预览绑定，
Mask.font_size 给出实际试排字号，glyphs 保留逐字导出所需的字形坐标。

>>> Layout(CloudSettings(width=640, height=320)).canvas
(640, 320)
"""

from wordkeep.domain.cloud.layout import CloudSettings, Layout, Mask, TextMaskSettings

__all__ = [
    "CloudSettings",
    "Layout",
    "Mask",
    "TextMaskSettings",
]
