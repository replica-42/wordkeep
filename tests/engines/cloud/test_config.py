"""检查词云配置与文字蒙版参数的取值范围。"""

import math
from pathlib import Path

import pytest

from wordkeep.engines.cloud import WordCloudConfig, generate_text_mask


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("width", 0),
        ("height", -1),
        ("max_words", True),
        ("width", 1.5),
        ("height", "1080"),
        ("scale", 0),
        ("scale", -1),
        ("scale", math.nextafter(4, 5)),
        ("scale", True),
        ("scale", float("nan")),
        ("scale", float("inf")),
        ("scale", "2"),
        ("colormap", None),
        ("colormap", " "),
        ("background_color", False),
        ("background_color", " "),
        ("prefer_horizontal", True),
        ("prefer_horizontal", -0.1),
        ("prefer_horizontal", 1.1),
        ("prefer_horizontal", float("nan")),
    ],
)
def test_invalid_rendering_settings_are_rejected(tmp_path, name, value, cloud_options):
    with pytest.raises(ValueError, match=name):
        WordCloudConfig(tmp_path / "font.ttf", **(cloud_options | {name: value}))


@pytest.mark.parametrize("scale", [0.0001, 0.1, 0.5, math.nextafter(1, 0)])
def test_scale_below_one_is_rejected_by_constructor(scale, font_path, cloud_options):
    with pytest.raises(ValueError, match="scale"):
        WordCloudConfig(font_path, **(cloud_options | {"scale": scale}))


def test_relative_font_is_rejected(cloud_options):
    with pytest.raises(ValueError, match="font_path"):
        WordCloudConfig(Path("font.ttf"), **cloud_options)


@pytest.mark.parametrize(
    "options",
    [
        {"text": "  "},
        {"font_size": 0},
        {"font_size": True},
        {"italic": 1},
        {"bold": 2},
        {"width": True},
        {"height": 65536},
        {"width": 8192, "height": 8192},
    ],
)
def test_text_mask_parameters(font_path, options):
    arguments = dict(text="Wordkeep", font_path=font_path, width=640, height=360)
    with pytest.raises(ValueError):
        generate_text_mask(**(arguments | options))
