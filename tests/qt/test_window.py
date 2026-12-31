"""验证工作台与 Qt 的通知、用户确认和窗口生命周期。"""

import logging
from pathlib import Path
from threading import Event, get_ident
from unittest.mock import patch
from zipfile import ZipFile

import pytest
from PySide6.QtCore import QObject, Qt, QUrl, QUrlQuery
from PySide6.QtGui import QRawFont
from PySide6.QtTest import QTest

from tests.qt.ui import launch
from wordkeep.application import Preferences, Reason, Status, WorkbenchAPI
from wordkeep.domain.cloud import TextMaskSettings
from wordkeep.domain.wordlists import Membership
from wordkeep.qt.adapters import license_files, reading_family, reading_font
from wordkeep.qt.viewmodels.settings import SettingsSession
from wordkeep.qt.viewmodels.tables import PAGE_SIZE


@pytest.fixture
def ui(tmp_path, request, qtbot):
    """每个测试创建独立的用户目录和主窗口。"""
    with launch(qtbot, tmp_path, request.node.name) as window:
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
    ui.resize(900, 660)
    ui.click("openArticle0")
    assert ui.item("articleText").property("font").family() == reading_family()
    assert ui.work.documents.document["plain"] == "沿海边散步。"
    updates = []
    ui.work.documents.pageChanged.connect(
        lambda: updates.append(ui.work.documents.page)
    )
    ui.resize(1440, 1000)
    ui.click("removeCurrentArticle")
    assert len(updates) == 1
    assert ui.work.documents.document["plain"] == "傍晚去书店。"
    assert not [
        error.toString()
        for error in warnings
        if error.url().fileName() == "DocumentPane.qml"
        and "recursive rearrange" in error.description()
    ]


def test_file_tab_removes_all_documents_across_dates(ui):
    """先加载文章再追加 JSONL。文件页按来源管理所有日期的原文。"""
    note = ui.root / "随笔.txt"
    note.write_text("小城散步。", encoding="utf-8")
    diary = ui.root / "日记.jsonl"
    diary.write_text(
        '{"created_at":"2025-08-14","text":"山顶的晚霞。"}\n'
        '{"created_at":"2026-04-03","text":"沿海边散步。"}\n',
        encoding="utf-8",
    )
    ui.file("importPosts", "postsFile", note.name)
    ui.click("importPosts")
    ui.file("appendFile", "postsFile", diary.name)
    assert ui.work.documents.page["label"] == "共 3 篇原文"
    rows = ui.work.documents.page["rows"]
    assert sum(row["location"] == diary.name for row in rows) == 2
    ui.choose("analysisYear", "2026")
    ui.click("filesTab")
    assert ui.work.imports.files[0]["count"] == "2"
    ui.click("removeFile0")
    assert (
        "全部 2 篇原文，其中 1 篇在当前范围外"
        in ui.work.imports.state["prompt"]["message"]
    )
    ui.click("articlePromptCancel")
    assert ui.work.api.snapshot().total_count == 3
    ui.click("removeFile0")
    ui.click("articlePromptSave")
    assert ui.work.api.snapshot().scope_count == 1
    assert not ui.item("annualTab").isVisible()
    assert [f["name"] for f in ui.work.imports.files] == [note.name]
    ui.click("sourcesTab")
    assert ui.item("articleText").isVisible()
    ui.click("filesTab")
    ui.click("removeFile0")
    ui.click("articlePromptSave")
    assert not ui.work.imports.files and not ui.work.state["filename"]
    assert note.is_file() and diary.is_file()


