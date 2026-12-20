"""用真实字体、蒙版和 PNG 验证排版、换色和导出行为。"""

import json
import os
import subprocess
import sys
from dataclasses import replace
from io import BytesIO
from types import MappingProxyType
from zipfile import ZipFile

import numpy as np
import pytest
from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw, ImageOps
from wordcloud import WordCloud

from wordkeep.engines.cloud import (
    WordCloudConfig,
    export_glyph_zip,
    generate_text_mask,
    list_colormaps,
    recolor_wordcloud,
)
from wordkeep.engines.cloud import generate_wordcloud as render


def generate_wordcloud(frequencies, config, *, mask=None):
    return render(frequencies, config, mask=mask, seed=42)


@pytest.fixture
def config(font_path, cloud_options):
    return WordCloudConfig(font_path, **(cloud_options | {"width": 640, "height": 360}))


def encode(image):
    stream = BytesIO()
    image.save(stream, format="PNG")
    return stream.getvalue()


@pytest.mark.parametrize("masked", [True, False])
def test_recolor_preserves_positions_and_alpha_without_placing_words(
    config, monkeypatch, masked
):
    config = replace(config, background_color=None, colormap="ocean", scale=1.5)
    mask = (
        generate_text_mask("WK", config.font_path, 640, 360, bold=True).png
        if masked
        else None
    )
    first = generate_wordcloud(
        {"one": 6, "two": 4, "three": 3, "four": 2}, config, mask=mask
    )
    monkeypatch.setattr(
        WordCloud,
        "generate_from_frequencies",
        lambda *a, **kw: pytest.fail("palette changes must reuse the layout"),
    )
    changed = recolor_wordcloud(first.layout, "plasma")
    assert first.layout is changed.layout
    assert first.rendered_words == changed.rendered_words
    assert first.png != changed.png
    with Image.open(BytesIO(first.png)) as a, Image.open(BytesIO(changed.png)) as b:
        assert a.size == b.size
        assert a.getchannel("A").tobytes() == b.getchannel("A").tobytes()


@pytest.mark.parametrize(
    ("color", "orientation", "pixel"),
    [("white", 1, (255, 255, 255)), ("#102030", 0.4, (16, 32, 48))],
)
def test_supplied_terms_render_with_requested_style(
    config, monkeypatch, color, orientation, pixel
):
    rendered = []
    original = WordCloud.to_image

    def capture(cloud):
        rendered.append(cloud)
        return original(cloud)

    monkeypatch.setattr(WordCloud, "to_image", capture)
    frequencies = MappingProxyType({"the": 8, "C++": 5, "iPad Pro": 2, "rare": 1})
    result = generate_wordcloud(
        frequencies,
        replace(config, background_color=color, prefer_horizontal=orientation),
    )
    assert result.png.startswith(b"\x89PNG\r\n\x1a\n")
    assert result.rendered_words == ("the", "C++", "iPad Pro", "rare")
    assert dict(frequencies) == {"the": 8, "C++": 5, "iPad Pro": 2, "rare": 1}
    cloud = rendered[0]
    assert cloud.prefer_horizontal == orientation
    if orientation == 1:
        assert all(item[3] is None for item in cloud.layout_)
    assert cloud.words_ == {word: count / 8 for word, count in frequencies.items()}
    with Image.open(BytesIO(result.png)) as image:
        assert image.size == (result.width, result.height) == (640, 360)
        assert image.mode == "RGB"
        assert image.getpixel((0, 0)) == pixel
        assert np.any(np.asarray(image) != pixel)


def test_dimensions_and_font_sizes_follow_config_and_library(
    font_path, cloud_options, monkeypatch
):
    seen = []
    original = WordCloud.to_image

    def capture(cloud):
        seen.append(cloud)
        return original(cloud)

    monkeypatch.setattr(WordCloud, "to_image", capture)
    result = generate_wordcloud(
        {"coffee": 3}, WordCloudConfig(font_path, **cloud_options)
    )
    assert (result.width, result.height) == (1920, 1080)
    assert seen[0].min_font_size == WordCloud().min_font_size
    assert seen[0].max_font_size is None


@pytest.mark.parametrize("scale", [1, 1.0, 1.5, 2, 4])
def test_scale_controls_export_dimensions(config, scale):
    frequencies = {f"word{i:03}": 1 for i in range(400)}
    result = generate_wordcloud(frequencies, replace(config, scale=scale))
    assert result.rendered_words
    assert (result.width, result.height) == (int(640 * scale), int(360 * scale))
    with Image.open(BytesIO(result.png)) as image:
        assert image.size == (result.width, result.height)


