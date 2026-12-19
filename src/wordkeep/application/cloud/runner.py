"""用一次性工作进程生成完整词云，取消时终止本次计算。"""

from concurrent.futures import CancelledError, ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from multiprocessing import get_context
from threading import Event

from wordkeep.engines.cloud import WordCloudConfig, WordCloudResult, generate_wordcloud
from wordkeep.infrastructure.system import watch_parent_exit


def generate_in_process(
    frequencies: dict[str, int],
    config: WordCloudConfig,
    *,
    mask: bytes | None,
    cancelled: Event,
) -> WordCloudResult:
    """把词频、排版和蒙版交给独立进程，取回 PNG 和可换色的布局。

    由工作台的任务线程等待。取消信号只在父进程使用，取消后抛出
    CancelledError，由任务执行器决定是否提交结果。
    """
    if cancelled.is_set():
        raise CancelledError
    try:
        with ProcessPoolExecutor(
            max_workers=1,
            mp_context=get_context("spawn"),
            initializer=watch_parent_exit,
        ) as pool:
            job = pool.submit(generate_wordcloud, frequencies, config, mask=mask)
            # 取消会立即唤醒等待线程，超时只用于检查正常返回的结果。
            while not job.done():
                if cancelled.wait(0.02):
                    pool.terminate_workers()
                    raise CancelledError
            return job.result()
    except BrokenProcessPool as exc:
        raise RuntimeError("词云生成进程意外退出，请重新生成。") from exc
