"""组织主词频和年度关键词的输入同步、缓存命中与后台推理。"""

from wordkeep.application.settings import Preferences, sync_inputs
from wordkeep.application.tasks import Operation, Reason, TaskRunner
from wordkeep.domain.workspace import Workspace
from wordkeep.engines.analysis import AnalysisResult, AnalysisRunner


class AnalysisCommands:
    """同一个工作区共用一台运行器和一份按有序原文匹配的分析缓存。"""

    def __init__(
        self,
        work: Workspace,
        preferences: Preferences,
        jobs: TaskRunner,
        runner: AnalysisRunner,
    ) -> None:
        """由宿主注入运行器，便于复用标注器并统一释放。"""
        self._work = work
        self._preferences = preferences
        self._jobs = jobs
        self._runner = runner

    def analyze(self, *, annual: bool, force: bool) -> Operation:
        """先同步文件设置，再按目标范围复用已有结果或调度实际推理。"""
        w, jobs = self._work, self._jobs
        try:
            inputs = sync_inputs(w, self._preferences)
            request = w.request(annual=annual)
        except (ValueError, OSError) as exc:
            return jobs.fail(exc)

        if not force:
            if (w.review_result if annual else w.current_analysis) is not None:
                return Operation()
            if (cached := w.lookup(request)) is not None:
                w.accept_analysis(request, cached)
                jobs.error = ""
                jobs.changed.emit()
                return Operation()

        def accept(result: AnalysisResult) -> Reason | None:
            """重新读取分析条件，只有请求仍然有效时才接收推理结果。"""
            # 分析期间用户可能在外部改写词表，另一次请求也可能切换了来源。
            sync_inputs(w, self._preferences)
            if not w.matches(request):
                return Reason.REVISION_CHANGED
            w.accept_analysis(request, result)
            return None

        return jobs.start(
            "annual" if annual else "analyze",
            lambda stop, report: self._runner.analyze(
                request.posts,
                config=inputs.config,
                word_lists=inputs.lists.words,
                batch_size=inputs.batch_size,
                cancelled=stop,
                on_progress=report,
            ),
            accept,
        )

    def clear_cache(self) -> None:
        """清空工作区分析缓存并释放本地标注器。"""
        self._work.clear_cache()
        self._runner.clear_cache()