@pytest.mark.parametrize("mode", ["RGB", "L", "RGBA", "P"])
def test_mask_bytes_set_dimensions_and_exclude_white_or_transparent_pixels(
    config, mode
):
    transparent = mode in ("RGBA", "P")
    mask = Image.new("RGBA", (360, 180), (0, 0, 0, 0) if transparent else "white")
    ImageDraw.Draw(mask).rectangle((100, 20, 339, 159), fill="black")
    mask = mask.convert(mode)
    result = generate_wordcloud(
        {"coffee": 4, "library": 3}, replace(config, scale=2), mask=encode(mask)
    )
    assert (result.width, result.height) == (720, 360)
    with Image.open(BytesIO(result.png)) as image:
        pixels = np.asarray(image)
        assert np.all(pixels[:, :200] == 255)
        assert np.all(pixels[:40] == 255)
        assert np.all(pixels[320:] == 255)
        assert np.any(pixels[40:320, 200:680] != 255)


@pytest.mark.parametrize("width,height", [(600, 800), (1000, 240)])
def test_text_mask_maximum_size_is_centered_and_fits(config, width, height):
    result = generate_text_mask("WORDKEEP", config.font_path, width, height)
    with Image.open(BytesIO(result.png)) as image:
        assert image.size == (width, height)
        bounds = ImageOps.invert(image.convert("L")).getbbox()
    assert bounds is not None
    left, top, right, bottom = bounds
    assert abs(left - (width - right)) <= 1
    assert abs(top - (height - bottom)) <= 1
    assert min(width - (right - left), height - (bottom - top)) <= len("WORDKEEP")
    assert result.font_size == result.max_font_size


def test_smaller_multiline_text_mask_can_be_used_without_a_file(config):
    text = "WORD\nKEEP"
    maximum = generate_text_mask(text, config.font_path, 420, 380)
    smaller = generate_text_mask(
        text, config.font_path, 420, 380, font_size=maximum.font_size // 2
    )
    assert smaller.font_size == maximum.font_size // 2
    assert smaller.max_font_size == maximum.font_size
    oversized = generate_text_mask(
        text, config.font_path, 420, 380, font_size=maximum.font_size + 1
    )
    assert oversized == maximum
    image = generate_wordcloud({"coffee": 4, "library": 3}, config, mask=smaller.png)
    assert (image.width, image.height) == (420, 380)
    with (
        Image.open(BytesIO(smaller.png)) as mask,
        Image.open(BytesIO(image.png)) as cloud,
    ):
        allowed = np.asarray(mask.convert("L")) == 0
        drawn = np.any(np.asarray(cloud) != 255, axis=-1)
    assert drawn.any()
    assert not (drawn & ~allowed).any()


def test_text_mask_styles_change_the_ink_and_fit_the_styled_bounds(config):
    def pixels(**settings):
        result = generate_text_mask("I\nII", config.font_path, 280, 180, **settings)
        with Image.open(BytesIO(result.png)) as image:
            return np.asarray(image.convert("L")) == 0

    regular = pixels(font_size=52)
    assert pixels(font_size=52, bold=True).sum() > regular.sum()
    italic = pixels(font_size=52, italic=True)
    top, bottom = np.where(italic.any(axis=1))[0][[0, -1]]
    assert np.where(italic[top])[0].mean() > np.where(italic[bottom])[0].mean()
    assert not np.array_equal(italic, regular)
    y, x = np.where(pixels(bold=True, italic=True))
    assert abs(x.min() + x.max() - 279) <= 1
    assert abs(y.min() + y.max() - 179) <= 1
    assert y.max() - y.min() >= 175


