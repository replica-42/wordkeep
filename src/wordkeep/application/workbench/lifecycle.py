"""退出工作台时处理任务取消和资源清理。"""

from wordkeep.application.tasks import Operation, Reason, Status
from wordkeep.application.workbench.bootstrap import Workbench


def request_close(work: Workbench, confirmation: Reason | None) -> Operation:
    """检查当前确认事项，有任务时取消并等待任务完成。"""
    jobs = work.jobs
    if jobs.closing:
        return Operation.blocked(Reason.CLOSING)
    if reason := confirmation:
        return Operation.blocked(reason)
    if jobs.current is None:
        shutdown(work)
        return Operation()
    current = jobs.current
    closing = Operation(Status.RUNNING, kind="close")

    def stopped() -> None:
        """等待当前操作结束，解除订阅并在资源释放后完成关闭操作。"""
        if current.done:
            disconnect()
            shutdown(work)
            closing.update(Status.SUCCEEDED)

    disconnect = current.changed.connect(stopped)
    jobs.begin_close()
    return closing


def shutdown(work: Workbench) -> None:
    """清理导入确认，等待任务退出后释放模型与分析缓存。"""
    if work.jobs.closed:
        return
    work.sources.confirmation.clear()
    work.jobs.shutdown()
    work.analysis.clear_cache()
