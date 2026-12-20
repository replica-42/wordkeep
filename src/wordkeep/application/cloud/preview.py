"""在用户请求预览时，用内置样例词展示蒙版和配色效果。"""

import logging
from collections.abc import Callable
from functools import partial
from itertools import chain
from pathlib import Path
from threading import Event, Lock
from time import perf_counter, process_time, thread_time
from types import MappingProxyType

from wordkeep.application.cloud.sample_process import prepare_in_process
from wordkeep.engines.cloud import GlyphRenderer, layout_mask
from wordkeep.infrastructure.system import SystemFont, covering_font

logger = logging.getLogger(__name__)

type MaskLayoutKey = tuple[bytes, Path | None, tuple[SystemFont, ...]]


class MaskLayoutCache:
    """复用单个工作台最近一次的预览布局和字形，蒙版或字体变化时一起替换。"""

    def __init__(self) -> None:
        """为本工作台建立独立的锁和单项缓存。"""
        self._lock = Lock()
        self._key: MaskLayoutKey | None = None
        self._preview: GlyphRenderer | None = None
        self._generation = 0

    @classmethod
    def prepare(cls, key: MaskLayoutKey, cancelled: Event) -> MaskLayoutCache:
        """在一次性子进程中准备独立结果，由窗口决定是否接收这份缓存。"""
        cache = cls()
        cache._preview = prepare_in_process(partial(_sample_preview, *key), cancelled)
        cache._key = key
        return cache

    def matches(self, key: MaskLayoutKey) -> bool:
        """按蒙版内容与字体匹配，换色沿用同一份布局。"""
        with self._lock:
            return self._key == key

    def png(self, colormap: str) -> bytes | None:
        """只为已准备好的字形上色，无可用布局时保留轮廓。"""
        with self._lock:
            preview = self._preview
        return preview.png(colormap) if preview else None

    def get_or_create(
        self,
        mask: bytes,
        preferred: Path | None,
        fonts: tuple[SystemFont, ...],
        create: Callable[[], GlyphRenderer | None],
    ) -> GlyphRenderer | None:
        """供同步调用方查找或计算布局，只在读写缓存时持锁。

        调色盘只影响绘制。排版返回的 None 也会缓存，避免换色时反复尝试。
        """
        key = (mask, preferred, fonts)
        with self._lock:
            if self._key == key:
                logger.info("配色示例 缓存命中 有效布局=%s", self._preview is not None)
                return self._preview
            self._generation += 1
            generation = self._generation
        preview = create()
        with self._lock:
            if generation == self._generation:
                self._preview = preview
                self._key = key
        return preview

    def clear(self) -> None:
        """丢弃当前布局和匹配条件，使下次请求重新排版。"""
        with self._lock:
            self._generation += 1
            self._key = self._preview = None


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


def _sample_preview(
    mask: bytes, preferred: Path | None, fonts: tuple[SystemFont, ...]
) -> GlyphRenderer | None:
    """选择覆盖样例字的字体，准备可重复着色的蒙版布局和字形。"""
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
    started = perf_counter()
    font = covering_font(paths, SAMPLE_CHARACTERS)
    selected = perf_counter()
    if font is None:
        logger.info("配色示例 无可用字体 字体检查=%.1fms", (selected - started) * 1000)
        return None
    try:
        # CPU 时间与排版耗时取同一区间，排除字体筛选和后续字形绘制。
        process_start, thread_start = process_time(), thread_time()
        # 仅预览时重复样例词以填充细窄笔画，正式成图使用原文词频。
        layout = layout_mask(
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
        placed = perf_counter()
        logger.log(
            logging.WARNING if placed - started >= 1 else logging.INFO,
            "配色示例 缓存未命中 画布=%dx%d 词数=%d 字体检查=%.1fms 排版=%.1fms "
            "进程CPU=%.1fms 线程CPU=%.1fms",
            layout.width,
            layout.height,
            len(layout.placements),
            (selected - started) * 1000,
            (placed - selected) * 1000,
            (process_time() - process_start) * 1000,
            (thread_time() - thread_start) * 1000,
        )
        return GlyphRenderer(layout)
    except (OSError, Image.DecompressionBombError, ValueError) as exc:
        logger.info("配色示例 无法生成预览 原因=%s", type(exc).__name__)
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

    同一工作台切换配色时复用 cache 中的布局和字形。没有合适的字体、蒙版
    无法读取或放不下样例词时返回 None。
    """
    preview = cache.get_or_create(
        mask, font_path, fonts, lambda: _sample_preview(mask, font_path, fonts)
    )
    return None if preview is None else preview.png(colormap)
