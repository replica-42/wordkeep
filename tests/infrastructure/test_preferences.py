"""在临时用户目录验证桌面版配置格式与工作区恢复。"""

import json
from dataclasses import replace

import pytest
from PIL import Image

from wordkeep.application.workspace import open_workspace, render_mask, sync_inputs
from wordkeep.domain.analysis import StaleReason
from wordkeep.domain.articles import pasted
from wordkeep.domain.cloud import CloudSettings, Layout, TextMaskSettings
from wordkeep.engines.analysis import AnalysisResult
from wordkeep.infrastructure.preferences import Preferences, profile_directory
from wordkeep.infrastructure.workspace import SavedLayout, WorkspaceStore, read_mask


def test_profile_locations_follow_desktop_conventions(monkeypatch, tmp_path):
    import sys
    from pathlib import Path

    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    assert profile_directory() == tmp_path / "Wordkeep"
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    assert profile_directory() == tmp_path / "Wordkeep"
    monkeypatch.setattr(sys, "platform", "darwin")
    assert profile_directory() == Path.home() / "Library/Application Support/Wordkeep"


def test_defaults_and_legacy_paths_are_ignored(tmp_path):
    prefs = Preferences(tmp_path)
    assert not prefs.config_path.exists()
    assert (
        prefs.inputs().batch_size == 32 and prefs.inputs().config.min_occurrences == 2
    )
    assert prefs.log_level() == "WARNING" and not prefs.splits()
    external = tmp_path / "旧词表.txt"
    external.write_bytes("旧数据".encode())
    prefs.word_lists.dictionary.write_bytes("图书馆".encode())
    config = {
        "analysis": {
            "dictionary_path": "old",
            "stopwords_path": str(external),
            "hanlp_home": "old",
            "batch_size": 64,
        },
        "custom": {"value": 1},
        "runtime": {"log_level": "INFO"},
        "layout": {"review": 0.25},
    }
    prefs.config_path.write_text(json.dumps(config), encoding="utf-8-sig")
    assert prefs.inputs().lists.words.dictionary == {"图书馆"}
    assert prefs.inputs().lists.words.stopwords == set()
    assert prefs.inputs().batch_size == 64
    prefs.set_log_level("DEBUG")
    prefs.set_analysis(80, 3)
    reopened = Preferences(tmp_path)
    assert (
        reopened.inputs().batch_size == 80
        and reopened.inputs().config.min_occurrences == 3
    )
    assert reopened.splits() == {"review": 0.25} and reopened.log_level() == "DEBUG"
    saved = json.loads(prefs.config_path.read_bytes())
    assert saved["custom"] == config["custom"]
    assert saved["analysis"] == {
        "batch_size": 80,
        "min_occurrences": 3,
        "hanlp_home": "old",
    }
    assert external.read_bytes() == "旧数据".encode()
    reopened.set_split("cloud", 0.8)
    assert prefs.splits()["cloud"] == 0.8
    reopened.reset_splits()
    assert prefs.splits() == dict.fromkeys(("workspace", "cloud", "review"))


@pytest.mark.parametrize("value", [0, True, -1, 1.5, 2**53, "32"])
def test_invalid_settings_preserve_config(tmp_path, value):
    prefs = Preferences(tmp_path)
    prefs.set_analysis(32, 2)
    saved = prefs.config_path.read_bytes()
    with pytest.raises(ValueError):
        prefs.set_analysis(value, 2)
    with pytest.raises(ValueError):
        prefs.set_analysis(32, value)
    assert saved == prefs.config_path.read_bytes()


def test_unreadable_inputs_disable_previous_results(tmp_path):
    prefs = Preferences(tmp_path)
    work = open_workspace(prefs)
    work.replace_articles((pasted("", "正文"),))
    work.accept_analysis(work.request(), AnalysisResult((), 1, 1))
    prefs.config_path.write_bytes(b'{"analysis":[]}')
    with pytest.raises(ValueError):
        sync_inputs(work, prefs)
    assert work.stale_reason == StaleReason.UNREADABLE
    with pytest.raises(ValueError):
        prefs.set_analysis(32, 3)
    assert prefs.config_path.read_bytes() == b'{"analysis":[]}'


def test_legacy_files_restore_independently(tmp_path, font_path):
    prefs = Preferences(tmp_path)
    folder = tmp_path / "workspace"
    folder.mkdir()
    for key, value in {
        "cloud": {
            "width": 720,
            "height": 360,
            "scale": 2,
            "max_words": 80,
            "colormap": "ocean",
            "font_path": str(font_path),
        },
        "mask": {"kind": "file", "path": "旧图片.png"},
        "text_mask": {"text": "拾言", "font_path": "", "width": 400, "height": 300},
        "cloud_zoom": "50",
        "review_year": "2024",
        "analysis_range": {"from": "2024-03-01"},
    }.items():
        (folder / f"{key}.json").write_text(json.dumps(value), encoding="utf-8")
    work = open_workspace(prefs)
    assert work.timeline is None and work.layout.mask is None
    assert work.layout.settings == CloudSettings(font_path, 720, 360, 80, "ocean", 2)
    assert (
        work.text_mask == TextMaskSettings("拾言", None, 400, 300) and work.zoom == "50"
    )
    (folder / "text_mask.json").write_bytes(b"{")
    assert open_workspace(prefs).text_mask is None
    assert open_workspace(prefs).layout == work.layout


def test_save_restart_draft_and_applied_mask_are_independent(tmp_path, font_path):
    prefs = Preferences(tmp_path)
    work = open_workspace(prefs)
    applied = TextMaskSettings("WK", font_path, 600, 300, bold=True, italic=True)
    work.text_mask = replace(applied, text="草稿")
    work.set_layout(
        Layout(
            CloudSettings(font_path, 900, 600, 80, "summer", 2), render_mask(applied)
        )
    )
    work.zoom = "100"
    work.replace_articles((pasted("", "正文"),))
    store = WorkspaceStore(tmp_path)
    store.save(SavedLayout.capture(work))
    assert "草稿" in (store.directory / "text_mask.json").read_text(encoding="utf-8")
    reopened = open_workspace(Preferences(tmp_path))
    assert reopened.layout == work.layout
    assert reopened.text_mask == work.text_mask and reopened.zoom == "100"
    assert not reopened.articles and reopened.output is None
    assert not list(store.directory.glob("*.png"))
    image = tmp_path / "形状.png"
    Image.new("RGB", (250, 150)).save(image)
    reopened.set_layout(Layout(reopened.layout.settings, read_mask(image)))
    store.save(SavedLayout.capture(reopened), "mask")
    final = open_workspace(prefs)
    assert final.layout.mask is None and final.text_mask == work.text_mask
    assert final.layout.settings == work.layout.settings
    assert not (store.directory / "analysis_range.json").exists()


def test_validation_precedes_all_section_writes(tmp_path):
    store = WorkspaceStore(tmp_path)
    store.save(SavedLayout(), "cloud_zoom")
    with pytest.raises(ValueError):
        store.save(SavedLayout(cloud_zoom="50"), "cloud_zoom", "analysis_range")
    assert store.read().cloud_zoom == "fit"
    with pytest.raises(ValueError):
        store.save(SavedLayout(cloud_zoom="bad"), "cloud", "cloud_zoom")
    assert not (store.directory / "cloud.json").exists()
