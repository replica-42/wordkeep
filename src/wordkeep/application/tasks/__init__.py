"""调度单个工作台的前台任务，向调用方报告进度和具体结果。

TaskRunner.start 接收计算函数和结果提交函数，返回可订阅的 Operation。
计算函数接收取消事件和进度回调，按已完成数、总数报告进度。传入 dispatch
后在后台计算。宿主实现 Dispatch，接收无参回调并投递到所属线程执行。
task 返回 Task 进度快照或 None，current 是进行中的操作。等待确认时保留原任务号。
任务号由工作台标识和本地序号组成。cancel(task_id) 只取消匹配的运行中任务。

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
