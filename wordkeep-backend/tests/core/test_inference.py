from concurrent.futures import CancelledError, Future
from dataclasses import replace
from multiprocessing import active_children
from threading import Event
from unittest.mock import Mock

import pytest

from wordkeep_backend import AnalysisRunner, Post, TextAnalyzer, load_config
from wordkeep_backend.core import inference
from wordkeep_backend.core.analysis import AnnotatedSentence, Token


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
    if inference.worker_limit(2, inference.available_memory()) < 2:
        pytest.skip("not enough available memory to run two full model instances")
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


def _annotations(sentences):
    return [AnnotatedSentence(s, (Token(s[:-1], "NN"),)) for s in sentences]


def test_small_article_keeps_local_inference_with_custom_batches(
    app_config_path, monkeypatch
):
    config = replace(load_config(app_config_path), batch_size=8)
    runner = AnalysisRunner(workers=8)
    monkeypatch.setattr(inference, "available_memory", lambda: 20 * 1024**3)
    pool = Mock(side_effect=AssertionError("unexpected parallel inference"))
    monkeypatch.setattr(inference, "ProcessPoolExecutor", pool)
    local = Mock(side_effect=lambda c, b, d: _annotations(b))
    monkeypatch.setattr(inference._Model, "annotate", local)
    result = runner.analyze(config, (Post("one", "朋友。" * 32),), Event())
    assert result.frequencies == {"朋友": 32}
    assert local.call_count == 4
    pool.assert_not_called()


def test_local_retry_replaces_model_and_preserves_completed_batches(
    app_config_path, monkeypatch, caplog
):
    config = load_config(app_config_path)
    runner = AnalysisRunner(workers=1)
    first_model = runner._local_model
    calls = []
    progress = []

    def annotate(model, config, batch, dictionary):
        calls.append((model, batch[0]))
        if len(calls) == 2:
            raise RuntimeError("bad allocation")
        return _annotations(batch)

    monkeypatch.setattr(inference._Model, "annotate", annotate)
    result = runner.analyze(
        config,
        (Post("one", "朋友。" * 32 + "书店。" * 32 + "散步。" * 2),),
        Event(),
        on_progress=lambda done, total: progress.append((done, total)),
    )
    fresh = runner._local_model
    assert fresh is not first_model
    assert calls == [
        (first_model, "朋友。"),
        (first_model, "书店。"),
        (fresh, "书店。"),
        (fresh, "散步。"),
    ]
    assert progress == [(n, 66) for n in (0, 32, 64, 66)]
    assert result.frequencies == {"朋友": 32, "书店": 32, "散步": 2}
    assert "stage=local_inference sentences=32/66 workers=1" in caplog.text


def test_local_retry_budget_applies_to_the_entire_run(app_config_path, monkeypatch):
    runner = AnalysisRunner(workers=1)
    analyzer = runner.prepare(load_config(app_config_path), Event())
    posts = (Post("one", "朋友。" * 33),)
    local = Mock(
        side_effect=[
            MemoryError(),
            _annotations(["朋友。"] * 32),
            MemoryError(),
            MemoryError(),
            _annotations(["朋友。"] * 32),
            _annotations(["朋友。"]),
        ]
    )
    monkeypatch.setattr(inference._Model, "annotate", local)
    with pytest.raises(MemoryError):
        analyzer.analyze(posts)
    assert local.call_count == 3
    assert analyzer.analyze(posts).frequencies == {"朋友": 33}
    assert local.call_count == 6


def test_cancelled_local_inference_does_not_reload_model(app_config_path, monkeypatch):
    cancelled = Event()

    def cancel(*args):
        cancelled.set()
        raise MemoryError()

    local = Mock(side_effect=cancel)
    monkeypatch.setattr(inference._Model, "annotate", local)
    with pytest.raises(CancelledError):
        AnalysisRunner(workers=1).analyze(
            load_config(app_config_path), (Post("one", "朋友。"),), cancelled
        )
    local.assert_called_once()


