"""切换分析时段，调度主词频与年度关键词计算。

change_period 接收工作区、任务执行器和时段变更函数，返回 Operation。
AnalysisCommands.analyze(annual=..., force=...) 同步输入，按范围复用已有
结果或启动分析。annual 指定年度回顾，force 跳过缓存。
工作台退出时调用 clear_cache 释放运行器资源。
"""

from wordkeep.application.analysis.commands import AnalysisCommands
from wordkeep.application.analysis.periods import change_period

__all__ = ["AnalysisCommands", "change_period"]
