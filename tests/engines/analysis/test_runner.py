"""验证推理调度、结果顺序、进度回调、取消和失败重试。"""

from concurrent.futures import CancelledError, Future
from functools import partial
from multiprocessing import active_children
from threading import Event
from unittest.mock import Mock

import pytest

from wordkeep.engines.analysis import (
    AnalysisConfig,
    AnalysisRunner,
    AnnotatedSentence,
    HanLPAnnotator,
    Post,
    Token,
    WordLists,
)
from wordkeep.engines.analysis import runner as scheduling


@pytest.fixture
def run(local):
    def create(workers=1):
        runner = AnalysisRunner(local, workers=workers)
        return partial(runner.analyze, config=AnalysisConfig(), word_lists=WordLists())

    return create


def annotations(sentences, dictionary):
    return [AnnotatedSentence(s, (Token(s[:-1], "NN"),)) for s in sentences]


@pytest.fixture
def local():
    return Mock(return_value=Mock(annotate=Mock(side_effect=annotations)))


@pytest.fixture
def pool_factory(monkeypatch):
    factory = Mock()
    monkeypatch.setattr(scheduling, "available_memory", lambda: 5 * 1024**3)
    monkeypatch.setattr(scheduling, "ProcessPoolExecutor", factory)
    return factory


@pytest.mark.integration
def test_parallel_analysis_preserves_results_and_releases_workers(model_home):
    if scheduling.worker_limit(2, scheduling.available_memory()) < 2:
        pytest.skip("Two full models require at least 5 GiB available")
    posts = tuple(
        Post(
            str(index),
            "昨天去上海图书馆借了一本书。晚上喝咖啡。"
            if index % 2
            else "喜欢咖啡。今天还去了上海图书馆。",
        )
        for index in range(40)
    )
    options = dict(
        config=AnalysisConfig(), word_lists=WordLists(frozenset({"上海图书馆"}))
    )
    expected = AnalysisRunner(HanLPAnnotator, workers=1).analyze(posts, **options)
    runner = AnalysisRunner(HanLPAnnotator, workers=2)
    existing = set(active_children())
    for _ in range(2):
        workers = set()
        progress = []

        def progress_changed(done, total, progress=progress, workers=workers):
            progress.append((done, total))
            workers.update(set(active_children()) - existing)

        assert (
            runner.analyze(posts, on_progress=progress_changed, **options) == expected
        )
        assert progress == [(done, 80) for done in (0, 32, 64, 80)]
        assert len(workers) == 2
        assert all(child.exitcode == 0 for child in workers)


@pytest.mark.parametrize("value", [0, -1, True, 1.5, "32", None])
def test_batch_size_must_be_positive_integer(run, value):
    with pytest.raises(ValueError, match="batch_size"):
        run()([], batch_size=value)


def test_cancellation_before_analysis_uses_no_model(run, local):
    cancelled = Event()
    cancelled.set()
    with pytest.raises(CancelledError):
        run()([Post("one", "朋友。")], cancelled=cancelled)
    local.assert_not_called()


def test_worker_lazily_creates_one_annotator_for_multiple_batches(monkeypatch, local):
    monkeypatch.setattr(scheduling, "_get_worker_annotator", None)
    watch = Mock()
    monkeypatch.setattr(scheduling, "watch_parent_exit", watch)
    local.return_value.annotate.side_effect = lambda *args: iter(annotations(*args))
    scheduling._init_worker(local)
    watch.assert_called_once_with()
    local.assert_not_called()
    for batch in (["朋友。"], ["书店。", "散步。"]):
        result = scheduling._annotate_in_worker(batch, frozenset())
        assert result == annotations(batch, frozenset())
    local.assert_called_once_with()


def test_runner_uses_the_word_lists_captured_for_analysis(run, local):
    words = WordLists(frozenset({"图书馆"}), frozenset({"朋友"}))
    result = run()([Post("a", "朋友。图书馆。")], word_lists=words)
    assert result.frequencies == {"图书馆": 1}
    local.return_value.annotate.assert_called_once_with(
        ["朋友。", "图书馆。"], {"朋友", "图书馆"}
    )


def test_small_article_keeps_local_inference_with_custom_batches(
    run, local, pool_factory, monkeypatch
):
    monkeypatch.setattr(scheduling, "available_memory", lambda: 20 * 1024**3)
    result = run(8)([Post("one", "朋友。" * 32)], batch_size=8)
    assert result.frequencies == {"朋友": 32}
    assert local.return_value.annotate.call_count == 4
    pool_factory.assert_not_called()


