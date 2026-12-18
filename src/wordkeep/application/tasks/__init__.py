"""调度单个工作台的前台任务，向调用方报告进度和具体结果。

TaskRunner.start 接收计算函数和结果提交函数，返回可订阅的 Operation。
传入 dispatch 后在后台计算，提交时由宿主把回调投递到所属线程。
task 是当前进度快照，current 是进行中的操作。等待确认时保留原任务号。

>>> jobs = TaskRunner()
>>> op = jobs.prompt("remove", Reason.CONFIRM_REPLACE)
>>> op.done
False
>>> jobs.settle(Status.CANCELLED) is op and op.done
True
>>> jobs.shutdown()
"""

from wordkeep.application.tasks.operations import Operation, Reason, Status, Task
from wordkeep.application.tasks.runner import Dispatch, TaskRunner

__all__ = ["Dispatch", "Operation", "Reason", "Status", "Task", "TaskRunner"]
