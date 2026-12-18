"""在当前进程或子进程运行完整模型，按原文顺序交付标注结果。"""

import logging
import os
from collections.abc import Callable, Iterable, Iterator, Sequence
from concurrent.futures import (
    FIRST_COMPLETED,
    CancelledError,
    Future,
    ProcessPoolExecutor,
    wait,
)
from concurrent.futures.process import BrokenProcessPool
from functools import lru_cache
from multiprocessing import get_context, parent_process
from multiprocessing.process import BaseProcess
from pathlib import Path
from threading import Event, Lock, Thread
from typing import TYPE_CHECKING

from wordkeep.engines.analysis import (
    AnalysisConfig,
    AnalysisResult,
    AnnotatedSentence,
    Post,
    WordLists,
    analyze,
)

from .memory import available_memory, is_allocation_error, worker_limit
from .model import load_model

if TYPE_CHECKING:
    from wordkeep.engines.analysis.hanlp import HanLPAnnotator

logger = logging.getLogger(__name__)

type Progress = Callable[[int, int], None]
type Batch = list[AnnotatedSentence]


def _watch_parent() -> None:
    """在每个工作进程中监听父进程退出，随父进程一同释放模型。"""
    parent = parent_process()
    if parent is not None:
        Thread(target=_exit_after_parent, args=(parent,), daemon=True).start()


def _exit_after_parent(parent: BaseProcess) -> None:
    parent.join()
    os._exit(0)


# 仅由子进程调用，每个进程在池的生命周期内复用自己的模型。
_worker_model = lru_cache(maxsize=1)(load_model)


def _annotate_in_worker(
    home: Path, sentences: Sequence[str], dictionary: frozenset[str]
) -> Batch:
    return _worker_model(home).annotate(sentences, dictionary)


