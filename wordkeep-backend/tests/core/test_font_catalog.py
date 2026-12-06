import os
from pathlib import Path
from unittest.mock import Mock

from wordkeep_backend.core.cloud import SystemFont
from wordkeep_backend.core.font_catalog import cached_system_fonts, font_catalog_path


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
