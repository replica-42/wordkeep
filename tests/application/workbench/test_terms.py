"""从工作台入口验证词频排序、分页和词表的批量保存。"""

from unittest.mock import Mock

import pytest

from wordkeep.application import Action, Interaction, Reason, Status
from wordkeep.domain.analysis import StaleReason
from wordkeep.domain.wordlists import Membership
from wordkeep.engines.analysis import DocumentStatistics


def test_query_sort_filters_before_paging_and_preserves_analysis(
    loaded, runner, control
):
    api = loaded
    may, march = api.workspace.visible_documents
    runner.analyze_documents.return_value = {
        may.post.id: DocumentStatistics(
            1, (("walk", 4, 1), ("wall", 2, 1), ("book", 4, 1), ("talk", 3, 1))
        ),
        march.post.id: DocumentStatistics(1, (("walk", 1, 1), ("wall", 1, 1))),
    }
    control.finish(api.analyze())
    original = api.terms()
    initial = api.snapshot()
    assert [term.occurrences for term in original] == [5, 4, 3, 3]
    changed = Mock()
    disconnect = api.changed.connect(changed)
    # 同次数保留原分析顺序。过滤后共三项，跨页顺序为 talk、wall、walk。
    assert api.terms(" AL ", ascending=True, limit=2) == original[2:]
    assert api.terms("al", ascending=True, offset=2, limit=2) == original[:1]
    assert api.terms(sort_by="word", limit=0) == ()
    assert [t.word for t in api.terms(sort_by="word", ascending=True)] == [
        "book",
        "talk",
        "walk",
        "wall",
    ]
    assert [t.word for t in api.terms(sort_by="document_count")] == [
        "walk",
        "wall",
        "book",
        "talk",
    ]
    assert api.terms() == original and api.snapshot() == initial
    changed.assert_not_called()
    disconnect()
    control.finish(api.set_period("month", "3"))
    assert api.terms(sort_by="word") == ()


def test_invalid_sort_keeps_snapshot_and_stays_silent(api):
    before = api.snapshot()
    changed = Mock()
    disconnect = api.changed.connect(changed)
    for field, ascending in (("other", True), (1, False), ("word", 1)):
        with pytest.raises(ValueError, match="排序"):
            api.terms(sort_by=field, ascending=ascending)
    assert api.snapshot() == before
    changed.assert_not_called()
    disconnect()


def test_batch_saves_once_and_invalidates_only_after_commit(
    analyzed, control, runner, monkeypatch
):
    api = analyzed
    control.finish(api.analyze_year())
    control.finish(api.generate_cloud())
    before = api.revision
    events = []
    disconnect = api.changed.connect(lambda: events.append(api.snapshot()))
    store = api.preferences.word_lists
    save = Mock(wraps=store.save)
    monkeypatch.setattr(store, "save", save)
    words = iter(["walk", "books", "walk"])
    op = api.set_word_membership(words, Membership.STOPWORDS)
    assert op.status == Status.SUCCEEDED and op.task_id is None
    save.assert_called_once()
    assert store.read().stopwords == "walk\nbooks\n"
    assert api.workspace.inputs.lists == store.read()
    state = api.snapshot()
    assert events == [state]
    assert state.term_count is None and not api.terms()
    assert not state.has_output and not state.exportable
    assert api.workspace.review_result is None
    assert state.stale_reason == StaleReason.WORD_LISTS
    assert state.revision.analysis > before.analysis
    assert state.unavailable(Action.WORDS) == Reason.STALE_ANALYSIS
    assert api.unavailable(Action.ANALYZE) is None
    runner.analyze_documents.assert_called_once()
    assert not control.work
    disconnect()


def test_single_word_move_noop_and_return_to_normal(analyzed, control):
    api = analyzed
    store = api.preferences.word_lists
    control.finish(api.set_word_membership("walk", Membership.DICTIONARY))
    assert store.read().words.dictionary == {"walk"}
    control.finish(api.analyze())
    control.finish(api.generate_cloud())
    before = api.snapshot()
    changed = Mock()
    disconnect = api.changed.connect(changed)
    control.finish(api.set_word_membership("walk", Membership.DICTIONARY))
    assert api.snapshot() == before and before.exportable
    changed.assert_not_called()
    disconnect()
    control.finish(api.set_word_membership("walk", Membership.STOPWORDS))
    assert store.read().words.stopwords == {"walk"} and not store.read().dictionary
    control.finish(api.analyze())
    control.finish(api.set_word_membership("walk", Membership.NORMAL))
    assert not store.read().stopwords and not store.read().dictionary


def test_invalid_batch_is_rejected_before_any_write(analyzed):
    api = analyzed
    before = api.snapshot()
    for words in ([], "", ["walk", " "], ["walk", "two\nwords"], [None]):
        assert (
            api.set_word_membership(words, Membership.STOPWORDS).reason
            == Reason.INVALID_ARGUMENT
        )
    assert api.set_word_membership("walk", "unknown").reason == Reason.INVALID_ARGUMENT
    assert api.snapshot() == before
    assert api.preferences.word_lists.read() == api.workspace.inputs.lists


def test_word_command_respects_current_analysis_and_busy_guards(loaded, control):
    api = loaded

    def change():
        return api.set_word_membership("walk", Membership.DICTIONARY)

    assert change().reason == Reason.NO_ANALYSIS
    op = api.analyze()
    assert change().reason == Reason.BUSY
    control.finish(op)
    api.set_interaction(Interaction(dialog_open=True))
    assert change().reason == Reason.DIALOG
    api.set_interaction(Interaction())
    control.finish(api.update_word_list("books", Membership.STOPWORDS))
    assert change().reason == Reason.STALE_ANALYSIS
    assert not api.preferences.word_lists.read().dictionary


