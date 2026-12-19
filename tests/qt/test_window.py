"""验证工作台与 Qt 的通知、用户确认和窗口生命周期。"""

from pathlib import Path
from threading import Event, get_ident
from unittest.mock import patch

import pytest
from PySide6.QtCore import QUrl

from tests.e2e.ui import application, launch
from wordkeep.application import Reason, Status
from wordkeep.domain.cloud import TextMaskSettings
from wordkeep.domain.wordlists import Membership
from wordkeep.qt.adapters import license_files


@pytest.fixture
def ui(tmp_path, request):
    """每个测试创建独立的用户目录和主窗口。"""
    with launch(application(), tmp_path, request.node.name) as window:
        yield window


def test_document_rows_resize_after_import_and_removal(ui):
    """同时展示有摘要的记录与分行显示路径的文章，检查缩放和移除时的布局。"""
    warnings = []
    ui.desktop.engine.warnings.connect(warnings.extend)
    diary = ui.root / "沿途日记.jsonl"
    diary.write_text(
        '{"created_at":"2026-04-03T19:23:00","text":"沿海边散步。"}\n',
        encoding="utf-8",
    )
    note = ui.root / "海边随笔.txt"
    note.write_text("傍晚去书店。", encoding="utf-8")
    ui.work.api.import_files([diary, note])
    ui.ready()
    ui.click("acceptImport")
    ui.window.resize(900, 660)
    ui.click("openArticle0")
    assert ui.work.documents.document["plain"] == "沿海边散步。"
    updates = []
    ui.work.documents.pageChanged.connect(
        lambda: updates.append(ui.work.documents.page)
    )
    ui.window.resize(1440, 1000)
    ui.click("removeCurrentArticle")
    assert len(updates) == 1
    assert ui.work.documents.document["plain"] == "傍晚去书店。"
    assert not [
        error.toString()
        for error in warnings
        if error.url().fileName() == "DocumentPane.qml"
        and "recursive rearrange" in error.description()
    ]


def test_settings_conflict_and_quit(ui):
    """整表草稿遇到外部更新时保留，明确重载后再确认跨表移动。"""
    ui.click("openSettings")
    ui.click("settingsSection1")
    session = ui.work.settings
    api = ui.work.api
    session.edit("text", "旅行")
    lists = api.preferences.word_lists
    old = lists.read()
    lists.save(old, old.with_membership(["书店"], Membership.STOPWORDS))
    ui.click("saveSettings")
    assert ui.item("wordPromptSave").property("text") == "重新加载"
    ui.click("wordPromptCancel")
    assert ui.item("wordEditor").property("text") == "旅行"
    assert lists.read().dictionary == ""
    ui.click("saveSettings")
    ui.click("wordPromptSave")
    assert ui.item("wordEditor").property("text") == ""
    session.edit("text", "书店")
    assert not ui.window.close()
    assert api.confirmation == Reason.CONFIRM_SETTINGS
    ui.click("wordPromptSave")
    assert "移入" in session.state["prompt"]["message"]
    session.edit("text", "确认期间忽略")
    ui.click("wordPromptCancel")
    assert session.state["draft"]["text"] == "书店"
    assert lists.read().membership("书店") == Membership.STOPWORDS
    assert ui.window.isVisible()
    assert session.dirty
    ui.click("backFromSettings")
    ui.click("wordPromptSave")
    assert "移入" in session.state["prompt"]["message"]
    with patch.object(lists, "save", wraps=lists.save) as save:
        ui.click("wordPromptSave")
        save.assert_called_once()
    assert lists.read().membership("书店") == Membership.DICTIONARY
    assert not api.snapshot().in_settings
    assert api.confirmation is None


def test_settings_save_error_keeps_draft(ui):
    """离开时写入失败，保留修改并允许重新提交。"""
    ui.click("openSettings")
    ui.work.settings.edit("minimum", 3)
    ui.click("backFromSettings")
    with patch.object(
        ui.work.api.preferences, "set_analysis", side_effect=OSError("写入失败")
    ):
        ui.click("wordPromptSave")
    state = ui.work.settings.state
    assert state["dirty"] and not state["prompt"]
    assert state["error"] == "写入失败" and state["draft"]["minimum"] == 3
    assert ui.work.api.snapshot().in_settings and ui.work.api.confirmation is None
    ui.work.dismissError()
    ui.click("saveSettings")
    assert not ui.work.settings.dirty
    assert ui.work.api.snapshot().analysis_settings.min_occurrences == 3


