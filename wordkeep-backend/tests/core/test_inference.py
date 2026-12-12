from concurrent.futures import CancelledError
from multiprocessing import active_children
from threading import Event

import pytest

from wordkeep_backend import AnalysisRunner, Post, TextAnalyzer, load_config


@pytest.mark.integration
def test_parallel_analysis_preserves_results_and_releases_workers(
    app_config_path, monkeypatch
):
    config = load_config(app_config_path)
    if not (config.hanlp_home / "executorch" / "encode.pte").is_file():
        pytest.skip("application model resources are not installed")
    config.dictionary_path.write_text("上海图书馆\n", encoding="utf-8")
    posts = tuple(
        Post(
            str(index),
            (
                "昨天去上海图书馆借了一本书。晚上喝咖啡。"
                if index % 2
                else "喜欢咖啡。今天还去了上海图书馆。"
            ),
        )
        for index in range(40)
    )
    expected = TextAnalyzer(config).analyze(posts)
    runner = AnalysisRunner(workers=2)
    existing_children = set(active_children())
    worker_runs = []
    close_pool = runner._close_pool

    def observe_workers(*, terminate=False):
        if runner._pool is not None:
            worker_runs.append(set(active_children()) - existing_children)
        close_pool(terminate=terminate)

    monkeypatch.setattr(runner, "_close_pool", observe_workers)
    analyzer = runner.prepare(config, Event())
    progress = []

    def record_progress(completed, total):
        progress.append((completed, total))

    try:
        assert (
            runner.analyze(config, posts, Event(), on_progress=record_progress)
            == expected
        )
        assert runner._pool is None
        assert analyzer.analyze(posts) == expected
        assert runner._pool is None
        assert analyzer.analyze(posts) == expected
        assert runner._pool is None
        assert len(worker_runs) == 3
        for workers in worker_runs:
            assert len(workers) == runner.workers
            assert all(worker.exitcode == 0 for worker in workers)
        assert progress == [(done, 80) for done in (0, 32, 64, 80)]
    finally:
        close_pool(terminate=True)


def test_cancellation_before_analysis_uses_no_model(app_config_path):
    runner = AnalysisRunner(workers=2)
    cancelled = Event()
    cancelled.set()
    with pytest.raises(CancelledError):
        runner.analyze(
            load_config(app_config_path), (Post("post", "一条博文。"),), cancelled
        )
    assert runner._pool is None


def test_runner_uses_the_word_lists_captured_for_analysis(app_config_path):
    config = load_config(app_config_path)
    words = frozenset({"图书馆"}), frozenset({"朋友"})
    config.dictionary_path.write_text("另一个词", encoding="utf-8")
    analyzer = AnalysisRunner().prepare(config, Event(), word_lists=words)
    assert (analyzer.dictionary, analyzer.stopwords) == words