def test_read_file_keeps_scope_and_document_search(ui):
    """单篇直接读全文，多篇可跨日期阅读，返回时恢复原有的搜索和范围。"""
    diary = ui.root / "日记.jsonl"
    diary.write_text(
        '{"created_at":"2025-08-14","text":"山顶的晚霞。"}\n'
        '{"created_at":"2026-04-03","text":"沿海边散步。"}\n',
        encoding="utf-8",
    )
    note = ui.root / "随笔.txt"
    note.write_text("小城散步。", encoding="utf-8")
    ui.work.api.import_files([diary, note], confirmed=True)
    ui.ready()
    ui.choose("analysisYear", "2026")
    ui.click("searchArticles")
    ui.key("searchArticles", Qt.Key_unknown, "海边")
    reader = ui.work.documents
    before = reader.page
    revision = ui.work.api.snapshot().revision
    ui.click("filesTab")
    ui.click("openFile1")
    assert ui.item("articleText").property("text") == "小城散步。"
    assert ui.item("backFromReader").property("text") == "返回文件列表"
    assert not ui.item("removeCurrentArticle").isVisible()
    ui.click("backFromReader")
    ui.click("openFile0")
    assert ui.item("readingWord").property("text") == diary.name
    assert [row["excerpt"] for row in reader.page["rows"]] == [
        "沿海边散步。",
        "山顶的晚霞。",
    ]
    ui.click("openArticle1")
    assert reader.document["plain"] == "山顶的晚霞。"
    assert ui.work.focus().document_id is None
    ui.click("backFromReader")
    ui.click("openArticle0")
    assert reader.document["positions"] == []
    assert ui.work.focus().document_id == reader.document["key"]
    ui.click("backFromReader")
    ui.click("backFromReader")
    assert ui.work.state["detailIndex"] == 2
    ui.click("sourcesTab")
    assert ui.item("searchArticles").property("text") == "海边"
    assert reader.page == before
    assert ui.work.api.snapshot().revision == revision

    # 从其他入口移除范围外的文件时，正在显示的原文也应关闭。
    ui.click("filesTab")
    ui.click("openFile1")
    ui.work.api.remove_file(note, confirmed=True)
    assert not reader.state["reading"]
    assert reader.page == before


def test_archive_reader_keeps_member_page(ui):
    """同名成员按压缩包内目录区分，读完回到文件内的原页。"""
    archive = ui.root / "日记.zip"
    with ZipFile(archive, "w") as output:
        for index in range(PAGE_SIZE + 1):
            output.writestr(f"卷{index:03d}/随笔.txt", f"散步日记 {index}")
    ui.work.api.import_files([archive], confirmed=True)
    ui.ready()
    ui.click("filesTab")
    ui.click("openFile0")
    ui.click("articlePagesNext")
    page = ui.work.documents.page
    assert page["page"] == 1
    assert page["rows"][0]["location"] == f"卷{PAGE_SIZE:03d}"
    ui.click("openArticle0")
    assert ui.work.documents.document["plain"] == f"散步日记 {PAGE_SIZE}"
    ui.click("backFromReader")
    assert ui.work.documents.page == page


def test_file_page_survives_reading_and_removal(ui):
    """在第二页打开全文和移除文件，直到末页清空才回到上一页。"""
    ui.resize(900, 660)
    paths = [ui.root / f"第{i:02d}天" / "笔记.txt" for i in range(18)]
    for path in paths:
        path.parent.mkdir()
        path.write_text(path.parent.name, encoding="utf-8")
    ui.work.api.import_files(paths, confirmed=True)
    ui.ready()
    ui.click("filesTab")
    ui.frame()
    size = ui.item("sourceFiles").property("count")
    assert 1 < len(paths) - size <= size
    ui.click("filePagesNext")
    ui.click("openFile0")
    assert ui.work.documents.document["plain"] == paths[size].parent.name
    ui.click("backFromReader")
    ui.click("removeFile0")
    assert str(paths[size].resolve()) in ui.work.imports.state["prompt"]["message"]
    ui.click("articlePromptSave")
    ui.click("openFile0")
    assert ui.work.documents.document["plain"] == paths[size + 1].parent.name
    ui.click("backFromReader")

    # 追加和移除唯一带日期的文件会改变列表高度，页码应保持不变。
    dated = ui.root / "附记.md"
    dated.write_text("---\ndate: 2026-04-03\n---\n春雨", encoding="utf-8")
    ui.work.api.import_files([dated], confirmed=True, append=True)
    ui.ready()
    ui.frame()
    last = ui.item("sourceFiles").property("count") - 1
    ui.click(f"removeFile{last}")
    assert dated.name in ui.work.imports.state["prompt"]["message"]
    ui.click("articlePromptSave")
    ui.frame()
    assert ui.item("filePagesPrevious").isEnabled()

    # 末页只剩一行时，阅读视图临时占用工具栏的空间也不能改变文件页码。
    for path in paths[size + 2 :]:
        ui.work.api.remove_file(path, confirmed=True)
    ui.click("openFile0")
    ui.click("backFromReader")
    ui.click("removeFile0")
    assert str(paths[size + 1].resolve()) in ui.work.imports.state["prompt"]["message"]
    ui.click("articlePromptSave")
    ui.frame()
    assert not ui.item("filePages").isVisible()
    ui.click("openFile0")
    assert ui.work.documents.document["plain"] == paths[0].parent.name


