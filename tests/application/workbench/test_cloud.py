"""验证生成进程、版本、固定布局换色与按字导出。"""

import os
from concurrent.futures import CancelledError, ProcessPoolExecutor
from multiprocessing import active_children, parent_process
from threading import Event
from unittest.mock import patch
from zipfile import ZipFile

import pytest
from PIL import Image

from wordkeep.application import (
    Action,
    Reason,
    Status,
)
from wordkeep.application.cloud import WorkspaceStore, render_mask
from wordkeep.application.cloud import runner as cloud_runner
from wordkeep.application.workbench import open_workspace
from wordkeep.domain.cloud import TextMaskSettings


def _crash_render(*args, **kwargs):
    """模拟渲染子进程在返回结果前意外退出。"""
    if parent_process() is None:
        raise AssertionError("渲染需要在独立进程内运行")
    os._exit(1)


def test_only_new_layout_starts_a_process(analyzed, control):
    """每次排版各用一个进程，提前取消、复用和换色都不启动进程。"""
    api = analyzed
    existing = set(active_children())
    with patch.object(
        cloud_runner, "ProcessPoolExecutor", wraps=ProcessPoolExecutor
    ) as pools:
        stop = Event()
        stop.set()
        with pytest.raises(CancelledError):
            cloud_runner.generate_in_process(
                {"walk": 2}, api.workspace.layout.config(), mask=None, cancelled=stop
            )
        pools.assert_not_called()
        control.finish(api.generate_cloud())
        assert pools.call_count == 1
        assert not set(active_children()) - existing
        control.finish(api.generate_cloud())
        control.finish(api.set_layout("colormap", "viridis"))
        assert pools.call_count == 1
        control.finish(api.generate_cloud(force=True))
        assert pools.call_count == 2
        assert not set(active_children()) - existing


def test_render_process_failure_preserves_output_and_allows_retry(analyzed, control):
    """进程异常结束时保留上次成图，下一次生成重新启动进程。"""
    api = analyzed
    control.finish(api.generate_cloud())
    previous, revision = api.workspace.output, api.revision
    with patch.object(cloud_runner, "generate_wordcloud", _crash_render):
        failed = control.finish(api.generate_cloud(force=True), Status.FAILED)
    assert "词云生成进程意外退出" in failed.error
    assert api.workspace.output is previous and api.revision == revision
    assert api.snapshot().exportable
    control.finish(api.generate_cloud(force=True))
    assert api.revision.image > revision.image and not api.snapshot().error


def test_max_words_matches_snapshot_and_persisted_layout(api, control):
    control.finish(api.set_layout("max_words", 72))
    before = api.snapshot()
    assert before.layout.max_words == 72
    assert api.set_layout("words", 12).reason == Reason.INVALID_ARGUMENT
    assert api.snapshot() == before
    assert WorkspaceStore(api.preferences.profile).read().cloud.max_words == 72


def test_mask_preview_apply_and_remove_across_restarts(api, control, font_path):
    store = WorkspaceStore(api.preferences.profile)
    recipe = TextMaskSettings("WK", font_path, 540, 320, bold=True)
    preview = render_mask(recipe)
    assert store.read().mask is None
    control.finish(api.set_mask(preview))
    assert {p.name for p in store.directory.iterdir()} == {"mask.json"}
    assert open_workspace(api.preferences).mask_defaults() == recipe
    control.finish(api.set_mask(None))
    assert store.read().mask is None
    assert open_workspace(api.preferences).mask_defaults().text == "拾言"