def test_local_retry_replaces_model_and_preserves_completed_batches(run, local, caplog):
    first, fresh = Mock(), Mock()
    first.annotate.side_effect = [
        annotations(["朋友。"] * 32, {}),
        RuntimeError("bad allocation"),
    ]
    fresh.annotate.side_effect = annotations
    local.side_effect = [first, fresh]
    progress = []
    result = run()(
        [Post("one", "朋友。" * 32 + "书店。" * 32 + "散步。" * 2)],
        on_progress=lambda n, total: progress.append((n, total)),
    )
    assert [c.args[0][0] for c in first.annotate.call_args_list] == ["朋友。", "书店。"]
    assert [c.args[0][0] for c in fresh.annotate.call_args_list] == ["书店。", "散步。"]
    assert progress == [(n, 66) for n in (0, 32, 64, 66)]
    assert result.frequencies == {"朋友": 32, "书店": 32, "散步": 2}
    assert "stage=local_inference sentences=32/66 workers=1" in caplog.text


def test_loading_retry_reuses_local_model_until_cleared(local):
    runner = AnalysisRunner(local, workers=1)
    local.side_effect = [MemoryError(), local.return_value, local.return_value]
    for count in [2, 2, 3]:
        if count == 3:
            runner.clear_cache()
        runner.analyze(
            [Post("one", "朋友。")], config=AnalysisConfig(), word_lists=WordLists()
        )
        assert local.call_count == count


def test_lazy_annotations_retry_the_batch_before_reporting_progress(run, local):
    def interrupted():
        yield AnnotatedSentence("朋友。", (Token("朋友", "NN"),))
        raise MemoryError()

    first = Mock()
    first.annotate.return_value = interrupted()
    local.side_effect = [first, local.return_value]
    progress = []
    result = run()(
        [Post("one", "朋友。朋友。")],
        on_progress=lambda n, total: progress.append((n, total)),
    )
    assert result.frequencies == {"朋友": 2}
    assert progress == [(0, 2), (2, 2)]
    assert local.call_count == 2


def test_local_retry_budget_applies_to_the_entire_run(run, local):
    analyze = run()
    posts = [Post("one", "朋友。" * 33)]
    local.return_value.annotate.side_effect = [
        MemoryError(),
        annotations(["朋友。"] * 32, {}),
        MemoryError(),
        MemoryError(),
        annotations(["朋友。"] * 32, {}),
        annotations(["朋友。"], {}),
    ]
    with pytest.raises(MemoryError):
        analyze(posts)
    assert local.return_value.annotate.call_count == 3
    assert analyze(posts).frequencies == {"朋友": 33}
    assert local.return_value.annotate.call_count == 6


def test_cancelled_local_inference_does_not_reload_model(run, local):
    cancelled = Event()

    def cancel(*args):
        cancelled.set()
        raise MemoryError()

    local.return_value.annotate.side_effect = cancel
    with pytest.raises(CancelledError):
        run()([Post("one", "朋友。")], cancelled=cancelled)
    local.assert_called_once()


@pytest.mark.parametrize("finish", ["first", "same_wait", "shutdown"])
def test_retry_only_unfinished_batches_keeps_order_and_progress(
    run, local, pool_factory, caplog, finish
):
    pool = pool_factory.return_value
    failed, success = Future(), Future()
    pool.submit.side_effect = [failed, success]

    def complete():
        success.set_result(annotations(["书店。"] * 32, {}))

    if finish == "shutdown":
        pool.shutdown.side_effect = lambda **kwargs: complete()
    else:
        complete()
    if finish != "first":
        failed.set_exception(MemoryError("bad allocation"))
    progress = []

    def record(done, total):
        progress.append((done, total))
        if done == 32 and finish == "first":
            failed.set_exception(MemoryError("bad allocation"))

    def fallback(batch, dictionary):
        pool.shutdown.assert_called_once_with(wait=True, cancel_futures=True)
        return annotations(batch, dictionary)

    local.return_value.annotate.side_effect = fallback
    result = run(8)(
        [Post("one", "朋友。" * 32 + "书店。" * 32 + "散步。" * 32)], on_progress=record
    )
    assert pool_factory.call_args.kwargs["max_workers"] == 2
    assert [c.args[0] for c in local.return_value.annotate.call_args_list] == [
        ["朋友。"] * 32,
        ["散步。"] * 32,
    ]
    assert result.frequencies == {"书店": 32, "朋友": 32, "散步": 32}
    assert progress == [(n, 96) for n in (0, 32, 64, 96)]
    completed = 0 if finish == "shutdown" else 32
    context = f"stage=parallel_inference sentences={completed}/96 workers=2"
    assert context in caplog.text
    assert "available_bytes=" in caplog.text
    assert "MemoryError: bad allocation" in caplog.text
    assert "朋友。" not in caplog.text


