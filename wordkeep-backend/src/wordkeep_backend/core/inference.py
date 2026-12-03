"""Run whole-sentence batches in reusable ExecuTorch worker processes."""

import logging
import os
from collections.abc import Sequence
from concurrent.futures import CancelledError, ProcessPoolExecutor, wait
from concurrent.futures.process import BrokenProcessPool
from dataclasses import replace
from multiprocessing import get_context, parent_process
from multiprocessing.process import BaseProcess
from pathlib import Path
from threading import Event, Thread
from typing import TYPE_CHECKING

from wordkeep_backend.core.analysis import AnalysisResult, Post, TextAnalyzer
from wordkeep_backend.core.config import AnalysisConfig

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
    """Reuse model instances across analyses owned by one desktop session."""

    def __init__(self, workers: int | None = None) -> None:
        # XNNPACK encoding also uses native threads, so budget only part of the CPU
        # count for worker processes.
        cpus = os.process_cpu_count() or 1
        default_workers = min(16, max(1, cpus * 2 // 3))
        self.workers = default_workers if workers is None else max(1, workers)
        self._local_model = _Model()
        self._pool: ProcessPoolExecutor | None = None
        self._can_spawn = True

    def clear_cache(self) -> None:
        self._local_model = _Model()
        if self._pool is not None:
            self._pool.shutdown(cancel_futures=True)
            self._pool = None
        self._can_spawn = True

    def analyze(
        self, config: AnalysisConfig, posts: tuple[Post, ...], cancelled: Event
    ) -> AnalysisResult:
        check_cancelled(cancelled)
        return self.prepare(config, cancelled).analyze(posts)

    def prepare(self, config: AnalysisConfig, cancelled: Event) -> TextAnalyzer:
        workers = self.workers if self._can_spawn else 1
        dispatch = replace(config, batch_size=workers * config.batch_size)
        annotator = _BatchAnnotator(self, config, cancelled)
        return TextAnalyzer(dispatch, annotator=annotator)

    def _annotate(
        self,
        config: AnalysisConfig,
        sentences: Sequence[str],
        dictionary: frozenset[str],
        cancelled: Event,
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
            results = self._annotate_parallel(config, batches, dictionary, cancelled)
            if results is not None:
                return results

        local: list[AnnotatedSentence] = []
        for batch in batches:
            check_cancelled(cancelled)
            local.extend(self._local_model.annotate(config, batch, dictionary))
        check_cancelled(cancelled)
        return local

    def _annotate_parallel(
        self,
        config: AnalysisConfig,
        batches: Sequence[Sequence[str]],
        dictionary: frozenset[str],
        cancelled: Event,
    ) -> list[AnnotatedSentence] | None:
        try:
            if self._pool is None:
                self._pool = ProcessPoolExecutor(
                    max_workers=self.workers,
                    mp_context=get_context("spawn"),
                    initializer=_watch_parent,
                )
            futures = [
                self._pool.submit(_annotate_in_worker, config, batch, dictionary)
                for batch in batches
            ]
        except OSError:
            self._stop_workers()
            self._can_spawn = False
            logger.warning(
                "Cannot start analysis workers; using local inference", exc_info=True
            )
            return None
        except BrokenProcessPool as error:
            self._stop_workers()
            raise RuntimeError("分析进程意外退出，请重试。") from error

        annotated: list[AnnotatedSentence] = []
        try:
            for future in futures:
                while not future.done():
                    check_cancelled(cancelled)
                    wait((future,), timeout=0.05)
                check_cancelled(cancelled)
                annotated.extend(future.result())
        except Exception as error:
            self._stop_workers()
            if isinstance(error, BrokenProcessPool):
                raise RuntimeError("分析进程意外退出，请重试。") from error
            raise
        return annotated

    def _stop_workers(self) -> None:
        pool, self._pool = self._pool, None
        if pool is not None:
            pool.terminate_workers()


class _BatchAnnotator:
    def __init__(
        self, backend: AnalysisRunner, config: AnalysisConfig, cancelled: Event
    ) -> None:
        self.backend, self.config, self.cancelled = backend, config, cancelled

    def annotate(
        self, sentences: Sequence[str], dictionary: frozenset[str]
    ) -> list[AnnotatedSentence]:
        return self.backend._annotate(
            self.config, sentences, dictionary, self.cancelled
        )
