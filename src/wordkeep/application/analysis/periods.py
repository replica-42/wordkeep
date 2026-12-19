"""将领域层的时段校验结果转换为操作状态和刷新通知。"""

from collections.abc import Callable

from wordkeep.application.tasks import Operation, Reason, TaskRunner
from wordkeep.domain.sources import EmptyPeriodError
from wordkeep.domain.workspace import Workspace


def change_period(
    workspace: Workspace,
    jobs: TaskRunner,
    change: Callable[[], None],
    *,
    notify_if_unchanged: bool = False,
) -> Operation:
    """执行一次时段或回顾年份变更，时间轴变化或结束同范围的草稿时通知宿主。"""
    previous = (workspace.scope, workspace.selection, workspace.review_year)
    try:
        change()
    except EmptyPeriodError:
        return Operation.blocked(Reason.EMPTY_SCOPE)
    except TypeError, ValueError:
        return Operation.blocked(Reason.INVALID_PERIOD)
    if notify_if_unchanged or previous != (
        workspace.scope,
        workspace.selection,
        workspace.review_year,
    ):
        jobs.changed.emit()
    return Operation()
