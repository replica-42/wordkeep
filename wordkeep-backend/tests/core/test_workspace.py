from pathlib import Path

import pytest

from wordkeep_backend.core.workspace import WorkspaceStore


def test_desktop_history_round_trip_keeps_independent_sections(tmp_path: Path):
    store = WorkspaceStore(tmp_path)
    font = str(tmp_path / "字体.ttc")
    cloud = dict(
        font_path=font, width=900, height=600, max_words=80, colormap="ocean", scale=2
    )
    text = dict(
        text="拾言\n2026",
        font_path=font,
        width=400,
        height=300,
        font_size=None,
        bold=True,
        italic=True,
    )
    store.save({"cloud": cloud, "cloud_zoom": "50"})
    reopened = WorkspaceStore(tmp_path)
    reopened.save({"text_mask": text, "mask": {"kind": "text", "settings": text}})
    assert store.read() == {
        "cloud": cloud,
        "cloud_zoom": "50",
        "text_mask": text,
        "mask": {"kind": "text", "settings": text},
    }
    assert "拾言" in (store.directory / "text_mask.json").read_text(encoding="utf-8")
    assert not tuple(store.directory.glob("*.png"))
    reopened.save({"mask": {"kind": "file", "path": str(tmp_path / "蒙版.png")}})
    assert store.read()["text_mask"] == text
    assert store.read()["mask"] == {"kind": "file", "path": str(tmp_path / "蒙版.png")}
    reopened.save({"mask": None})
    assert store.read()["mask"] is None


def test_legacy_post_filters_are_ignored(tmp_path: Path):
    store = WorkspaceStore(tmp_path)
    store.directory.mkdir()
    (store.directory / "analysis_range.json").write_text(
        '{"from":"2026-03-01","to":"2026-03-31"}', encoding="utf-8"
    )
    (store.directory / "review_year.json").write_text('"2025"', encoding="utf-8")
    assert store.read() == {}
    for key in ("analysis_range", "review_year"):
        with pytest.raises(ValueError):
            store.save({key: None})


def test_previous_text_mask_settings_restore_as_regular(tmp_path: Path):
    store = WorkspaceStore(tmp_path)
    store.directory.mkdir()
    (store.directory / "text_mask.json").write_text(
        '{"text":"拾言","font_path":"","width":400,"height":300}', encoding="utf-8"
    )
    assert store.read()["text_mask"] == dict(
        text="拾言",
        font_path="",
        width=400,
        height=300,
        font_size=None,
        bold=False,
        italic=False,
    )


def test_invalid_section_does_not_overwrite_remembered_values(tmp_path: Path):
    store = WorkspaceStore(tmp_path)
    store.save({"cloud_zoom": "fit"})
    with pytest.raises(ValueError):
        store.save(
            {
                "cloud_zoom": "50",
                "text_mask": {"text": 42},
            }
        )
    assert store.read() == {"cloud_zoom": "fit"}
    (store.directory / "text_mask.json").write_text("{", encoding="utf-8")
    assert store.read() == {"cloud_zoom": "fit"}
