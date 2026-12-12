"""Run whole-sentence batches in ExecuTorch workers scoped to one analysis."""

import logging
import os
from collections.abc import Callable, Iterable, Sequence
from concurrent.futures import (
    FIRST_COMPLETED,
    CancelledError,
    ProcessPoolExecutor,
    wait,
)
from concurrent.futures.process import BrokenProcessPool
from dataclasses import replace
from multiprocessing import get_context, parent_process
from multiprocessing.process import BaseProcess
from pathlib import Path
from threading import Event, Lock, Thread
from typing import TYPE_CHECKING

from wordkeep_backend.core.analysis import (
    AnalysisProgressCallback,
    AnalysisResult,
    Post,
    TextAnalyzer,
)
from wordkeep_backend.core.config import AnalysisConfig
from wordkeep_backend.core.wordlists import WordSets

if TYPE_CHECKING:
    from wordkeep_backend.core.analysis import AnnotatedSentence
    from wordkeep_backend.core.hanlp_backend import HanLPAnnotator

logger = logging.getLogger(__name__)


def check_cancelled(cancelled: Event) -> None:
    if cancelled.is_set():
        raise CancelledError


class _Model:
    def __init__(self) -> None:
        self.home: Path | None = None
        self.annotator: HanLPAnnotator | None = None

    def annotate(
        self,
        config: AnalysisConfig,
        sentences: Sequence[str],
        dictionary: frozenset[str],
    ) -> list[AnnotatedSentence]:
        if self.annotator is None or config.hanlp_home != self.home:
            from wordkeep_backend.core.hanlp_backend import HanLPAnnotator

            try:
                self.annotator = HanLPAnnotator(config)
            except ModuleNotFoundError as error:
                if error.name == "executorch":
                    raise RuntimeError(
                        "缺少 ExecuTorch 运行库，请按项目 README 安装。"
                    ) from error
                raise
            self.home = config.hanlp_home
        return self.annotator.annotate(sentences, dictionary)


def _watch_parent() -> None:
    # The desktop may terminate its RPC worker while it still owns a pool.
    parent = parent_process()
    if parent is not None:
        Thread(target=_exit_after_parent, args=(parent,), daemon=True).start()


def _exit_after_parent(parent: BaseProcess) -> None:
    parent.join()
    os._exit(0)


_worker_model = _Model()


def _annotate_in_worker(
    config: AnalysisConfig, sentences: Sequence[str], dictionary: frozenset[str]
) -> list[AnnotatedSentence]:
    return _worker_model.annotate(config, sentences, dictionary)


