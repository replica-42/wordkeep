"""验证后台任务、线程投递、取消和退出确认。"""

from queue import SimpleQueue
from threading import get_ident

from wordkeep.application import (
    Preferences,
    Reason,
    Status,
    WorkbenchAPI,
)
from wordkeep.domain.wordlists import Membership


def test_cancel_after_worker_finished_and_retry_after_failure(
    analyzed, runner, control
):
    api = analyzed
    control.finish(api.generate_cloud())
    before = api.revision
    op = api.generate_cloud(force=True)
    task = api.snapshot().task
    assert task.cancellable and task.id == op.task_id
    assert api.analyze().reason == api.generate_cloud().reason == Reason.BUSY
    assert api.cancel(task.id + "-other").reason == Reason.NOT_CANCELLABLE
    control.run()
    assert api.cancel(task.id) is op and op.status == Status.CANCELLING
    control.deliver()
    assert op.status == Status.CANCELLED and api.snapshot().task is None
    assert api.revision == before and api.snapshot().exportable
    control.finish(api.clear_cache())
    control.finish(api.set_period("month", "3"))
    before = api.revision
    runner.analyze_documents.side_effect = ValueError("分词失败")
    failed = control.finish(api.analyze(), Status.FAILED)
    assert failed.error == api.snapshot().error == "分词失败"
    assert api.revision == before
    runner.analyze_documents.side_effect = None
    control.finish(api.analyze())
    assert not api.snapshot().error and api.revision != before


def test_progress_and_late_notification_belong_to_one_task(loaded, control, runner):
    from wordkeep.engines.analysis import DocumentStatistics

    def analyze(posts, *, on_progress, **kwargs):
        on_progress(1, 2)
        on_progress(2, 2)
        return {post.id: DocumentStatistics(1, ()) for post in posts}

    runner.analyze_documents.side_effect = analyze
    first = loaded.analyze()
    control.run()
    control.callbacks.popleft()()
    assert loaded.snapshot().task.progress == 0.5
    late = control.callbacks.popleft()
    control.deliver()
    assert first.done
    control.finish(loaded.clear_cache())
    control.finish(loaded.set_period("month", "3"))
    second = loaded.analyze()
    late()
    assert loaded.snapshot().task.progress is None
    assert loaded.cancel(first.task_id).reason == Reason.NOT_CANCELLABLE
    control.finish(second)


def test_shutdown_settles_queued_result_only_once(api, control, source, runner):
    request = api.import_files([source])
    states = []
    request.changed.connect(lambda: states.append(request.status))
    control.run()
    api.shutdown()
    control.deliver()
    assert states == [Status.CANCELLED] and api.snapshot().source == "empty"
    assert api.analyze().reason == Reason.CLOSING
    runner.clear_cache.assert_called_once()


def test_dispatch_returns_to_owner_thread(tmp_path, source, runner):
    callbacks = SimpleQueue()
    api = WorkbenchAPI(
        Preferences(tmp_path / "profile"), runner=runner, dispatch=callbacks.put
    )
    threads = []
    api.changed.connect(lambda: threads.append(get_ident()))
    try:
        op = api.import_files([source])
        assert op.status == Status.RUNNING and api.snapshot().source == "empty"
        while not op.done:
            callbacks.get(timeout=10)()
        assert api.snapshot().source == "records"
        assert len(threads) >= 2 and set(threads) == {get_ident()}
    finally:
        api.shutdown()


def test_close_after_word_change_needs_no_extra_confirmation(analyzed, control, runner):
    api = analyzed
    control.finish(api.set_word_membership("walk", Membership.DICTIONARY))
    assert api.request_close().status == Status.SUCCEEDED
    assert api.snapshot().closing and api.snapshot().task is None
    assert api.preferences.word_lists.read().words.dictionary == {"walk"}
    runner.analyze_documents.assert_called_once()
    runner.clear_cache.assert_called_once()


def test_close_signals_running_worker_without_committing_result(
    loaded, control, runner
):
    task = loaded.analyze()
    control.run()
    close = loaded.request_close()
    assert task.status == Status.CANCELLING and close.status == Status.RUNNING
    assert loaded.analyze().reason == Reason.CLOSING
    control.deliver()
    assert task.status == Status.CANCELLED
    assert close.status == Status.SUCCEEDED
    assert loaded.snapshot().term_count is None
    runner.clear_cache.assert_called_once()