def test_budget_rechecked_and_retry_limited_to_once_per_analysis(
    run, local, pool_factory, monkeypatch
):
    analyze = run(8)
    posts = [Post("a", "朋友。" * 64)]
    pool_factory.side_effect = RuntimeError("bad allocation")
    monkeypatch.setattr(scheduling, "available_memory", lambda: 4 * 1024**3)
    expected = analyze(posts)
    pool_factory.assert_not_called()
    monkeypatch.setattr(scheduling, "available_memory", lambda: 15 * 1024**3)
    assert analyze(posts) == expected
    assert pool_factory.call_args.kwargs["max_workers"] == 2
    local.return_value.annotate.reset_mock()
    local.return_value.annotate.side_effect = MemoryError()
    with pytest.raises(MemoryError) as failed:
        analyze(posts)
    assert pool_factory.call_count == 2
    local.return_value.annotate.assert_called_once()
    assert (
        "stage=local_inference sentences=0/64 workers=1" in failed.value.__notes__[-1]
    )


@pytest.mark.parametrize("error", [CancelledError(), RuntimeError("invalid model")])
def test_cancellation_and_unrelated_errors_do_not_retry(
    run, local, pool_factory, error
):
    future = Future()
    future.set_exception(error)
    pool = pool_factory.return_value
    pool.submit.return_value = future
    with pytest.raises(type(error)) as raised:
        run(2)([Post("a", "散步。" * 64)])
    assert raised.value is error
    pool.terminate_workers.assert_called_once()
    local.assert_not_called()


def test_out_of_order_completion_preserves_example_order(run, pool_factory, local):
    later, earlier = Future(), Future()
    later.set_result([AnnotatedSentence("朋友乙。", (Token("朋友", "NN"),))])
    pool_factory.return_value.submit.side_effect = [earlier, later]

    def progress(done, total):
        if done == 1:
            earlier.set_result([AnnotatedSentence("朋友甲。", (Token("朋友", "NN"),))])

    result = run(2)(
        [Post("first", "朋友甲。"), Post("last", "朋友乙。")],
        batch_size=1,
        on_progress=progress,
    )
    assert result.terms[0].example_post_ids == ("first", "last")
    assert result.terms[0].examples == ("朋友甲。", "朋友乙。")
    local.assert_not_called()


def test_cancellation_after_partial_progress_stops_remaining_batches(
    run, pool_factory, local
):
    first = Future()
    first.set_result(annotations(["朋友。"] * 32, {}))
    pool_factory.return_value.submit.side_effect = [first, Future()]
    cancelled = Event()

    def progress(done, total):
        if done == 32:
            cancelled.set()

    with pytest.raises(CancelledError):
        run(2)([Post("a", "朋友。" * 64)], cancelled=cancelled, on_progress=progress)
    pool_factory.return_value.terminate_workers.assert_called_once()
    local.assert_not_called()


def test_worker_start_failure_disables_new_pools_until_cache_is_cleared(
    local, pool_factory
):
    runner = AnalysisRunner(local, workers=2)
    pool_factory.side_effect = OSError("spawn unavailable")

    def scan():
        return runner.analyze(
            [Post("a", "朋友。" * 64)], config=AnalysisConfig(), word_lists=WordLists()
        )

    first = scan()
    assert scan() == first
    assert pool_factory.call_count == 1
    runner.clear_cache()
    assert scan() == first
    assert pool_factory.call_count == 2


def test_progress_callback_error_never_retries_the_model(run, local, pool_factory):
    first = Future()
    first.set_result(annotations(["朋友。"] * 32, {}))
    pool_factory.return_value.submit.side_effect = [first, Future()]

    def callback(done, total):
        if done:
            raise MemoryError("progress callback")

    with pytest.raises(MemoryError, match="progress callback"):
        run(2)([Post("one", "朋友。" * 64)], on_progress=callback)
    local.assert_not_called()
    pool_factory.return_value.terminate_workers.assert_called_once()


@pytest.mark.parametrize("workers", [False, 0, -1, 1.5])
def test_invalid_worker_count_is_rejected(local, workers):
    with pytest.raises(ValueError, match="workers"):
        AnalysisRunner(local, workers=workers)


def test_runner_requires_a_callable_loader(tmp_path):
    with pytest.raises(TypeError, match="load_annotator"):
        AnalysisRunner(tmp_path)


GIB = 1024**3


@pytest.mark.parametrize(
    ("available", "limit"),
    [(None, 1), (0, 1), (5 * GIB - 1, 1), (5 * GIB, 2), (9 * GIB, 4), (64 * GIB, 6)],
)
def test_worker_budget_respects_headroom_and_cpu_limit(available, limit):
    assert scheduling.worker_limit(6, available) == limit
