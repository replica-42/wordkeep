"""在临时用户目录验证桌面版配置格式与工作区恢复。"""

import json

import pytest
from PIL import Image

from wordkeep.application.cloud import (
    SavedLayout,
    WorkspaceStore,
    read_mask,
    render_mask,
)
from wordkeep.application.settings import Preferences, sync_inputs
from wordkeep.application.workbench import open_workspace
from wordkeep.domain.analysis import StaleReason
from wordkeep.domain.cloud import CloudSettings, Layout, TextMaskSettings
from wordkeep.engines.analysis import AnalysisResult


def test_defaults_and_legacy_paths_are_ignored(tmp_path):
    prefs = Preferences(tmp_path)
    assert not prefs.config_path.exists()
    assert prefs.inputs().config.min_occurrences == 2
    assert prefs.inputs().config.max_examples == 0
    assert prefs.log_level() == "WARNING"
    external = tmp_path / "旧词表.txt"
    external.write_bytes("旧数据".encode())
    prefs.word_lists.files.dictionary.write_bytes("图书馆".encode())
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
    assert prefs.inputs().config.min_occurrences == 2
    prefs.set_log_level("DEBUG")
    prefs.set_analysis(3)
    reopened = Preferences(tmp_path)
    assert (
        reopened.inputs().config.min_occurrences == 3
        and reopened.inputs().config.max_examples == 0
    )
    assert reopened.log_level() == "DEBUG"
    saved = json.loads(prefs.config_path.read_bytes())
    assert saved["custom"] == config["custom"]
    assert saved["analysis"] == {
        "min_occurrences": 3,
        "hanlp_home": "old",
    }
    assert external.read_bytes() == "旧数据".encode()
    assert saved["layout"] == config["layout"]


def test_legacy_batch_setting_does_not_invalidate_results(make_article, tmp_path):
    prefs = Preferences(tmp_path)
    work = open_workspace(prefs)
    work.replace_documents((make_article("散步"),))
    result = AnalysisResult((), 1, 1)
    work.accept_analysis(work.request(), result)
    revision = work.revision
    prefs.config_path.write_bytes(b'{"analysis":{"batch_size":0}}')
    sync_inputs(work, prefs)
    assert work.revision == revision
    assert work.current_analysis is result and work.lookup(work.request()) is result


def test_legacy_pane_settings_do_not_affect_analysis(tmp_path):
    prefs = Preferences(tmp_path)
    prefs.config_path.write_bytes(b'{"layout":"legacy"}')
    prefs.set_analysis(3)
    assert open_workspace(prefs).inputs.config.min_occurrences == 3
    assert json.loads(prefs.config_path.read_bytes())["layout"] == "legacy"


@pytest.mark.parametrize("value", [0, True, -1, 1.5, 2**53, "32"])
def test_invalid_settings_preserve_config(tmp_path, value):
    prefs = Preferences(tmp_path)
    prefs.set_analysis(2)
    saved = prefs.config_path.read_bytes()
    with pytest.raises(ValueError):
        prefs.set_analysis(value)
    assert saved == prefs.config_path.read_bytes()


def test_unreadable_inputs_disable_previous_results(make_article, tmp_path):
    prefs = Preferences(tmp_path)
    work = open_workspace(prefs)
    work.replace_documents((make_article("正文"),))
    work.accept_analysis(work.request(), AnalysisResult((), 1, 1))
    prefs.config_path.write_bytes(b'{"analysis":[]}')
    with pytest.raises(ValueError):
        sync_inputs(work, prefs)
    assert work.stale_reason == StaleReason.UNREADABLE
    with pytest.raises(ValueError):
        prefs.set_analysis(3)
    assert prefs.config_path.read_bytes() == b'{"analysis":[]}'


def test_legacy_files_restore_independently(tmp_path, font_path):
    prefs = Preferences(tmp_path)
    folder = tmp_path / "workspace"
    folder.mkdir()
    for key, value in {
        "cloud": {
            "width": 720,
            "height": 360,
            "scale": 8,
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
    assert work.layout.settings == CloudSettings(font_path, 720, 360, 80, "ocean", 4)
    assert work.mask_defaults() == TextMaskSettings("拾言", font_path, 720, 360)
    for name in ("text_mask", "cloud_zoom"):
        (folder / f"{name}.json").write_bytes(b"{")
    assert open_workspace(prefs).layout == work.layout


def test_save_restart_restores_only_applied_text_mask(
    make_article, tmp_path, font_path
):
    prefs = Preferences(tmp_path)
    work = open_workspace(prefs)
    applied = TextMaskSettings("WK", font_path, 600, 300, bold=True, italic=True)
    work.set_layout(
        Layout(
            CloudSettings(font_path, 900, 600, 80, "summer", 2), render_mask(applied)
        )
    )
    work.replace_documents((make_article("正文"),))
    store = WorkspaceStore(tmp_path)
    store.save(SavedLayout.capture(work))
    assert {p.name for p in store.directory.iterdir()} == {"cloud.json", "mask.json"}
    # 旧版编辑器留下的未应用文字应被忽略。
    draft = {"text": "草稿", "width": 500, "height": 300, "font_path": str(font_path)}
    (store.directory / "text_mask.json").write_text(json.dumps(draft), encoding="utf-8")
    reopened = open_workspace(Preferences(tmp_path))
    assert reopened.layout == work.layout and reopened.mask_defaults() == applied
    assert not reopened.documents and reopened.output is None
    image = tmp_path / "形状.png"
    Image.new("RGB", (250, 150)).save(image)
    reopened.set_layout(Layout(reopened.layout.settings, read_mask(image)))
    assert reopened.mask_defaults() == TextMaskSettings("拾言", font_path, 250, 150)
    store.save(SavedLayout.capture(reopened), "mask")
    final = open_workspace(prefs)
    assert final.layout.mask is None and final.layout.settings == work.layout.settings
    assert final.mask_defaults() == TextMaskSettings("拾言", font_path, 900, 600)
    assert json.loads((store.directory / "text_mask.json").read_bytes()) == draft


def test_invalid_active_mask_preserves_cloud_settings(tmp_path):
    prefs = Preferences(tmp_path)
    store = WorkspaceStore(tmp_path)
    settings = CloudSettings(width=720, height=360)
    store.save(SavedLayout(cloud=settings))
    (store.directory / "mask.json").write_bytes(b"{")
    assert open_workspace(prefs).layout == Layout(settings)


@pytest.mark.parametrize("section", ["text_mask", "cloud_zoom", "analysis_range"])
def test_validation_precedes_all_section_writes(tmp_path, section):
    store = WorkspaceStore(tmp_path)
    with pytest.raises(ValueError, match="未知工作区设置"):
        store.save(SavedLayout(), "cloud", section)
    assert not store.directory.exists()