def test_task_completion_and_reopen(ui):
    """回调在窗口线程交付，移除最后一篇需确认，重新打开时创建新的工作台。"""
    api = ui.work.api
    thread = get_ident()
    calls = []
    api.changed.connect(lambda: calls.append(get_ident()))
    article = ui.root / "一篇.txt"
    article.write_text("山村的早晨", encoding="utf-8")
    version = api.version
    operation = api.import_files([article], expected=version)
    ui.ready()
    assert operation.status == Status.SUCCEEDED
    assert len(calls) >= 2 and set(calls) == {thread}
    ui.click("removeCurrentArticle")
    assert api.confirmation == Reason.CONFIRM_REPLACE
    assert "最后一篇" in ui.work.imports.state["prompt"]["title"]
    ui.click("articlePromptCancel")
    assert api.snapshot().total_count == 1
    ui.click("removeCurrentArticle")
    ui.click("articlePromptSave")
    assert api.snapshot().source == "empty"
    assert article.is_file()
    assert ui.window.close()
    ui.wait(lambda: not ui.window or not ui.window.isVisible(), "关闭第一个窗口")
    ui.desktop.close_window()
    ui.desktop.activate()
    ui.wait(lambda: ui.window.isVisible(), "重新打开窗口")
    assert api.snapshot().closing
    assert ui.work.api is not api
    ui.ready()
    reopened = ui.work.api
    assert reopened.version != version
    assert (
        reopened.import_files([article], expected=version).reason
        == Reason.REVISION_CHANGED
    )
    current = reopened.import_files([article], expected=reopened.version)
    assert current.task_id != operation.task_id
    assert reopened.cancel(operation.task_id).reason == Reason.NOT_CANCELLABLE
    assert reopened.snapshot().task.id == current.task_id
    ui.ready()
    assert current.status == Status.SUCCEEDED


def test_close_during_job(ui):
    """后台仍持有导入结果时，请求关闭先取消任务，回调到达后再关窗。"""
    path = ui.root / "记事.txt"
    path.write_text("一份原文", encoding="utf-8")
    from wordkeep.application.sources import read_batch

    release = Event()
    started = Event()

    def read(*args):
        started.set()
        if not release.wait(20):
            raise TimeoutError("等待测试允许导入结束")
        return read_batch(*args)

    with patch("wordkeep.application.sources.commands.read_batch", new=read):
        job = ui.work.api.import_files([path])
        try:
            ui.wait(started.is_set, "导入已启动")
            assert not ui.window.close()
            assert job.status == Status.CANCELLING
        finally:
            release.set()
        ui.wait(lambda: job.done, "取消导入")
        ui.wait(
            lambda: not ui.desktop.window or not ui.window.isVisible(), "任务完成后关闭"
        )
        assert job.status == Status.CANCELLED


def test_only_applied_mask_restored(ui):
    """文字试排只保留在弹窗内，重开后恢复上次应用的配方。"""
    api = ui.work.api
    studio = ui.work.studio
    font = api.snapshot().layout.font
    assert font
    studio.previewTextMask("拾言", font, 600, 400, 0, True, True)
    ui.ready()
    assert studio.applyTextMask()
    ui.ready()
    assert api.workspace.layout.mask.recipe.text == "拾言"
    studio.previewTextMask("草稿", font, 600, 400, 0, False, False)
    ui.ready()
    studio.clearTextMaskPreview()
    ui.desktop.close_window()
    ui.desktop.activate()
    ui.wait(lambda: ui.item("cloudPalette").property("count") > 1, "恢复排版")
    ui.ready()
    settings = ui.work.studio.textMaskDefaults()
    assert settings["text"] == "拾言" and settings["bold"] and settings["italic"]
    assert ui.item("cloudZoom").property("currentIndex") == 0
    assert ui.work.studio.cloud["maskPreview"]
    image = ui.root / "图.png"
    assert ui.work.images.frames["mask"].save(str(image))
    ui.work.studio.chooseMask(QUrl.fromLocalFile(str(image)))
    ui.ready()
    assert ui.work.api.workspace.layout.mask.recipe is None
    ui.desktop.close_window()
    ui.desktop.activate()
    ui.wait(lambda: ui.item("cloudPalette").property("count") > 1, "恢复画布")
    assert ui.work.api.workspace.layout.mask is None


