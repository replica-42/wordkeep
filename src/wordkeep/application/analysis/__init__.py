"""切换分析时段，调度主词频与年度关键词计算。

change_period 接收工作区、任务执行器和无参时段变更函数，返回 Operation。
图表时段或无日期筛选没有匹配原文时返回 EMPTY_SCOPE，参数无效时返回 INVALID_PERIOD。
手动设置起止日期允许空范围，提交分析时再检查该范围是否有原文。
范围、图表选择或回顾年份变化时通知宿主刷新。提交日期草稿时传 notify_if_unchanged=True，
即使时段相同也通知宿主结束编辑。
AnalysisCommands.analyze(annual=...) 同步输入，只给缺少统计的原文分词，再合并所选范围。
refresh(review=...) 对已覆盖的范围自动汇总，review=True 时也更新已展示的年度结果。
每次提交均校验请求版本，切换时段时只接收最后一次选择的汇总。
annual=True 时取回顾年份的全部记录。分批和并发由分词运行器管理。
工作台退出时调用 clear_cache 释放运行器资源。

>>> from datetime import date
>>> from pathlib import Path
>>> from wordkeep.application.tasks import Reason, TaskRunner
>>> from wordkeep.domain.sources import Document, DocumentOrigin, DocumentTime
>>> from wordkeep.domain.workspace import Workspace
>>> from wordkeep.engines.analysis import Post
>>> work, jobs = Workspace(), TaskRunner()
>>> origin = DocumentOrigin(Path("记录.jsonl"), line=1)
>>> record = Document(
...     Post("1", "夜读"), origin, timestamp=DocumentTime(date(2025, 3, 1))
... )
>>> work.replace_documents((record,))
>>> previous = work.timeline
>>> result = change_period(work, jobs, lambda: work.set_period("month", "4"))
>>> result.reason is Reason.EMPTY_SCOPE and work.timeline == previous
True
>>> jobs.shutdown()
"""

from wordkeep.application.analysis.commands import AnalysisCommands
from wordkeep.application.analysis.periods import change_period

__all__ = ["AnalysisCommands", "change_period"]