@pytest.mark.parametrize("same_wait", [False, True])
def test_retry_only_unfinished_batches_keeps_order_and_progress(
    app_config_path, monkeypatch, caplog, same_wait
):
    config = load_config(app_config_path)
    runner = AnalysisRunner(workers=8)
    monkeypatch.setattr(inference, "available_memory", lambda: 5 * 1024**3)
    factory = Mock()
    monkeypatch.setattr(inference, "ProcessPoolExecutor", factory)
    pool = factory.return_value
    failed, success = Future(), Future()
    success.set_result(_annotations(["书店。"] * 32))
    pool.submit.side_effect = [failed, success]
    if same_wait:
        failed.set_exception(MemoryError("bad allocation"))
        monkeypatch.setattr(
            inference, "wait", Mock(return_value=([failed, success], set()))
        )
    progress = []
    local_batches = []

    def record(done, total):
        progress.append((done, total))
        if done == 32 and not same_wait:
            failed.set_exception(MemoryError("bad allocation"))

    def local(self, config, batch, dictionary):
        pool.shutdown.assert_called_once_with(wait=True, cancel_futures=True)
        assert runner._pool is None
        local_batches.append(batch)
        return _annotations(batch)

    monkeypatch.setattr(inference._Model, "annotate", local)
    posts = (Post("one", "朋友。" * 32 + "书店。" * 32 + "散步。" * 32),)
    result = runner.analyze(config, posts, Event(), on_progress=record)
    assert factory.call_args.kwargs["max_workers"] == 2
    assert local_batches == [["朋友。"] * 32, ["散步。"] * 32]
    assert result.frequencies == {"书店": 32, "朋友": 32, "散步": 32}
    assert progress == [(n, 96) for n in (0, 32, 64, 96)]
    assert "stage=parallel_inference sentences=32/96 workers=2" in caplog.text
    assert "available_bytes=" in caplog.text
    assert "MemoryError: bad allocation" in caplog.text
    assert "朋友。" not in caplog.text


def test_budget_rechecked_and_retry_limited_to_once_per_analysis(
    app_config_path, monkeypatch
):
    config = load_config(app_config_path)
    runner = AnalysisRunner(workers=8)
    analyzer = runner.prepare(config, Event())
    posts = (Post("one", "朋友。" * 64),)
    factory = Mock(side_effect=RuntimeError("bad allocation"))
    monkeypatch.setattr(inference, "ProcessPoolExecutor", factory)
    local = Mock(side_effect=lambda c, b, d: _annotations(b))
    monkeypatch.setattr(inference._Model, "annotate", local)
    monkeypatch.setattr(inference, "available_memory", lambda: 4 * 1024**3)
    expected = analyzer.analyze(posts)
    factory.assert_not_called()
    monkeypatch.setattr(inference, "available_memory", lambda: 15 * 1024**3)
    assert analyzer.analyze(posts) == expected
    assert factory.call_count == 1
    assert factory.call_args.kwargs["max_workers"] == 2
    local.reset_mock()
    local.side_effect = MemoryError()
    with pytest.raises(MemoryError) as failed:
        analyzer.analyze(posts)
    assert factory.call_count == 2
    local.assert_called_once()
    assert (
        "stage=local_inference sentences=0/64 workers=1" in failed.value.__notes__[-1]
    )


@pytest.mark.parametrize("error", [CancelledError(), RuntimeError("model is invalid")])
def test_cancellation_and_unrelated_errors_do_not_retry(
    app_config_path, monkeypatch, error
):
    future = Future()
    future.set_exception(error)
    pool = Mock()
    pool.submit.return_value = future
    monkeypatch.setattr(inference, "available_memory", lambda: 6 * 1024**3)
    monkeypatch.setattr(inference, "ProcessPoolExecutor", Mock(return_value=pool))
    local = Mock()
    monkeypatch.setattr(inference._Model, "annotate", local)
    runner = AnalysisRunner(workers=2)
    with pytest.raises(type(error)) as raised:
        runner.analyze(
            load_config(app_config_path), (Post("one", "散步。" * 64),), Event()
        )
    assert raised.value is error
    assert runner._pool is None
    pool.terminate_workers.assert_called_once()
    local.assert_not_called()
