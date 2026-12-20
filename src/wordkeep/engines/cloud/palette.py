"""为预览和正式成图提供统一的 Matplotlib 配色方案。"""

from collections.abc import Callable
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from random import Random

# 按排版顺序固定每个词的取色位置，切回同一调色盘时还原原色。
RECOLOR_SEED = 17


def list_colormaps() -> tuple[str, ...]:
    """按名称升序列出当前可用的 Matplotlib 调色盘。"""
    from matplotlib import colormaps

    return tuple(sorted(colormaps))


def colormap_samples(names: tuple[str, ...]) -> dict[str, list[str]]:
    """从每个调色盘等距取 12 个色值，包含两端，供配色选择器预览。

    >>> colors = colormap_samples(("gray",))["gray"]
    >>> len(colors), colors[0], colors[-1]
    (12, '#000000', '#ffffff')
    """
    from matplotlib import colormaps
    from matplotlib.colors import to_hex

    previews = {}
    for name in names:
        palette = colormaps[name]
        previews[name] = [to_hex(palette(step / 11)) for step in range(12)]
    return previews


def palette_color_func(name: str) -> Callable[..., tuple[int, ...]]:
    """创建词云取色函数，按排版器传入的随机状态采样 RGB 颜色。"""
    from matplotlib import colormaps

    if name not in colormaps:
        raise ValueError(f"unknown colormap: {name}")
    palette = colormaps[name]

    def color(
        *_args: object, random_state: Random, **_kwargs: object
    ) -> tuple[int, ...]:
        """使用调用方的随机状态采样调色盘，返回八位 RGB 三元组。"""
        return tuple(
            round(component * 255)
            for component in palette(random_state.uniform(0, 1))[:3]
        )

    return color
