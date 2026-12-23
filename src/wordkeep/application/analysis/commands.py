"""调度逐篇分词和范围汇总，主词频与年度回顾共用一份统计。"""

from collections.abc import Callable
from threading import Event

from wordkeep.application.settings import Preferences, sync_inputs
from wordkeep.application.tasks import Operation, Reason, Status, TaskRunner
from wordkeep.domain.analysis import AnalysisRequest
from wordkeep.domain.workspace import Workspace
from wordkeep.engines.analysis import (
    AnalysisResult,
    AnalysisRunner,
    DocumentStatistics,
    aggregate,
)

type Statistics = dict[str, DocumentStatistics]
type Progress = Callable[[int, int], None]


def _summarize(
    request: AnalysisRequest, rows: Statistics, stop: Event
) -> AnalysisResult:
    """按请求的原文顺序合并，追加或补算后仍以原文顺序决定例句次序。"""
    return aggregate(
        rows,
        request.inputs.config,
        word_lists=request.inputs.lists.words,
        cancelled=stop,
    )


class AnalysisCommands:
    """只有显式分析会运行分词模型。自动刷新只读已完成的逐篇统计。"""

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

    def analyze(self, *, annual: bool) -> Operation:
        """在一次任务中补齐所选范围，再将新统计和完整词频一起交付。"""
        w, jobs = self._work, self._jobs
        try:
            inputs = sync_inputs(w, self._preferences)
            request = w.request(annual=annual)
        except (ValueError, OSError) as exc:
            return jobs.fail(exc)

        if (w.review_result if annual else w.current_analysis) is not None:
            return Operation()
        if (cached := w.lookup(request)) is not None:
            w.accept_analysis(request, cached)
            jobs.error = ""
            jobs.changed.emit()
            return Operation()

        existing = w.statistics_for(request)
        missing = tuple(post for post in request.posts if post.id not in existing)

        def compute(stop: Event, report: Progress) -> tuple[Statistics, AnalysisResult]:
            """空篇也保留条目，范围已覆盖时跳过标注器。"""
            added = (
                self._runner.analyze_documents(
                    missing,
                    config=inputs.config,
                    word_lists=inputs.lists.words,
                    cancelled=stop,
                    on_progress=report,
                )
                if missing
                else {}
            )
            # 全新分析与完整命中都已有正确顺序，部分补算才需要重新交织。
            if existing and added:
                rows = {
                    p.id: existing[p.id] if p.id in existing else added[p.id]
                    for p in request.posts
                }
            else:
                rows = existing or added
            return added, _summarize(request, rows, stop)

        def accept(value: tuple[Statistics, AnalysisResult]) -> Reason | None:
            """分词期间词表可能在外部更新，版本过期时整批丢弃。"""
            sync_inputs(w, self._preferences)
            if not w.matches(request):
                return Reason.REVISION_CHANGED
            added, result = value
            w.accept_analysis(request, result, added=added)
            return None

        op = jobs.start("annual" if annual else "analyze", compute, accept)
        if not annual:
            return op

        def refresh_main() -> None:
            """年度分析期间允许选择月份，交付时只汇总最新的主范围。"""
            if op.done:
                disconnect()
                if op.status == Status.SUCCEEDED:
                    self.refresh()

        disconnect = op.changed.connect(refresh_main)
        refresh_main()
        return op

    def refresh(self, *, review: bool = False) -> Operation:
        """汇总已覆盖的主范围。设置或移除影响已展示的年度时同步刷新年度。"""
        w, jobs = self._work, self._jobs
        if jobs.closing or jobs.current or not w.inputs:
            return Operation()
        targets: list[tuple[AnalysisRequest, Statistics]] = []
        for annual in (False, True):
            if annual:
                if not review or not w.timeline or w.review_result is not None:
                    continue
            elif (
                not w.visible_documents
                or w.current_analysis is not None
                or (w.review_result is None and w.missing_count)
            ):
                continue
            request = w.request(annual=annual)
            if (other := w.lookup(request)) is not None:
                w.accept_analysis(request, other)
                jobs.changed.emit()
                continue
            rows = w.statistics_for(request)
            if len(rows) == len(request.posts):
                targets.append((request, rows))
        if not targets:
            return Operation()

        def compute(stop: Event, report: Progress) -> list[AnalysisResult]:
            """只访问任务快照，两个范围完全重合时复用同一结果。"""
            results: list[AnalysisResult] = []
            for request, rows in targets:
                if results and request.posts == targets[0][0].posts:
                    results.append(results[0])
                else:
                    results.append(_summarize(request, rows, stop))
            return results

        def accept(results: list[AnalysisResult]) -> Reason | None:
            """汇总与分词遵循相同的输入校验，避免旧选择回写。"""
            sync_inputs(w, self._preferences)
            if not all(w.matches(request) for request, _ in targets):
                return Reason.REVISION_CHANGED
            for (request, _), result in zip(targets, results, strict=True):
                w.accept_analysis(request, result)
            return None

        # 同时刷新年度的任务需提交两个范围，普通时段汇总可被下次选择取代。
        kind = "recount" if any(r.annual for r, _ in targets) else "aggregate"
        return jobs.start(kind, compute, accept)

    def clear_cache(self) -> None:
        """清空逐篇统计并释放本地标注器。"""
        self._work.clear_cache()
        self._runner.clear_cache()