def test_cloud_force_recolor_and_inflight_mask(analyzed, font_path, tmp_path, control):
    api = analyzed
    before = api.revision
    control.finish(api.set_layout("width", 320))
    assert api.set_layout("scale", 0).reason == Reason.INVALID_ARGUMENT
    assert before == api.revision
    pending = api.generate_cloud()
    mask = tmp_path / "mask.png"
    Image.new("RGB", (320, 180)).save(mask)
    assert api.unavailable(Action.MASK) == api.set_mask(mask).reason == Reason.BUSY
    control.finish(pending)
    assert api.snapshot().has_output and api.snapshot().layout.mask is None
    control.finish(api.set_mask(mask))
    assert not api.snapshot().has_output and api.snapshot().layout.mask == mask.name
    control.finish(api.set_mask(None))
    control.finish(api.generate_cloud())
    valid = api.revision
    assert api.generate_cloud().task_id is None and api.revision == valid
    control.finish(api.generate_cloud(force=True))
    assert api.revision.image > valid.image
    output = api.workspace.output
    assert output.renderer is None
    recolor = api.set_layout("colormap", "viridis")
    assert recolor.kind == "recolor" and not api.snapshot().has_output
    assert api.set_mask(None).reason == Reason.BUSY
    control.finish(recolor)
    assert api.workspace.output.layout == output.layout
    renderer = api.workspace.output.renderer
    assert renderer is not None and renderer.layout is output.layout
    control.finish(api.set_layout("colormap", "plasma"))
    assert api.workspace.output.renderer is renderer
    png, revision = api.workspace.output.png, api.revision
    api.clear_cache()
    assert api.workspace.output.renderer is None
    assert api.workspace.output.png == png and api.revision == revision
    control.finish(api.set_layout("scale", 2))
    assert api.unavailable(Action.EXPORT) == Reason.NO_OUTPUT
    assert not api.snapshot().exportable


def test_queued_zip_rechecks_revision_before_replacing_file(
    analyzed, font_path, tmp_path, control
):
    api = analyzed
    recipe = TextMaskSettings("WK", font_path, 540, 320, bold=True)
    control.finish(api.set_mask(render_mask(recipe)))
    control.finish(api.generate_cloud())
    # 蒙版固定了实际画布，修改普通画布的宽度仍能直接导出当前图片。
    output = api.workspace.output
    control.finish(api.set_layout("width", 640))
    assert api.workspace.output is output and api.snapshot().exportable
    path = tmp_path / "按字.zip"
    path.write_bytes(b"original")
    request = api.export_glyph_zip(path)
    control.run()
    api.workspace.configure(None)
    control.deliver()
    assert request.reason == Reason.REVISION_CHANGED
    assert path.read_bytes() == b"original"
    control.finish(api.refresh_inputs())
    control.finish(api.analyze())
    control.finish(api.generate_cloud())
    control.finish(api.export_glyph_zip(path.with_suffix(""), expected=api.revision))
    with ZipFile(path) as archive:
        assert archive.namelist() == ["01-W.png", "02-K.png"]


def test_complete_mask_inputs_preserve_analysis_and_preview_is_read_only(
    analyzed, control, font_path, tmp_path
):
    """预览不改变成图，应用、替换和清除蒙版始终保留同一份词频。"""
    api = analyzed
    control.finish(api.generate_cloud(expected=api.version))
    before = api.snapshot()
    image = api.workspace.output
    analysis = api.workspace.current_analysis
    assert (before.output.width, before.output.height) == (image.width, image.height)
    assert before.output.rendered_words == len(image.rendered_words)
    assert before.layout.mask_kind == "none"
    recipe = TextMaskSettings("WK", font_path, 500, 300, bold=True, italic=True)
    text_mask = api.preview_mask(recipe)
    path = tmp_path / "形状.png"
    Image.new("RGB", (250, 150)).save(path)
    picture = api.preview_mask(path)
    assert picture.data == path.read_bytes() and picture.font_size is None
    assert text_mask.font_size > 0 and text_mask.recipe == recipe
    with pytest.raises(ValueError, match="字体"):
        api.preview_mask(TextMaskSettings())
    assert api.snapshot() == before and api.workspace.output is image
    assert WorkspaceStore(api.preferences.profile).read().mask is None
    control.finish(api.set_mask(recipe, expected=before.version))
    applied = api.snapshot()
    assert applied.output is None and api.workspace.layout.mask == text_mask
    assert applied.layout.mask_kind == "text" and applied.layout.mask_recipe == recipe
    assert applied.layout.mask_font_size == text_mask.font_size
    assert WorkspaceStore(api.preferences.profile).read().mask == recipe
    control.finish(api.set_mask(recipe))
    assert api.snapshot() == applied
    control.finish(api.set_mask(path, expected=applied.version))
    layout = api.snapshot().layout
    assert layout.mask_kind == "image" and layout.mask_recipe is None
    assert (layout.width, layout.height, layout.mask) == (250, 150, path.name)
    assert api.workspace.layout.mask == picture
    assert WorkspaceStore(api.preferences.profile).read().mask is None
    control.finish(api.set_mask(None, expected=api.version))
    assert api.snapshot().layout == before.layout
    assert api.workspace.current_analysis is analysis
    assert api.revision.analysis == before.revision.analysis