def test_settings_conflict_and_word_edit(ui):
    """词表默认只读，编辑时遇到外部更新可重载，移词在保存时确认。"""
    ui.click("openSettings")
    ui.click("settingsSection1")
    session = ui.work.settings
    api = ui.work.api
    assert ui.item("wordList").isVisible()
    assert ui.window.findChild(QObject, "wordEditor") is None
    session.edit("text", "忽略只读输入")
    assert not session.dirty
    ui.click("editWords")
    assert not ui.item("wordEditor").property("readOnly")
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
    assert ui.item("wordList").property("count") == 0
    ui.click("editWords")
    session.edit("text", "书店")
    ui.click("saveSettings")
    assert "移入" in session.state["prompt"]["message"]
    session.edit("text", "确认期间忽略")
    ui.click("wordPromptCancel")
    assert session.state["draft"]["text"] == "书店"
    assert lists.read().membership("书店") == Membership.STOPWORDS
    assert ui.window.isVisible()
    assert session.dirty
    ui.click("saveSettings")
    assert "移入" in session.state["prompt"]["message"]
    with patch.object(lists, "save", wraps=lists.save) as save:
        ui.click("wordPromptSave")
        save.assert_called_once()
    assert lists.read().membership("书店") == Membership.DICTIONARY
    assert ui.item("wordListRow0").property("text") == "书店"
    ui.click("settingsSection2")
    ui.click("editWords")
    ui.key("wordEditor", Qt.Key_X, "x")
    assert session.dirty and "x" in session.state["draft"]["text"]
    ui.click("cancelWordEdit")
    assert ui.item("wordList").property("count") == 0
    ui.click("editWords")
    session.edit("text", "取消")
    QTest.keyClick(ui.window, Qt.Key_Escape)
    ui.wait(lambda: not session.state["editingWords"], "退出编辑")
    assert ui.item("wordList").isVisible()
    ui.click("editWords")
    session.edit("text", "切换")
    ui.click("settingsSection1")
    ui.click("settingsSection2")
    assert ui.item("wordList").property("count") == 0
    ui.click("editWords")
    session.edit("text", "离开")
    ui.click("backFromSettings")
    assert "离开" not in lists.read().stopwords
    assert not api.snapshot().in_settings
    assert api.confirmation is None


def test_saved_word_lists_filter_and_edit_full_text(ui):
    """只读时按生效词条列出和筛选。编辑始终打开整表，切换后清除查询。"""
    ui.click("openSettings")
    ui.click("settingsSection1")
    ui.click("editWords")
    ui.work.settings.edit("text", "湖边\n海风\n 海风 \n\nAlpha\n")
    ui.click("saveSettings")
    assert ui.item("wordList").property("count") == 3
    assert ui.item("wordListRow0").property("text") == "Alpha"
    ui.click("wordListSearch")
    ui.key("wordListSearch", Qt.Key_A, "a")
    assert ui.item("wordList").property("count") == 1
    ui.click("editWords")
    assert "湖边" in ui.item("wordEditor").property("text")
    ui.click("cancelWordEdit")
    assert ui.item("wordList").property("count") == 3
    ui.click("wordListSearch")
    ui.key("wordListSearch", Qt.Key_Q, "q")
    assert ui.item("wordList").property("count") == 0
    ui.click("settingsSection2")
    assert ui.item("wordListSearch").property("text") == ""
    ui.click("settingsSection1")
    assert ui.item("wordList").property("count") == 3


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


