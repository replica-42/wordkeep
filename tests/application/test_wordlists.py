"""验证词表读取、逐行校验与个人词典优先级。"""

import pytest

from wordkeep.application.settings import WordListStore


def test_word_files_accept_bom_but_abort_on_invalid_lines(tmp_path):
    store = WordListStore(tmp_path)
    path = store.files.dictionary
    path.write_text("\ufeff喜欢\n\n猫\n", encoding="utf-8")
    assert store.read().words.dictionary == {"喜欢", "猫"}
    path.write_text("喜欢\n坏\x00词\n猫\n", encoding="utf-8")
    with pytest.raises(ValueError, match="entry 2"):
        _ = store.read().words
    path.write_bytes(b"\xff")
    with pytest.raises(UnicodeDecodeError):
        store.read()


def test_empty_word_files_and_missing_files(tmp_path):
    store = WordListStore(tmp_path)
    for path in (store.files.dictionary, store.files.stopwords):
        path.unlink()
        with pytest.raises(FileNotFoundError):
            store.read()
        path.touch()
    words = store.read().words
    assert words.dictionary == words.stopwords == frozenset()


def test_file_changes_only_affect_future_snapshots(tmp_path):
    store = WordListStore(tmp_path)
    dictionary, stopwords = store.files.dictionary, store.files.stopwords
    dictionary.write_text("朋友", encoding="utf-8")
    stopwords.write_text("朋友\n晚上", encoding="utf-8")
    words = store.read().words
    dictionary.write_text("", encoding="utf-8")
    assert words.dictionary == {"朋友"}
    assert words.stopwords == {"晚上"}
    assert store.read().words.stopwords == {"朋友", "晚上"}