def test_external_invalid_word_list_blocks_save_and_export(analyzed, control):
    api = analyzed
    control.finish(api.generate_cloud())
    store = api.preferences.word_lists
    store.files.dictionary.write_bytes(b"bad\0word")
    result = api.set_word_membership("walk", Membership.STOPWORDS)
    assert result.status == Status.FAILED
    assert api.snapshot().stale_reason == StaleReason.UNREADABLE
    assert not api.snapshot().exportable and not api.terms()
    assert store.files.dictionary.read_bytes() == b"bad\0word"
    assert not store.files.stopwords.read_bytes()


def test_write_failure_preserves_analysis_for_direct_retry(
    analyzed, control, monkeypatch
):
    api = analyzed
    control.finish(api.generate_cloud())
    store = api.preferences.word_lists
    before = api.snapshot()
    with monkeypatch.context() as patch:
        patch.setattr(store, "save", Mock(side_effect=OSError("写入失败")))
        failed = api.set_word_membership("walk", Membership.STOPWORDS)
    assert failed.status == Status.FAILED and api.snapshot().error
    assert api.revision == before.revision and api.snapshot().exportable
    assert not store.read().stopwords
    control.finish(api.set_word_membership("walk", Membership.STOPWORDS))
    assert not api.snapshot().error and not api.snapshot().has_output
    assert store.read().words.stopwords == {"walk"}


def test_global_word_lists_preview_query_move_and_remove(api, source, control):
    """从导入前到词频过期后，使用同一份全局词表完成查询、预查和保存。"""
    dictionary, stop, normal = (
        Membership.DICTIONARY,
        Membership.STOPWORDS,
        Membership.NORMAL,
    )
    empty = api.snapshot()
    assert empty.word_lists.dictionary == empty.word_lists.stopwords == 0
    assert api.unavailable(Action.WORD_LIST) is None
    assert api.set_word_membership("walk", dictionary).reason == Reason.NO_ANALYSIS
    control.finish(
        api.update_word_list(["walk", "books"], dictionary, expected=empty.version)
    )
    assert api.snapshot().word_lists.dictionary == 2
    assert api.snapshot().stale_reason is None
    assert api.word_list(dictionary, limit=1) == ("books",)
    assert api.word_list(dictionary, offset=1) == ("walk",)
    assert api.word_list(stop) == ()
    with pytest.raises(ValueError):
        api.word_list(normal)
    with pytest.raises(ValueError):
        api.word_list(stop, offset=-1)
    control.finish(api.import_files([source]))
    control.finish(api.analyze())
    assert api.terms("walk")[0].membership == dictionary
    assert api.memberships(["walk", "other"]) == {"walk": dictionary, "other": normal}
    before = api.snapshot()
    events = []
    disconnect = api.changed.connect(lambda: events.append(api.snapshot()))
    planned = api.preview_word_membership(iter(["walk", "walk", "other"]), normal)
    assert [(c.word, c.before, c.after) for c in planned] == [
        ("walk", dictionary, normal),
        ("other", normal, normal),
    ]
    assert api.update_word_list(["walk", ""], stop).reason == Reason.INVALID_ARGUMENT
    control.finish(api.update_word_list(["walk"], dictionary))
    assert api.snapshot() == before and not events
    control.finish(api.update_word_list(["walk"], stop, expected=before.version))
    moved = api.snapshot()
    assert events == [moved]
    assert moved.stale_reason == StaleReason.WORD_LISTS
    assert moved.word_lists.dictionary == moved.word_lists.stopwords == 1
    assert api.word_list(stop) == ("walk",) and api.word_list(dictionary) == ("books",)
    assert (
        api.update_word_list("walk", normal, expected=before.version).reason
        == Reason.REVISION_CHANGED
    )
    control.finish(api.update_word_list("walk", stop))
    assert events == [moved]
    control.finish(api.update_word_list("walk", normal, expected=moved.version))
    assert api.memberships("walk") == {"walk": normal}
    assert api.preferences.word_lists.read().stopwords == ""
    assert len(events) == 2
    disconnect()


def test_global_word_lists_conflict_refreshes_both_before_analysis(api):
    """尚未导入时也核对两份文件，外部修改优先，旧预查不能直接重放。"""
    store = api.preferences.word_lists
    before = api.version
    api.preview_word_membership("散步", Membership.STOPWORDS)
    store.files.dictionary.write_text("散步\n", encoding="utf-8")
    result = api.update_word_list("散步", Membership.STOPWORDS, expected=before)
    assert result.status == Status.FAILED and "词表文件已更改" in result.error
    assert api.word_list(Membership.DICTIONARY) == ("散步",)
    assert api.version != before and api.workspace.inputs.lists == store.read()
    assert not store.files.stopwords.read_bytes()
    assert store.files.dictionary.read_text(encoding="utf-8") == "散步\n"
    assert api.snapshot().stale_reason is None
    api.set_interaction(Interaction(in_settings=True))
    assert api.update_word_list("散步", Membership.NORMAL).reason == Reason.SETTINGS
    api.set_interaction(Interaction())
    store.files.dictionary.write_bytes(b"bad\0word")
    assert api.update_word_list("散步", Membership.NORMAL).status == Status.FAILED
    assert api.snapshot().word_lists is None
    assert api.unavailable(Action.WORD_LIST) == Reason.NO_WORD_LISTS
    with pytest.raises(ValueError, match="词表"):
        api.memberships("散步")
