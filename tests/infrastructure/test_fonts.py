"""验证系统字体发现、目录缓存和字形覆盖检查。"""

import os
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock

from wordkeep.engines.cloud import WordCloudConfig, generate_wordcloud
from wordkeep.infrastructure.fonts import (
    SystemFont,
    cached_system_fonts,
    covering_font,
    font_catalog_path,
    list_system_fonts,
)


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


def test_system_font_choices_resolve_to_usable_paths(
    font_path, cloud_options, monkeypatch, tmp_path, caplog
):
    import matplotlib.font_manager

    config = WordCloudConfig(font_path, **cloud_options)

    broken = tmp_path / "unusable.ttf"
    broken.write_bytes(b"not a font")
    monkeypatch.setattr(
        matplotlib.font_manager,
        "findSystemFonts",
        lambda: [str(config.font_path), str(config.font_path), str(broken)],
    )
    fonts = list_system_fonts()
    assert len(fonts) == 1
    assert fonts[0].name
    assert fonts[0].path == config.font_path
    assert "Cannot open system font" in caplog.text
    result = generate_wordcloud({"coffee": 2}, replace(config, font_path=fonts[0].path))
    assert result.rendered_words == ("coffee",)


def test_font_coverage_checks_the_actual_face(tmp_path, font_path):
    missing = tmp_path / "absent.ttf"
    assert covering_font([missing, font_path], frozenset("WK")) == font_path
    assert covering_font([font_path], frozenset("拾言")) is None