class AnalysisRunner:
    """Dispatch analyses through a pool that is released after each run."""

    def __init__(self, workers: int | None = None) -> None:
        # XNNPACK encoding also uses native threads, so budget only part of the CPU
        # count for worker processes.
        cpus = os.process_cpu_count() or 1
        default_workers = min(16, max(1, cpus * 2 // 3))
        self.workers = default_workers if workers is None else max(1, workers)
        self._local_model = _Model()
        self._pool: ProcessPoolExecutor | None = None
        self._can_spawn = True
        self._analysis_lock = Lock()

    def clear_cache(self) -> None:
        with self._analysis_lock:
            self._local_model = _Model()
            self._can_spawn = True

    def analyze(
        self,
        config: AnalysisConfig,
        posts: tuple[Post, ...],
        cancelled: Event,
        *,
        on_progress: AnalysisProgressCallback | None = None,
        word_lists: WordSets | None = None,
    ) -> AnalysisResult:
        check_cancelled(cancelled)
        return self.prepare(config, cancelled, word_lists=word_lists).analyze(
            posts, on_progress=on_progress
        )

    def prepare(
        self,
        config: AnalysisConfig,
        cancelled: Event,
        *,
        word_lists: WordSets | None = None,
    ) -> TextAnalyzer:
        workers = self.workers if self._can_spawn else 1
        dispatch = replace(config, batch_size=workers * config.batch_size)
        return _ParallelAnalyzer(self, dispatch, config, cancelled, word_lists)

    def _annotate(
        self,
        config: AnalysisConfig,
        sentences: Sequence[str],
        dictionary: frozenset[str],
        cancelled: Event,
        advance: Callable[[int], None],
    ) -> list[AnnotatedSentence]:
        check_cancelled(cancelled)
        step = config.batch_size
        batches = [
            sentences[start : start + step] for start in range(0, len(sentences), step)
        ]
        # Keep the original batches so encoding, annotation and example order agree.
        enough_work = len(batches) > 1 and len(sentences) >= min(
            64, step * self.workers
        )
        if (
            self._can_spawn
            and self.workers > 1
            and (self._pool is not None or enough_work)
        ):
            results = self._annotate_parallel(
                config, batches, dictionary, cancelled, advance
            )
            if results is not None:
                return results

        local: list[AnnotatedSentence] = []
        for batch in batches:
            check_cancelled(cancelled)
            local.extend(self._local_model.annotate(config, batch, dictionary))
            advance(len(batch))
        check_cancelled(cancelled)
        return local

    def _annotate_parallel(
        self,
        config: AnalysisConfig,
        batches: Sequence[Sequence[str]],
        dictionary: frozenset[str],
        cancelled: Event,
        advance: Callable[[int], None],
    ) -> list[AnnotatedSentence] | None:
        try:
            if self._pool is None:
                self._pool = ProcessPoolExecutor(
                    max_workers=self.workers,
                    mp_context=get_context("spawn"),
                    initializer=_watch_parent,
                )
            futures = {
                self._pool.submit(_annotate_in_worker, config, batch, dictionary): index
                for index, batch in enumerate(batches)
            }
        except OSError:
            self._close_pool(terminate=True)
            self._can_spawn = False
            logger.warning(
                "Cannot start analysis workers; using local inference", exc_info=True
            )
            return None
        except BrokenProcessPool as error:
            self._close_pool(terminate=True)
            raise RuntimeError("分析进程意外退出，请重试。") from error

        results: list[list[AnnotatedSentence]] = [[] for _ in batches]
        pending = set(futures)
        try:
            while pending:
                done, pending = wait(pending, timeout=0.05, return_when=FIRST_COMPLETED)
                check_cancelled(cancelled)
                for future in done:
                    index = futures[future]
                    results[index] = future.result()
                    advance(len(batches[index]))
        except Exception as error:
            self._close_pool(terminate=True)
            if isinstance(error, BrokenProcessPool):
                raise RuntimeError("分析进程意外退出，请重试。") from error
            raise
        return [annotation for batch in results for annotation in batch]

    def _close_pool(self, *, terminate: bool = False) -> None:
        pool, self._pool = self._pool, None
        if pool is None:
            return
        if terminate:
            pool.terminate_workers()
        else:
            pool.shutdown(wait=True, cancel_futures=True)


class _ParallelAnalyzer(TextAnalyzer):
    def __init__(
        self,
        runner: AnalysisRunner,
        dispatch: AnalysisConfig,
        batch_config: AnalysisConfig,
        cancelled: Event,
        word_lists: WordSets | None,
    ) -> None:
        super().__init__(dispatch, word_lists=word_lists)
        self._runner = runner
        self._batch_config = batch_config
        self._cancelled = cancelled

    def analyze(
        self,
        posts: Iterable[Post],
        *,
        on_progress: AnalysisProgressCallback | None = None,
    ) -> AnalysisResult:
        with self._runner._analysis_lock:
            try:
                check_cancelled(self._cancelled)
                return super().analyze(posts, on_progress=on_progress)
            finally:
                self._runner._close_pool()

    def _annotate_batch(
        self,
        sentences: Sequence[str],
        dictionary: frozenset[str],
        advance: Callable[[int], None],
    ) -> list[AnnotatedSentence]:
        return self._runner._annotate(
            self._batch_config, sentences, dictionary, self._cancelled, advance
        )
