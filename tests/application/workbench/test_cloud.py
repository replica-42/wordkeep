"""验证生成版本、固定布局换色与按字导出。"""

from zipfile import ZipFile

from PIL import Image

from wordkeep.application import (
    Action,
    Reason,
    Status,
)
from wordkeep.application.cloud import WorkspaceStore, render_mask
from wordkeep.application.workbench import open_workspace
from wordkeep.domain.cloud import TextMaskSettings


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
    control.finish(api.set_mask(mask))
    assert control.finish(pending, Status.BLOCKED).reason == Reason.REVISION_CHANGED
    assert not api.snapshot().has_output and api.snapshot().layout.mask == mask.name
    control.finish(api.set_mask(None))
    control.finish(api.generate_cloud())
    valid = api.revision
    assert api.generate_cloud().task_id is None and api.revision == valid
    control.finish(api.generate_cloud(force=True))
    assert api.revision.image > valid.image
    output = api.workspace.output
    recolor = api.set_layout("colormap", "viridis")
    assert recolor.kind == "recolor" and not api.snapshot().has_output
    control.finish(recolor)
    assert api.workspace.output.layout == output.layout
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