class AnalysisRunner:
    """调度完整模型推理，同一实例串行处理分析请求。

    当前进程中的模型可跨请求复用。每次分析独立管理进程池和重试次数。
    """

    def __init__(self, model_home: Path, *, workers: int | None = None) -> None:
        """用模型资源目录的绝对路径初始化，首次推理时再加载模型。

        workers 指定并发上限。省略时按可用 CPU 数计算，实际并发数还受
        内存预算、句子数和批量大小限制。
        """
        if not isinstance(model_home, Path) or not model_home.is_absolute():
            raise ValueError("model_home must be an absolute Path")
        if workers is not None and (type(workers) is not int or workers < 1):
            raise ValueError("workers must be a positive integer")
        self._home = model_home
        cpus = os.process_cpu_count() or 1
        self.workers = (
            workers if workers is not None else min(16, max(1, cpus * 2 // 3))
        )
        self._local_model: HanLPAnnotator | None = None
        self._can_spawn = True
        self._lock = Lock()

    def clear_cache(self) -> None:
        """等待当前分析结束，释放本地模型引用，允许下次分析重新启动进程池。"""
        with self._lock:
            self._local_model = None
            self._can_spawn = True

    def analyze(
        self,
        posts: Iterable[Post],
        *,
        config: AnalysisConfig,
        word_lists: WordLists,
        batch_size: int = 32,
        cancelled: Event | None = None,
        on_progress: Progress | None = None,
    ) -> AnalysisResult:
        """使用给定配置和词表快照分析文档，按原文顺序汇总结果。

        batch_size 表示每批最多处理的句子数。有待处理的句子时，
        on_progress 先收到 (0, 总句数)，再按批次完成顺序收到
        (已完成句数, 总句数)。回调在持锁的调用线程同步执行，应避免
        在回调中再次调用同一实例的 analyze 或 clear_cache。

        设置 cancelled 后，在下一次取消检查时抛出 CancelledError。
        内存分配失败时，每次分析最多重试一次，只补算未完成的批次。
        """
        if type(batch_size) is not int or batch_size < 1:
            raise ValueError("batch_size must be a positive integer")
        with self._lock:
            run = _Run(self, batch_size, cancelled or Event(), on_progress)
            run.check_cancelled()
            try:
                return analyze(posts, config, word_lists=word_lists, annotator=run)
            except CancelledError:
                raise
            except Exception as error:
                error.add_note(run.context())
                raise
            finally:
                run.close_pool()


class _Run:
    """跟踪一次分析的进度、进程池、取消信号和重试次数。"""

    def __init__(
        self,
        runner: AnalysisRunner,
        batch_size: int,
        cancelled: Event,
        on_progress: Progress | None,
    ) -> None:
        self.runner = runner
        self.batch_size = batch_size
        self.cancelled = cancelled
        self.on_progress = on_progress
        self.pool: ProcessPoolExecutor | None = None
        self.available = available_memory()
        self.workers = worker_limit(
            runner.workers if runner._can_spawn else 1, self.available
        )
        self.completed = self.total = 0
        self.retried = False
        self.stage = "split"

    def context(self) -> str:
        """生成异常附注，只包含执行阶段、进度和资源用量。"""
        return (
            f"stage={self.stage} sentences={self.completed}/{self.total} "
            f"workers={self.workers} batch_size={self.batch_size} "
            f"available_bytes={self.available} remaining_bytes={available_memory()}"
        )

    def check_cancelled(self) -> None:
        """在调度、等待和交付批次的间隙响应取消请求。"""
        if self.cancelled.is_set():
            raise CancelledError

    def close_pool(self, *, terminate: bool = False) -> None:
        """关闭进程池，按需立即终止子进程或等待正在运行的批次结束。"""
        pool, self.pool = self.pool, None
        if pool is None:
            return
        if terminate:
            pool.terminate_workers()
        else:
            pool.shutdown(wait=True, cancel_futures=True)

    def _advance(self, count: int) -> None:
        """累计已处理的句数，通知调用方并响应回调期间发出的取消请求。"""
        self.completed += count
        if self.on_progress is not None:
            # 回调若抛出异常，保留 progress 阶段以区分回调失败与推理失败。
            previous, self.stage = self.stage, "progress"
            self.on_progress(self.completed, self.total)
            self.stage = previous
        self.check_cancelled()

    def annotate(
        self, sentences: Sequence[str], dictionary: frozenset[str]
    ) -> Iterator[AnnotatedSentence]:
        """按完成顺序更新进度，按原句顺序逐条交付标注结果。"""
        self.total = len(sentences)
        step = self.batch_size
        if self.total < min(64, step * self.workers):
            self.workers = 1
        self.workers = min(self.workers, (self.total + step - 1) // step)
        self._advance(0)
        start = 0
        while start < self.total:
            self.check_cancelled()
            # 每轮至多给每个工作进程分一批，限制乱序完成时需要暂存的结果数。
            stop = min(start + self.workers * step, self.total)
            batches = [sentences[i : i + step] for i in range(start, stop, step)]
            results: dict[int, Batch] = {}
            if self.workers > 1:
                self._parallel(batches, dictionary, results)
            for index, batch in enumerate(batches):
                if index not in results:
                    self.check_cancelled()
                    self.stage = "local_inference"
                    results[index] = self._local(batch, dictionary)
                    self._advance(len(batch))
                self.stage = "aggregate"
                yield from results[index]
            start = stop
        self.check_cancelled()

    def _local(self, batch: Sequence[str], dictionary: frozenset[str]) -> Batch:
        """复用本地模型，首次分配失败时重新加载模型并重试当前批次。"""

        def infer() -> Batch:
            if self.runner._local_model is None:
                self.runner._local_model = load_model(self.runner._home)
            return self.runner._local_model.annotate(batch, dictionary)

        try:
            return infer()
        except Exception as error:
            if self.retried or not is_allocation_error(error):
                raise
            self.check_cancelled()
            logger.warning(
                "Retrying current batch with a fresh model: %s",
                self.context(),
                exc_info=True,
            )
            self.retried = True
            self.runner._local_model = None
        # 离开异常处理块后再加载，让异常回溯先释放对旧模型的引用。
        self.check_cancelled()
        return infer()

    def _parallel(
        self,
        batches: Sequence[Sequence[str]],
        dictionary: frozenset[str],
        results: dict[int, Batch],
    ) -> None:
        """将成功批次写入 results，遇到可恢复的故障时让调用方补算空缺。"""
        futures: dict[Future[Batch], int] = {}
        self.stage = "start_workers"
        try:
            if self.pool is None:
                self.runner._local_model = None
                self.pool = ProcessPoolExecutor(
                    max_workers=self.workers,
                    mp_context=get_context("spawn"),
                    initializer=_watch_parent,
                )
            for index, batch in enumerate(batches):
                future = self.pool.submit(
                    _annotate_in_worker, self.runner._home, batch, dictionary
                )
                futures[future] = index
            self.stage = "parallel_inference"
            pending = set(futures)
            while pending:
                done, pending = wait(pending, timeout=0.05, return_when=FIRST_COMPLETED)
                self.check_cancelled()
                # 同一轮既有成功也有失败时，先保存全部成功结果并更新进度。
                for future in sorted(
                    done, key=lambda item: item.exception() is not None
                ):
                    index = futures[future]
                    results[index] = future.result()
                    self._advance(len(batches[index]))
        except CancelledError:
            self.close_pool(terminate=True)
            raise
        except Exception as error:
            memory_failure = self.stage != "progress" and is_allocation_error(error)
            startup_failure = self.stage == "start_workers" and isinstance(
                error, OSError
            )
            if not (memory_failure or startup_failure):
                self.close_pool(terminate=True)
                if isinstance(error, BrokenProcessPool):
                    raise RuntimeError("Analysis worker exited unexpectedly") from error
                raise
            self.check_cancelled()
            logger.warning(
                "Retrying unfinished batches locally: %s", self.context(), exc_info=True
            )
            # 等待子进程释放内存，再取回关闭期间完成的批次，避免重复计算。
            self.close_pool()
            for future, index in futures.items():
                if index in results or not future.done() or future.cancelled():
                    continue
                if future.exception() is None:
                    results[index] = future.result()
                    self._advance(len(batches[index]))
            if not memory_failure:
                # 启动失败时暂停使用进程池。内存不足时，下次分析会重新评估预算。
                self.runner._can_spawn = False
            self.workers = 1
            self.retried = True
