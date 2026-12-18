"""验证字体目录缓存的复用和失效条件。"""

import os
from pathlib import Path
from unittest.mock import Mock

from wordkeep.infrastructure.storage import cached_system_fonts, font_catalog_path
from wordkeep.infrastructure.system import SystemFont


def test_reuses_catalog_until_a_font_directory_changes(tmp_path: Path) -> None:
    profile = tmp_path / "profile"
    directory = tmp_path / "Fonts"
    directory.mkdir()
    first = SystemFont("First", directory / "First.ttf")
    first.path.touch()
    scan = Mock(return_value=(first,))

    assert cached_system_fonts(profile, scan) == (first,)
    assert cached_system_fonts(profile, scan) == (first,)
    scan.assert_called_once_with()

    stamp = directory.stat().st_mtime_ns
    second = SystemFont("Second", directory / "Second.ttf")
    second.path.touch()
    os.utime(directory, ns=(stamp, stamp + 1_000_000_000))
    scan.return_value = (first, second)
    assert cached_system_fonts(profile, scan) == (first, second)
    assert scan.call_count == 2

    font_catalog_path(profile).write_text("{", encoding="utf-8")
    assert cached_system_fonts(profile, scan) == (first, second)
    assert scan.call_count == 3


def test_failed_catalog_write_keeps_scanned_fonts(tmp_path, monkeypatch):
    from wordkeep.infrastructure.storage import font_catalog

    fonts = (SystemFont("示例", tmp_path / "font.ttf"),)
    path = font_catalog_path(tmp_path)
    path.parent.mkdir(parents=True)
    path.write_bytes(b"{}")
    save = Mock(side_effect=OSError("目录只读"))
    monkeypatch.setattr(font_catalog, "atomic_write", save)
    assert cached_system_fonts(tmp_path, lambda: fonts) == fonts
    save.assert_called_once()
    assert path.read_bytes() == b"{}"
