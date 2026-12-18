"""将领域层的时段校验结果转换为操作状态和刷新通知。"""

from collections.abc import Callable

from wordkeep.application.tasks import Operation, Reason, TaskRunner
from wordkeep.domain.sources import EmptyPeriodError
from wordkeep.domain.workspace import Workspace


def change_period(
    workspace: Workspace, jobs: TaskRunner, change: Callable[[], None]
) -> Operation:
    """执行一次时段或回顾年份变更，仅当时间轴改变时通知宿主。"""
    previous = workspace.timeline
    try:
        change()
    except EmptyPeriodError:
        return Operation.blocked(Reason.EMPTY_SCOPE)
    except TypeError, ValueError:
        return Operation.blocked(Reason.INVALID_PERIOD)
    if previous != workspace.timeline:
        jobs.changed.emit()
    return Operation()