@pytest.mark.parametrize("scale", [1.0, 1.5])
@pytest.mark.parametrize("background", [None, "white"])
def test_glyph_zip_keeps_original_cloud_colors_and_character_order(
    config, scale, background
):
    with TTFont(config.font_path) as font:
        shapes = font.getBestCmap()
        for cmap in font["cmap"].tables:
            if cmap.isUnicode():
                cmap.cmap.update(
                    {ord("拾"): shapes[ord("W")], ord("、"): shapes[ord(",")]}
                )
        font.save(config.font_path)
    mask = generate_text_mask(
        "拾1、\r\n拾 /2", config.font_path, 640, 360, bold=True, italic=True
    )
    assert [glyph.text for glyph in mask.glyphs] == list("拾1、拾/2")
    cloud = generate_wordcloud(
        {"I": 8, "hi": 5, "it": 3},
        replace(config, scale=scale, background_color=background),
        mask=mask.png,
    )
    archive = export_glyph_zip(cloud.png, mask.glyphs, scale)
    assert archive == export_glyph_zip(cloud.png, mask.glyphs, scale)
    with ZipFile(BytesIO(archive)) as files, Image.open(BytesIO(cloud.png)) as source:
        assert source.mode == ("RGBA" if background is None else "RGB")
        if background is None:
            with Image.open(BytesIO(mask.png)) as image:
                mask_pixels = np.asarray(image.convert("L"))
            rows = ((np.arange(source.height) + 0.5) / scale).astype(int)
            cols = ((np.arange(source.width) + 0.5) / scale).astype(int)
            allowed = mask_pixels[np.ix_(rows, cols)] == 0
            alpha = np.asarray(source.getchannel("A"))
            assert not alpha[~allowed].any()
            assert (alpha[allowed] == 0).any()
            assert ((alpha > 0) & (alpha < 255)).any()
        assert files.testzip() is None
        assert files.namelist() == [
            "01-拾.png",
            "02-1.png",
            "03-、.png",
            "04-拾.png",
            "05-U+002F.png",
            "06-2.png",
        ]
        colored = 0
        transparent = 0
        for filename, glyph in zip(files.namelist(), mask.glyphs, strict=True):
            with (
                Image.open(BytesIO(files.read(filename))) as part,
                Image.open(BytesIO(glyph.png)) as stencil,
            ):
                left, top = int(glyph.x * scale), int(glyph.y * scale)
                assert part.mode == source.mode
                pixels = np.asarray(part)
                if background is None:
                    ink = pixels[..., 3] > 0
                    transparent += (~ink).sum()
                else:
                    ink = np.any(pixels != 255, axis=-1)
                original = np.asarray(
                    source.crop((left, top, left + part.width, top + part.height))
                )
                assert np.array_equal(pixels[ink], original[ink])
                if scale == 1:
                    allowed = np.asarray(stencil)
                    assert not (ink & ~allowed).any()
                    assert np.array_equal(pixels[allowed], original[allowed])
                colored += ink.sum()
        assert colored > 0
        if background is None:
            assert transparent > 0


def test_max_words_uses_counts_and_a_stable_tie_order(config):
    result = generate_wordcloud(
        {"zebra": 3, "alpha": 3, "coffee": 10}, replace(config, max_words=2)
    )
    assert result.rendered_words == ("coffee", "alpha")


def test_result_reports_only_words_that_fit(config):
    frequencies = {f"word{i:03}": 1 for i in range(400)}
    result = generate_wordcloud(frequencies, replace(config, width=160, height=80))
    assert 0 < len(result.rendered_words) < len(frequencies)
    assert len(set(result.rendered_words)) == len(result.rendered_words)
    assert set(result.rendered_words) <= frequencies.keys()


@pytest.mark.parametrize(
    "frequencies",
    [
        {},
        {"": 1},
        {"  ": 1},
        {1: 1},
        {"coffee": 0},
        {"coffee": -1},
        {"coffee": True},
        {"coffee": 1.5},
        {"coffee": "2"},
    ],
)
def test_invalid_frequencies_are_rejected(config, frequencies):
    with pytest.raises(ValueError):
        generate_wordcloud(frequencies, config)


def test_unusable_resources_fail_instead_of_returning_blank_images(config, tmp_path):
    with pytest.raises(FileNotFoundError, match="missing.ttf"):
        generate_wordcloud(
            {"coffee": 1}, replace(config, font_path=tmp_path / "missing.ttf")
        )
    broken = tmp_path / "broken.ttf"
    broken.write_bytes(b"not a font")
    with pytest.raises(OSError):
        generate_wordcloud({"coffee": 1}, replace(config, font_path=broken))
    with pytest.raises(OSError):
        generate_wordcloud({"coffee": 1}, config, mask=b"not an image")
    with pytest.raises(TypeError, match="image bytes"):
        generate_wordcloud({"coffee": 1}, config, mask=tmp_path / "mask.png")
    with pytest.raises(ValueError):
        generate_wordcloud(
            {"coffee": 1}, config, mask=encode(Image.new("RGB", (100, 100), "white"))
        )
    with pytest.raises(ValueError):
        generate_wordcloud({"coffee": 1}, replace(config, width=1, height=1))


