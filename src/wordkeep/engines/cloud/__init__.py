"""在内存中生成蒙版、排布词语、换色并导出图像。

成图与换色
    generate_wordcloud 接收词语到权重的映射、WordCloudConfig 和可选的
    蒙版字节。配置指定字体、画布、词数上限、调色盘、倍率、背景和横排概率。
    返回的 WordCloudResult 包含 png 字节、实际宽高和 WordCloudLayout。
    rendered_words 给出实际排入的词，Placement 记录每个词的相对权重和位置。
    recolor_wordcloud(layout, colormap) 保留排版，返回新配色的成图。

蒙版与导出
    generate_text_mask 按文字、字体、画布和字形参数生成 TextMaskResult，
    其中包含蒙版 PNG 和各字的 TextMaskGlyph。layout_mask 使用指定蒙版
    排版。export_glyph_zip 按字形和输出倍率裁切成图，返回 ZIP 字节。
    list_colormaps 提供调色盘名称，colormap_samples 提供配色样本。
"""

from wordkeep.engines.cloud.glyph_export import export_glyph_zip
from wordkeep.engines.cloud.palette import colormap_samples, list_colormaps
from wordkeep.engines.cloud.render import (
    generate_wordcloud,
    layout_mask,
    recolor_wordcloud,
)
from wordkeep.engines.cloud.text_mask import (
    TextMaskGlyph,
    TextMaskResult,
    generate_text_mask,
)
from wordkeep.engines.cloud.types import (
    Placement,
    WordCloudConfig,
    WordCloudLayout,
    WordCloudResult,
    validate_scale,
)

__all__ = [
    "Placement",
    "TextMaskGlyph",
    "TextMaskResult",
    "WordCloudConfig",
    "WordCloudLayout",
    "WordCloudResult",
    "colormap_samples",
    "export_glyph_zip",
    "generate_text_mask",
    "generate_wordcloud",
    "layout_mask",
    "list_colormaps",
    "recolor_wordcloud",
    "validate_scale",
]