def test_only_applied_mask_restored(ui, caplog):
    """文字试排只保留在弹窗内，重开后恢复上次应用的配方。"""
    api = ui.work.api
    studio = ui.work.studio
    font = api.snapshot().layout.font
    assert font
    studio.previewTextMask("拾言", font, 600, 400, 0, True, True)
    ui.ready()
    with caplog.at_level(logging.INFO, logger="wordkeep.qt.adapters.background"):
        assert studio.applyTextMask()
        ui.ready()
    assert any(
        message.startswith("预览任务 example 排队=")
        and "计算=" in message
        and "进程CPU=" in message
        and "线程CPU=" in message
        for message in caplog.messages
    )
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


def test_reading_font(qapp):
    """界面和分享卡使用同一内置字体，中文与数字由字体自身提供。"""
    family = reading_family()
    assert family in {"Source Han Serif CN VF", "思源宋体 CN VF"}
    for bold in (False, True):
        font = reading_font(22, bold=bold)
        assert font.family() == family
        raw = QRawFont.fromFont(font)
        assert all(raw.supportsCharacter(ord(c)) for c in "年度回顾0123456789，。:–")


def test_local_licenses(tmp_path):
    """关于页列出的每份许可都应返回对应文件的完整正文。"""
    api = WorkbenchAPI(Preferences(tmp_path))
    parent = QObject()
    try:
        session = SettingsSession(api, parent)
        files = license_files()
        assert session.aboutInfo()["licenses"] == list(files)
        font_license = session.licenseText("思源宋体 CN · SIL OFL 1.1")
        assert (
            "Adobe" in font_license
            and "SIL OPEN FONT LICENSE Version 1.1" in font_license
        )
        for name, path in files.items():
            expected = path.read_text(encoding="utf-8").strip()
            assert expected and session.licenseText(name) == expected
    finally:
        api.shutdown()


def test_about_and_support_links(ui):
    """在紧凑窗口点击各支持入口，邮件仅预填收件人和带版本、平台的主题。"""
    ui.work.openSettings(5)
    info = ui.work.settings.aboutInfo()
    version = ui.item("aboutVersion").property("text")
    assert info["version"] in version
    assert info["platform"] in version
    assert {"issues", "email"} <= {link["key"] for link in info["links"]}
    ui.checkpoint("about")
    ui.resize(900, 660)
    with patch("wordkeep.qt.viewmodels.settings.QDesktopServices") as desktop:
        desktop.openUrl.return_value = True
        for link in info["links"]:
            desktop.openUrl.reset_mock()
            ui.click("support-" + link["key"])
            desktop.openUrl.assert_called_once()
            (url,) = desktop.openUrl.call_args.args
            if link["key"] == "email":
                assert url.scheme() == "mailto"
                assert url.path() == ui.item("feedbackAddress").property("text")
                assert url.path() == "replica42@outlook.com"
                subject = f"拾言反馈 · {info['version']} · {info['platform']}"
                encoded = QUrl.fromEncoded(url.toEncoded())
                assert QUrlQuery(encoded).queryItems(QUrl.FullyDecoded) == [
                    ("subject", subject)
                ]
            else:
                assert url == QUrl(link["url"])
        assert not ui.item("supportError").isVisible()
    ui.checkpoint("compact")
    ui.click("backFromSettings")
    assert not ui.work.state["settings"]


def test_feedback_email_fallback(ui):
    """邮件应用打开失败时可以独立复制地址，复制不会再次打开邮件应用。"""
    ui.click("openSettings")
    ui.click("settingsSection5")
    ui.resize(900, 660)
    with (
        patch("wordkeep.qt.viewmodels.settings.QDesktopServices") as desktop,
        patch("wordkeep.qt.viewmodels.settings.QGuiApplication") as gui,
    ):
        desktop.openUrl.return_value = False
        ui.click("support-email")
        error = ui.item("supportError")
        assert error.isVisible() and "复制邮箱" in error.property("text")
        gui.clipboard.assert_not_called()
        ui.frame()
        ui.checkpoint("email-unavailable")
        ui.click("copyFeedbackEmail")
        gui.clipboard.return_value.setText.assert_called_once_with(
            "replica42@outlook.com"
        )
        assert not error.isVisible()
        desktop.openUrl.assert_called_once()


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
