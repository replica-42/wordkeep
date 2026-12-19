"""限制单个工作台中的分析缓存容量。"""

from collections import OrderedDict
from collections.abc import Iterable

from wordkeep.engines.analysis import AnalysisResult, Post


class AnalysisCache:
    """共享最近八组有序原文的结果，包括未筛出词语的结果。

    >>> cache = AnalysisCache()
    >>> posts = (Post("a", "读书"), Post("b", "散步"))
    >>> cache.remember(posts, AnalysisResult((), 2, 2))
    >>> cache.lookup(posts).terms
    ()
    >>> cache.lookup(posts[::-1]) is None
    True
    >>> cache.retain(posts[:1])
    >>> cache.lookup(posts) is None
    True
    """

    def __init__(self) -> None:
        """每个实例只服务于一个工作区。"""
        self._results: OrderedDict[tuple[Post, ...], AnalysisResult] = OrderedDict()

    def lookup(self, posts: tuple[Post, ...]) -> AnalysisResult | None:
        """按原文顺序匹配，命中后更新最近使用顺序。"""
        # 同一年度与自定义日期可能覆盖完全相同的原文，例句顺序也必须相同。
        result = self._results.get(posts)
        if result is not None:
            self._results.move_to_end(posts)
        return result

    def remember(self, posts: tuple[Post, ...], result: AnalysisResult) -> None:
        """替换同一输入的旧结果，超出容量时淘汰最久未使用的一组。"""
        self._results[posts] = result
        self._results.move_to_end(posts)
        if len(self._results) > 8:
            self._results.popitem(last=False)

    def retain(self, posts: Iterable[Post]) -> None:
        """移除原文后，只保留输入仍全部存在的缓存，查询时继续按完整顺序匹配。"""
        if not self._results:
            return
        remaining = set(posts)
        for group in tuple(self._results):
            if not remaining.issuperset(group):
                del self._results[group]

    def clear(self) -> None:
        """释放缓存持有的正文和统计结果。"""
        self._results.clear()
