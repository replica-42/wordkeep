"""验证词表读取、逐行校验与个人词典优先级。"""

import pytest

from wordkeep.application.wordlist_store import load_word_list, load_word_lists


def test_word_files_accept_bom_but_abort_on_invalid_lines(tmp_path):
    path = tmp_path / "dict.txt"
    path.write_text("\ufeff喜欢\n\n猫\n", encoding="utf-8")
    assert load_word_list(path) == {"喜欢", "猫"}
    path.write_text("喜欢\n坏\x00词\n猫\n", encoding="utf-8")
    with pytest.raises(ValueError, match="entry 2"):
        load_word_list(path)
    path.write_bytes(b"\xff")
    with pytest.raises(UnicodeDecodeError):
        load_word_list(path)


def test_empty_word_files_and_missing_files(tmp_path):
    paths = tmp_path / "dict.txt", tmp_path / "stopwords.txt"
    for path in paths:
        with pytest.raises(FileNotFoundError):
            load_word_lists(*paths)
        path.touch()
    words = load_word_lists(*paths)
    assert words.dictionary == words.stopwords == frozenset()


def test_file_changes_only_affect_future_snapshots(tmp_path):
    dictionary, stopwords = tmp_path / "dict.txt", tmp_path / "stopwords.txt"
    dictionary.write_text("朋友", encoding="utf-8")
    stopwords.write_text("朋友\n晚上", encoding="utf-8")
    words = load_word_lists(dictionary, stopwords)
    dictionary.write_text("", encoding="utf-8")
    assert words.dictionary == {"朋友"}
    assert words.stopwords == {"晚上"}
    assert load_word_lists(dictionary, stopwords).stopwords == {"朋友", "晚上"}