def test_mac_instance_forwards_activation(ui):
    """使用隔离目录验证进程锁与本机激活消息。"""
    with patch.object(ui.desktop, "activate") as activate:
        assert ui.desktop.claim_instance()
        assert not ui.desktop.claim_instance()
        ui.wait(lambda: activate.called, "已有窗口接收激活通知")
        activate.assert_called_once()


def test_local_licenses():
    """关于页列出的许可均可直接从根项目读取。"""
    assert all(p.read_text(encoding="utf-8").strip() for p in license_files().values())


def test_incomplete_dates_return_to_current_range(ui):
    """重新选择与原来相同的范围时，输入框也要结束临时编辑。"""
    path = ui.root / "记录.jsonl"
    path.write_text('{"create_at":"2026-01-02","content":"清晨散步"}', encoding="utf-8")
    api = ui.work.api
    api.import_files([path])
    ui.ready()
    revision = api.revision
    ui.work.setDates("2026-", "2026-01-02")
    assert not ui.item("analyzePosts").isEnabled()
    assert api.snapshot().date_draft
    assert api.analyze().reason == Reason.INVALID_PERIOD
    assert api.revision == revision
    ui.work.showAllYears()
    assert not api.snapshot().date_draft
    assert ui.item("analyzePosts").isEnabled()
    assert ui.work.state["start"] == "2026-01-02"
    assert api.revision == revision
    ui.work.setDates("2026-", "2026-01-02")
    ui.work.setDates("2026-01-", "2026-01-02")
    assert ui.work.state["start"] == "2026-01-"
    changes = []
    disconnect = api.changed.connect(lambda: changes.append(api.snapshot()))
    assert api.set_period("month", "13", year=2026).reason == Reason.INVALID_PERIOD
    assert ui.work.state["start"] == "2026-01-"
    api.set_period("month", "1", year=2026)
    disconnect()
    assert changes == [api.snapshot()]
    assert ui.work.state["start"] == "2026-01-01"
    assert not api.snapshot().date_draft
    assert ui.item("analyzePosts").isEnabled()


def test_property_notifications_do_not_issue_commands(ui):
    """属性更新只改变展示，保存和任务只来自显式操作。"""
    api = ui.work.api
    with (
        patch.object(api, "set_layout", wraps=api.set_layout) as update,
        patch.object(api, "analyze_year", wraps=api.analyze_year) as analyze,
        patch.object(api, "generate_cloud", wraps=api.generate_cloud) as generate,
    ):
        api.set_layout("width", 1000)
        for _ in range(3):
            api.changed.emit()
            ui.work.changed.emit()
            ui.work.studio.cloudChanged.emit()
        ui.ready()
        update.assert_called_once_with("width", 1000)
        analyze.assert_not_called()
        generate.assert_not_called()
        assert ui.work.studio.cloud["width"] == 1000


def test_mask_commands_preserve_open_editor_and_sync_applied_mask(ui):
    """预览保留弹窗的未应用文字，完整配方、图片与清除命令同步到排版控件。"""
    api = ui.work.api
    studio = ui.work.studio
    recipe = TextMaskSettings(
        "春", Path(api.snapshot().layout.font), 480, 300, bold=True
    )
    ui.click("createTextMask")
    ui.click("renderTextMask")
    ui.ready()
    draft, state = studio.textMask, api.snapshot()
    preview = api.preview_mask(recipe)
    assert preview.font_size and preview.data
    assert api.snapshot() == state and studio.textMask == draft
    assert ui.item("textMaskText").property("text") == "拾言"
    assert api.set_mask(recipe).reason == Reason.DIALOG
    ui.click("applyTextMask")
    ui.ready()
    assert studio.textMaskDefaults()["text"] == "拾言"
    assert api.set_mask(recipe, expected=api.version).status == Status.SUCCEEDED
    ui.ready()
    assert studio.cloud["textMaskApplied"] and studio.textMaskDefaults()["text"] == "春"
    assert (studio.cloud["width"], studio.cloud["height"]) == (480, 300)
    path = ui.root / "形状.png"
    path.write_bytes(preview.data)
    assert api.set_mask(path, expected=api.version).status == Status.SUCCEEDED
    ui.ready()
    assert studio.cloud["mask"] == path.name and not studio.cloud["textMaskApplied"]
    assert api.set_mask(None, expected=api.version).status == Status.SUCCEEDED
    assert not studio.cloud["maskImage"] and not studio.cloud["mask"]
