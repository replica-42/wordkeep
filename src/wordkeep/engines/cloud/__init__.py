"""在内存中生成蒙版、排布词语、换色并导出图像。

成图与换色
    generate_wordcloud 接收词语到正整数词频的映射、WordCloudConfig 和可选的
    蒙版字节。配置指定字体、画布、词数上限、调色盘、倍率、背景和横排概率。
    提供 mask 时使用图片尺寸作为画布，纯白和全透明处留空。通过 seed 固定
    随机种子，可在相同条件下复现排版。
    返回的 WordCloudResult 包含 png 字节、实际宽高和 WordCloudLayout。
    rendered_words 给出实际排入的词，Placement 记录每个词的相对权重和位置。
    row、column 使用缩放前的像素坐标。validate_scale(value) 将合法倍率转为
    1 至 4 的浮点数。WordCloud 提供排版，Matplotlib 取色，Pillow 绘制成图。
    recolor_wordcloud(layout, colormap) 保留排版并返回新配色的成图。
    连续换色时传入上次结果的 renderer 即可复用灰度字形。

蒙版与导出
    generate_text_mask 按文字、字体、画布和字形参数生成 TextMaskResult，
    其中包含蒙版 PNG 和各字的 TextMaskGlyph。layout_mask 在限制最长边的蒙版
    上试排，返回 WordCloudLayout。repeat=True 允许重复放置样例词。
    GlyphRenderer(layout) 为该布局准备灰度字形，调用 png(colormap) 直接着色，
    返回 PNG 字节。后续换色复用字形，无需再次加载字体。
    export_glyph_zip(png, glyphs, scale) 按字形和成图倍率裁切，返回 ZIP 字节。
    list_colormaps 提供调色盘名称，colormap_samples 提供配色样本。
"""

from wordkeep.engines.cloud.glyph_export import export_glyph_zip
from wordkeep.engines.cloud.glyphs import GlyphRenderer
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
    MAX_SCALE,
    Placement,
    WordCloudConfig,
    WordCloudLayout,
    WordCloudResult,
    validate_scale,
)

__all__ = [
    "MAX_SCALE",
    "GlyphRenderer",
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
