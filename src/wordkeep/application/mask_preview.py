"""在用户请求预览时，用内置样例词展示蒙版和配色效果。"""

from itertools import chain
from pathlib import Path
from types import MappingProxyType

from wordkeep.engines.cloud import WordCloudLayout, layout_mask, recolor_wordcloud
from wordkeep.infrastructure.fonts import SystemFont, covering_font
from wordkeep.infrastructure.layout_cache import MaskLayoutCache

PREVIEW_MAX_SIDE = 768
PREVIEW_MAX_WORDS = 864

SAMPLE_WORDS = (
    "日常",
    "散步",
    "山谷",
    "海边",
    "月光",
    "大街",
    "午后",
    "雨声",
    "书店",
    "电影",
    "写字",
    "咖啡",
    "黄昏",
    "晚风",
    "日落",
    "云朵",
    "展览",
    "远方",
    "窗台",
    "微笑",
    "慢跑",
    "远足",
    "摘星",
    "夜晚",
    "早晨",
    "雪花",
    "夏天",
    "草地",
    "阳光",
    "小巷",
    "树影",
    "城市",
)
SAMPLE_COUNTS = MappingProxyType(
    {word: len(SAMPLE_WORDS) - i for i, word in enumerate(SAMPLE_WORDS)}
)
SAMPLE_CHARACTERS = frozenset("".join(SAMPLE_WORDS))
CHINESE_FONT_HINTS = (
    "pingfang",
    "songti",
    "yahei",
    "simsun",
    "noto sans cjk",
    "noto serif cjk",
    "source han",
    "hiragino sans gb",
    "msyh",
    "微软雅黑",
    "宋体",
    "苹方",
    "思源",
)


def _sample_layout(
    mask: bytes, preferred: Path | None, fonts: tuple[SystemFont, ...]
) -> WordCloudLayout | None:
    """优先使用指定字体，再从常用中文字体中查找覆盖全部样例字的字体。"""
    from PIL import Image

    candidates = (
        font.path
        for font in fonts
        if any(
            hint in f"{font.name} {font.path.name}".casefold()
            for hint in CHINESE_FONT_HINTS
        )
    )
    paths = chain((preferred,) if preferred is not None else (), candidates)
    font = covering_font(paths, SAMPLE_CHARACTERS)
    if font is None:
        return None
    try:
        # 仅预览时重复样例词以填充细窄笔画，正式成图使用原文词频。
        return layout_mask(
            SAMPLE_COUNTS,
            mask,
            font,
            max_side=PREVIEW_MAX_SIDE,
            max_words=PREVIEW_MAX_WORDS,
            max_font_size=42,
            margin=0,
            repeat=True,
            prefer_horizontal=1,
            seed=42,
        )
    except OSError, Image.DecompressionBombError, ValueError:
        return None


def preview_mask(
    mask: bytes,
    font_path: Path | None,
    fonts: tuple[SystemFont, ...],
    colormap: str,
    *,
    cache: MaskLayoutCache,
) -> bytes | None:
    """按指定配色绘制样例词，返回预览 PNG 字节。

    同一工作台切换配色时复用 cache 中的布局。没有合适的字体、蒙版
    无法读取或放不下样例词时返回 None。
    """
    layout = cache.get_or_create(
        mask, font_path, fonts, lambda: _sample_layout(mask, font_path, fonts)
    )
    return None if layout is None else recolor_wordcloud(layout, colormap).png
