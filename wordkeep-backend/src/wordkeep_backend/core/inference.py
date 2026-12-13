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
from wordkeep_backend.core.memory import (
    available_memory,
    is_allocation_error,
    worker_limit,
)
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
            except Exception as error:
                error.add_note("Model initialization failed")
                raise
            self.home = config.hanlp_home
        return self.annotator.annotate(sentences, dictionary)


def _watch_parent() -> None:
    # Stop child processes if the desktop exits unexpectedly.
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
        return _ParallelAnalyzer(self, config, cancelled, word_lists)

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
        config: AnalysisConfig,
        cancelled: Event,
        word_lists: WordSets | None,
    ) -> None:
        super().__init__(config, word_lists=word_lists)
        self._runner = runner
        self._batch_config = config
        self._cancelled = cancelled

    def _context(self) -> str:
        return (
            f"stage={self._stage} sentences={self._completed}/{self._total} "
            f"workers={self._workers} batch_size={self._batch_config.batch_size} "
            f"available_bytes={self._available} remaining_bytes={available_memory()}"
        )

    def analyze(
        self,
        posts: Iterable[Post],
        *,
        on_progress: AnalysisProgressCallback | None = None,
    ) -> AnalysisResult:
        def progress(completed: int, total: int) -> None:
            self._completed, self._total = completed, total
            if on_progress is not None:
                on_progress(completed, total)

        runner = self._runner
        with runner._analysis_lock:
            check_cancelled(self._cancelled)
            # A prepared analyzer can be reused. Budget each run separately,
            # keeping the per-model batch size and the word-list snapshot intact.
            self._available = available_memory()
            self._workers = worker_limit(
                runner.workers if runner._can_spawn else 1, self._available
            )
            self.config = replace(
                self._batch_config,
                batch_size=self._workers * self._batch_config.batch_size,
            )
            self._completed = self._total = 0
            self._retried = False
            self._stage = "split"
            try:
                return super().analyze(posts, on_progress=progress)
            except CancelledError:
                raise
            except Exception as error:
                error.add_note(self._context())
                raise
            finally:
                runner._close_pool()

    def _annotate_batch(
        self,
        sentences: Sequence[str],
        dictionary: frozenset[str],
        advance: Callable[[int], None],
    ) -> list[AnnotatedSentence]:
        check_cancelled(self._cancelled)
        step = self._batch_config.batch_size
        batches = [
            sentences[start : start + step] for start in range(0, len(sentences), step)
        ]
        runner = self._runner
        if runner._pool is None:
            if len(sentences) < min(64, step * self._workers):
                self._workers = 1
            else:
                self._workers = min(self._workers, len(batches))

        # Only successful batches advance progress. A retry fills the missing
        # slots without repeating work or changing the ordering of examples.
        results: dict[int, list[AnnotatedSentence]] = {}
        if self._workers > 1:
            try:
                self._parallel(batches, dictionary, results, advance)
            except CancelledError:
                runner._close_pool(terminate=True)
                raise
            except Exception as error:
                memory_failure = is_allocation_error(error)
                startup_failure = self._stage == "start_workers" and isinstance(
                    error, OSError
                )
                if not (memory_failure or startup_failure):
                    runner._close_pool(terminate=True)
                    if isinstance(error, BrokenProcessPool):
                        raise RuntimeError("分析进程意外退出，请重试。") from error
                    raise
                check_cancelled(self._cancelled)
                logger.warning(
                    "Falling back to one local model for unfinished batches: %s",
                    self._context(),
                    exc_info=True,
                )
                # terminate_workers() does not wait for the processes to exit.
                # Wait for their allocations to be released before loading locally.
                runner._close_pool()
                if not memory_failure:
                    runner._can_spawn = False
                self._workers = 1
                self._retried = True

        if self._workers == 1:
            self._stage = "local_inference"
            for index, batch in enumerate(batches):
                if index in results:
                    continue
                check_cancelled(self._cancelled)
                results[index] = self._local(batch, dictionary)
                advance(len(batch))
        check_cancelled(self._cancelled)
        self._stage = "aggregate"
        return [row for index in range(len(batches)) for row in results[index]]

    def _local(
        self, batch: Sequence[str], dictionary: frozenset[str]
    ) -> list[AnnotatedSentence]:
        runner = self._runner
        try:
            return runner._local_model.annotate(self._batch_config, batch, dictionary)
        except Exception as error:
            if self._retried or not is_allocation_error(error):
                raise
            check_cancelled(self._cancelled)
            logger.warning(
                "Retrying the current batch with a fresh local model: %s",
                self._context(),
                exc_info=True,
            )
            self._retried = True
            runner._local_model = _Model()

        # Leave the exception scope so its traceback releases the previous model.
        check_cancelled(self._cancelled)
        return runner._local_model.annotate(self._batch_config, batch, dictionary)

    def _parallel(
        self,
        batches: Sequence[Sequence[str]],
        dictionary: frozenset[str],
        results: dict[int, list[AnnotatedSentence]],
        advance: Callable[[int], None],
    ) -> None:
        runner = self._runner
        self._stage = "start_workers"
        if runner._pool is None:
            # Release a model cached by an earlier, single-process analysis.
            runner._local_model = _Model()
            runner._pool = ProcessPoolExecutor(
                max_workers=self._workers,
                mp_context=get_context("spawn"),
                initializer=_watch_parent,
            )
        futures = {
            runner._pool.submit(
                _annotate_in_worker, self._batch_config, batch, dictionary
            ): index
            for index, batch in enumerate(batches)
        }
        self._stage = "parallel_inference"
        pending = set(futures)
        while pending:
            done, pending = wait(pending, timeout=0.05, return_when=FIRST_COMPLETED)
            check_cancelled(self._cancelled)
            # A single wait can return successful and failed batches together.
            # Save all successes before a failure triggers local inference.
            for future in sorted(done, key=lambda item: item.exception() is not None):
                index = futures[future]
                results[index] = future.result()
                advance(len(batches[index]))
