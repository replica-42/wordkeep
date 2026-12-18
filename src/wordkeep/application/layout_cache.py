"""为单个工作台缓存最近一次蒙版预览的布局。"""

from collections.abc import Callable
from pathlib import Path
from threading import Lock

from wordkeep.engines.cloud import WordCloudLayout
from wordkeep.infrastructure.system import SystemFont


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
