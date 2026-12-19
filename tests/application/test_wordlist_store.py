"""验证词表的共同加锁、冲突检查和失败回滚。"""

import pytest

from wordkeep.application.settings import (
    Decision,
    Preferences,
    WordListChanged,
    WordListEditor,
    save_word_lists,
)
from wordkeep.application.workbench import open_workspace
from wordkeep.domain.analysis import StaleReason
from wordkeep.domain.wordlists import Membership as M
from wordkeep.domain.wordlists import WordListSnapshot
from wordkeep.engines.analysis import AnalysisResult
from wordkeep.infrastructure.storage import atomic_write, file_lock, wordlists


@pytest.fixture
def prefs(tmp_path):
    return Preferences(tmp_path)


@pytest.fixture
def store(prefs):
    return prefs.word_lists


def test_conflict_includes_order_and_line_endings(store):
    store.files.dictionary.write_bytes(b"walk\r\nrun\r\n")
    before = store.read()
    for value in (b"walk\nrun\n", b"run\r\nwalk\r\n"):
        store.files.dictionary.write_bytes(value)
        with pytest.raises(WordListChanged) as err:
            store.save(before, before.with_membership("walk", M.STOPWORDS))
        assert err.value.current == store.read()
        assert store.files.stopwords.read_bytes() == b""


def test_second_failure_rolls_back_bom_and_crlf(store, monkeypatch):
    original = b"\xef\xbb\xbfwalk\r\nrun\r\n"
    store.files.dictionary.write_bytes(original)
    before = store.read()
    after = before.with_membership("walk", M.STOPWORDS)

    def fail(path, text):
        assert store.files.lock_path.exists()
        if path == store.files.stopwords:
            raise OSError("模拟写入失败")
        atomic_write(path, text)

    with monkeypatch.context() as patch:
        patch.setattr(wordlists, "atomic_write", fail)
        with pytest.raises(OSError):
            store.save(before, after)
    assert store.files.dictionary.read_bytes() == original
    assert store.files.stopwords.read_bytes() == b""
    store.save(before, after)
    assert store.files.dictionary.read_bytes() == b"\xef\xbb\xbfrun\r\n"
    assert store.read() == after


def test_lock_shared_by_both_files_and_released_on_error(store):
    with file_lock(store.files.lock_path), pytest.raises(OSError):
        with file_lock(store.files.lock_path, timeout=0):
            pytest.fail("锁被重复取得")
    assert store.read() == WordListSnapshot()


@pytest.mark.parametrize(
    "after", [WordListSnapshot("word", "bad\0word"), WordListSnapshot("word", "word")]
)
def test_validate_before_first_write(store, after, monkeypatch):
    monkeypatch.setattr(wordlists, "atomic_write", lambda *_: pytest.fail("校验前写入"))
    with pytest.raises(ValueError):
        store.save(store.read(), after)


def test_mixed_endings_and_unrelated_entries(store):
    store.files.dictionary.write_bytes(b"\xef\xbb\xbfwalk\r\nrun\nread")
    store.files.stopwords.write_bytes(b"  keep  \r\nrest\n")
    before = store.read()
    after = before.with_membership(["walk", "keep"], M.STOPWORDS)
    store.save(before, after)
    assert store.files.dictionary.read_bytes() == b"\xef\xbb\xbfrun\nread"
    assert store.files.stopwords.read_bytes() == b"  keep  \r\nrest\nwalk\r\n"
    assert after.with_membership("walk", M.STOPWORDS) == after


