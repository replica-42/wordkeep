"""直接验证原始文件的比较与写入约定。"""

import pytest

from wordkeep.infrastructure.storage import WordListFiles, read_section, write_sections


def test_invalid_section_leaves_previous_sections_untouched(tmp_path):
    write_sections(tmp_path, {"layout": {"width": 1024}})
    with pytest.raises(ValueError):
        write_sections(tmp_path, {"layout": {"width": 2048}, "other": float("nan")})
    assert read_section(tmp_path / "layout.json") == {"width": 1024}
    assert not (tmp_path / "other.json").exists()


def test_conflict_returns_both_current_texts_verbatim(tmp_path):
    files = WordListFiles(tmp_path)
    original = files.read()
    current = ("\ufeff春天\r\n", "旅行\n")
    assert files.replace(original, current) is None
    assert files.replace(original, ("冬日", "山川")) == current
    assert files.read() == current
