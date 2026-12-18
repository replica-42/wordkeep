"""验证系统字体的发现和字形覆盖检查。"""

from dataclasses import replace

from wordkeep.engines.cloud import WordCloudConfig, generate_wordcloud
from wordkeep.infrastructure.system import covering_font, list_system_fonts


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