def test_colormap_choices_are_validated(config):
    choices = list_colormaps()
    assert "ocean" in choices and "viridis" in choices
    assert choices == tuple(sorted(set(choices)))
    result = generate_wordcloud({"coffee": 2}, replace(config, colormap="viridis"))
    assert result.rendered_words == ("coffee",)
    with pytest.raises(ValueError, match="unknown colormap"):
        generate_wordcloud({"coffee": 2}, replace(config, colormap="not-a-colormap"))


def test_installed_editable_package_renders_outside_the_project_without_hanlp(
    config, tmp_path, cloud_options
):
    environment = os.environ.copy()
    environment.pop("PYTHONPATH", None)
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    environment["PYTHONIOENCODING"] = "utf-8"
    script = """
import json
import sys
from importlib.metadata import distribution
from pathlib import Path
from wordkeep.engines.cloud import WordCloudConfig, generate_wordcloud
forbidden = {"hanlp", "wordkeep.engines.analysis", "PySide6", "executorch"}
assert forbidden.isdisjoint(sys.modules)
assert "matplotlib" not in sys.modules
config = WordCloudConfig(Path(sys.argv[1]), **json.loads(sys.argv[2]))
result = generate_wordcloud({"coffee": 5, "library": 2}, config)
assert forbidden.isdisjoint(sys.modules)
assert "matplotlib.pyplot" not in sys.modules
assert "matplotlib.font_manager" not in sys.modules
editable = json.loads(distribution("wordkeep").read_text("direct_url.json"))
assert editable["dir_info"]["editable"] is True
print(json.dumps([result.width, result.height, result.rendered_words]))
"""
    completed = subprocess.run(
        [
            sys.executable,
            "-c",
            script,
            str(config.font_path),
            json.dumps(cloud_options | {"width": 320, "height": 180, "scale": 2}),
        ],
        cwd=tmp_path,
        env=environment,
        capture_output=True,
        encoding="utf-8",
        check=True,
        timeout=30,
    )
    assert json.loads(completed.stdout) == [640, 360, ["coffee", "library"]]


def test_seed_controls_layout_and_does_not_change_inputs(config):
    counts = {f"word{i}": 20 - i for i in range(20)}
    first = render(counts, config, seed=0)
    assert first == render(dict(reversed(counts.items())), config, seed=0)
    assert render(counts, config, seed=12).layout != first.layout


def test_render_uses_library_randomness_by_default(config, monkeypatch):
    states = []
    original = WordCloud.generate_from_frequencies

    def record(cloud, *args, **kwargs):
        states.append(cloud.random_state)
        return original(cloud, *args, **kwargs)

    monkeypatch.setattr(WordCloud, "generate_from_frequencies", record)
    render({"hello": 2, "world": 1}, config)
    assert states[0] is None


def test_recolor_reuses_mask_even_when_original_bytes_are_unavailable(
    config, monkeypatch
):
    mask = generate_text_mask("WK", config.font_path, 377, 221).png
    result = render(
        {"one": 2, "two": 1},
        replace(config, scale=1.5, background_color=None),
        mask=mask,
        seed=11,
    )
    from wordkeep.engines.cloud import render as renderer

    monkeypatch.setattr(
        renderer, "decode_mask", lambda data: pytest.fail("decoded mask twice")
    )
    changed = recolor_wordcloud(result.layout, "viridis")
    assert changed.layout is result.layout
    assert (changed.width, changed.height) == (565, 331)
    with (
        Image.open(BytesIO(result.png)) as before,
        Image.open(BytesIO(changed.png)) as after,
    ):
        assert before.getchannel("A").tobytes() == after.getchannel("A").tobytes()


def test_glyph_export_requires_matching_stencils(config):
    cloud = generate_wordcloud({"one": 1}, config)
    with pytest.raises(ValueError, match="glyphs"):
        export_glyph_zip(cloud.png, (), 1)
    glyph = generate_text_mask("W", config.font_path, 300, 200).glyphs[0]
    with pytest.raises(ValueError, match="coordinates"):
        export_glyph_zip(cloud.png, [replace(glyph, x=-1)], 1)
    with pytest.raises(ValueError, match="dimensions"):
        export_glyph_zip(cloud.png, [replace(glyph, x=cloud.width - 1)], 1)
