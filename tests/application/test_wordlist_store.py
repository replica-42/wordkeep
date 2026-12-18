"""验证词表的共同加锁、冲突检查和失败回滚。"""

import pytest

from wordkeep.application.preferences import Preferences
from wordkeep.application.wordlist_store import WordListChanged
from wordkeep.application.wordlists import Decision, WordListEditor, save_edits
from wordkeep.application.workspace import open_workspace
from wordkeep.domain.analysis import StaleReason
from wordkeep.domain.articles import pasted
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
            store.save(before, before.edited({"walk": M.STOPWORDS}))
        assert err.value.current == store.read()
        assert store.files.stopwords.read_bytes() == b""


def test_second_failure_rolls_back_bom_and_crlf(store, monkeypatch):
    original = b"\xef\xbb\xbfwalk\r\nrun\r\n"
    store.files.dictionary.write_bytes(original)
    before = store.read()
    after = before.edited({"walk": M.STOPWORDS})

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
    after = before.edited({"walk": M.STOPWORDS, "keep": M.STOPWORDS})
    store.save(before, after)
    assert store.files.dictionary.read_bytes() == b"\xef\xbb\xbfrun\nread"
    assert store.files.stopwords.read_bytes() == b"  keep  \r\nrest\nwalk\r\n"
    assert after.edited({"walk": M.STOPWORDS}) == after


def test_bulk_undo_rebase_after_conflict_and_commit(store, prefs):
    store.files.dictionary.write_bytes("回家\n朋友\n".encode())
    store.files.stopwords.write_bytes("朋友\n".encode())
    work = open_workspace(prefs)
    work.replace_articles((pasted("", "朋友"),))
    work.accept_analysis(work.request(), AnalysisResult((), 1, 1))
    edits = work.edits
    edits.stage(["回家", "朋友"], M.STOPWORDS)
    edits.stage(["散步"], M.DICTIONARY)
    edits.remove("朋友")
    edits.undo()
    assert list(edits.pending) == ["回家", "朋友", "散步"]
    store.files.stopwords.write_bytes("电影\n".encode())
    with pytest.raises(WordListChanged):
        save_edits(work, prefs)
    assert len(edits.pending) == 3
    assert work.stale_reason == StaleReason.WORD_LISTS
    work.accept_analysis(work.request(), AnalysisResult((), 1, 1))
    saved = save_edits(work, prefs)
    assert not edits.pending and saved == store.read()
    assert saved.stopwords == "电影\n回家\n朋友\n"
    assert saved.dictionary == "散步\n"


def test_overwrite_requires_current_snapshot_and_explicit_reload(store, prefs):
    work = open_workspace(prefs)
    editor = WordListEditor(work, prefs, M.STOPWORDS)
    editor.text = "散步\n"
    store.files.stopwords.write_bytes("电影\n".encode())
    assert editor.save() is None and editor.review.decision == Decision.OVERWRITE
    editor.cancel()
    assert editor.dirty and editor.text == "散步\n"
    assert editor.save() is None
    store.files.dictionary.write_bytes("北京\n".encode())
    assert editor.save(confirm=True) is None
    assert editor.review.decision == Decision.OVERWRITE
    assert store.read() == WordListSnapshot("北京\n", "电影\n")
    assert editor.save(confirm=True) == WordListSnapshot("北京\n", "散步\n")
    assert not editor.dirty
    editor.text = "继续"
    editor.reload()
    assert not editor.dirty and editor.text == "散步\n"


def test_confirm_again_after_move_conflict_and_clean_duplicates(store, prefs):
    store.files.dictionary.write_bytes("公园\r\n朋友\n".encode())
    store.files.stopwords.write_bytes("朋友\n".encode())
    work = open_workspace(prefs)
    editor = WordListEditor(work, prefs, M.STOPWORDS)
    assert not editor.text and editor.save() is None
    assert editor.review.decision == Decision.CLEAN and store.read().duplicates == {
        "朋友"
    }
    editor.text = "公园\n"
    assert editor.review is None and editor.save() is None
    assert editor.review.moves == {"公园"}
    store.files.dictionary.write_bytes("公园\n书店\n".encode())
    assert (
        editor.save(confirm=True) is None
        and editor.review.decision == Decision.OVERWRITE
    )
    assert editor.save(confirm=True) is None and editor.review.decision == Decision.MOVE
    assert editor.save(confirm=True) == WordListSnapshot("书店\n", "公园\n")
    editor = WordListEditor(work, prefs, M.DICTIONARY)
    editor.text += "公园\n"
    assert editor.save() is None
    assert editor.save(confirm=True) == WordListSnapshot("书店\n公园\n", "")