def test_conflict_refreshes_inputs_and_next_batch_uses_new_baseline(
    make_article, store, prefs
):
    store.files.dictionary.write_bytes("回家\n朋友\n".encode())
    store.files.stopwords.write_bytes("朋友\n".encode())
    work = open_workspace(prefs)
    work.replace_documents((make_article("朋友"),))
    work.accept_analysis(work.request(), AnalysisResult((), 1, 1))
    before = work.inputs
    after = before.lists.with_membership(["回家", "朋友"], M.STOPWORDS)
    store.files.stopwords.write_bytes("电影\n".encode())
    with pytest.raises(WordListChanged):
        save_word_lists(work, prefs, before, after)
    assert work.inputs.lists == store.read()
    assert work.stale_reason == StaleReason.WORD_LISTS
    assert work.current_analysis is None
    work.accept_analysis(work.request(), AnalysisResult((), 1, 1))
    fresh = work.inputs
    updated = fresh.lists.with_membership(["回家", "朋友"], M.STOPWORDS)
    save_word_lists(work, prefs, fresh, updated)
    assert work.inputs.lists == store.read() == updated
    assert updated.stopwords == "电影\n回家\n朋友\n"
    assert updated.dictionary == ""


def test_editor_conflict_preserves_both_files_until_reload(store, prefs):
    work = open_workspace(prefs)
    editor = WordListEditor(work, prefs, M.STOPWORDS)
    editor.text = "散步\n"
    store.files.stopwords.write_bytes("电影\n".encode())
    with pytest.raises(WordListChanged, match="重新加载"):
        editor.save()
    assert editor.review is None and editor.dirty and editor.text == "散步\n"
    assert work.inputs.lists == store.read() == WordListSnapshot("", "电影\n")
    with pytest.raises(ValueError, match="没有待确认"):
        editor.save(confirm=True)
    store.files.dictionary.write_bytes("北京\n".encode())
    with pytest.raises(WordListChanged):
        editor.save()
    assert store.read() == WordListSnapshot("北京\n", "电影\n")
    editor.reload()
    assert not editor.dirty and editor.text == "电影\n"
    editor.text += "散步\n"
    assert editor.save() == WordListSnapshot("北京\n", "电影\n散步\n")
    assert not editor.dirty


def test_move_confirmation_cannot_override_external_changes(store, prefs):
    store.files.dictionary.write_bytes("公园\r\n朋友\n".encode())
    store.files.stopwords.write_bytes("朋友\n".encode())
    work = open_workspace(prefs)
    editor = WordListEditor(work, prefs, M.STOPWORDS)
    assert not editor.text and editor.save() is None
    assert editor.review.decision == Decision.CLEAN
    assert editor.review.duplicates == store.read().duplicates == {"朋友"}
    editor.text = "公园\n"
    assert editor.review is None and editor.save() is None
    assert editor.review.moves == {"公园"}
    store.files.dictionary.write_bytes("公园\n书店\n".encode())
    with pytest.raises(WordListChanged):
        editor.save(confirm=True)
    assert editor.review is None and editor.text == "公园\n"
    assert store.read() == WordListSnapshot("公园\n书店\n", "朋友\n")
    with pytest.raises(ValueError, match="没有待确认"):
        editor.save(confirm=True)
    editor.reload()
    editor.text += "公园\n"
    assert editor.save() is None and editor.review.decision == Decision.MOVE
    assert editor.save(confirm=True) == WordListSnapshot("书店\n", "朋友\n公园\n")
    editor = WordListEditor(work, prefs, M.DICTIONARY)
    editor.text += "公园\n"
    assert editor.save() is None
    assert editor.save(confirm=True) == WordListSnapshot("书店\n公园\n", "朋友\n")


def test_legacy_duplicates_are_cleaned_only_after_confirmation(store, prefs):
    store.files.dictionary.write_bytes(b"walk\n")
    store.files.stopwords.write_bytes(b"walk\nbooks\n")
    editor = WordListEditor(open_workspace(prefs), prefs, M.DICTIONARY)
    assert editor.save() is None and editor.review.decision == Decision.CLEAN
    editor.cancel()
    assert store.read().duplicates == {"walk"}
    assert editor.save() is None
    assert editor.save(confirm=True) == WordListSnapshot("walk\n", "books\n")
