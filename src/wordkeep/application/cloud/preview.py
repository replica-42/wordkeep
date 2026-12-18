"""在用户请求预览时，用内置样例词展示蒙版和配色效果。"""

from collections.abc import Callable
from itertools import chain
from pathlib import Path
from threading import Lock
from types import MappingProxyType

from wordkeep.engines.cloud import WordCloudLayout, layout_mask, recolor_wordcloud
from wordkeep.infrastructure.system import SystemFont, covering_font


class MaskLayoutCache:
    """复用单个工作台的预览布局，蒙版或字体变化时重新排版。"""

    def __init__(self) -> None:
        """为本工作台建立独立的锁和单项缓存。"""
        self._lock = Lock()
        self._key: tuple[bytes, Path | None, tuple[SystemFont, ...]] | None = None
        self._layout: WordCloudLayout | None = None

    def get_or_create(
        self,
        mask: bytes,
        preferred: Path | None,
        fonts: tuple[SystemFont, ...],
        create: Callable[[], WordCloudLayout | None],
    ) -> WordCloudLayout | None:
        """按蒙版、首选字体和候选字体查找布局，未命中时在锁内执行 create。

        调色盘只影响绘制。排版返回的 None 也会缓存，避免换色时反复尝试。
        """
        key = (mask, preferred, fonts)
        with self._lock:
            if self._key != key:
                self._layout = create()
                self._key = key
            return self._layout

    def clear(self) -> None:
        """丢弃当前布局和匹配条件，使下次请求重新排版。"""
        with self._lock:
            self._key = self._layout = None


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
