"""描述词云排版、蒙版和已生成图片的有效性。

Layout(settings, mask) 接收 CloudSettings 和可选的 Mask。canvas 给出
实际画布，config() 返回引擎使用的参数。TextMaskSettings 记录文字配方。
工作区仅保留符合当前排版和分析条件的成图。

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
