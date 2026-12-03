from concurrent.futures import CancelledError
from threading import Event

import pytest

from wordkeep_backend import AnalysisRunner, Post, TextAnalyzer, load_config


@pytest.mark.integration
def test_parallel_analysis_preserves_results_and_reuses_workers(app_config_path):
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
    try:
        assert runner.analyze(config, posts, Event()) == expected
        pool = runner._pool
        assert pool is not None
        analyzer = runner.prepare(config, Event())
        assert analyzer.analyze(posts) == expected
        assert runner._pool is pool
    finally:
        runner.clear_cache()
    assert runner._pool is None


def test_cancellation_before_analysis_uses_no_model(app_config_path):
    runner = AnalysisRunner(workers=2)
    cancelled = Event()
    cancelled.set()
    with pytest.raises(CancelledError):
        runner.analyze(
            load_config(app_config_path), (Post("post", "一条博文。"),), cancelled
        )
    assert runner._pool is None
