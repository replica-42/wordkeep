"""从设置页开启 MCP，用实际客户端和真实 Qt 工作台交替操作。"""

import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from unittest.mock import patch

import httpx
import pytest
from PySide6.QtCore import Qt, QUrl

from tests.agent.client import call, client
from tests.e2e.ui import application, launch
from wordkeep.agent.access import AgentSettings
from wordkeep.agent.connection import Connection
from wordkeep.qt.adapters import app_version


def remote(ui, action):
    """在独立客户端线程运行请求，窗口线程持续交付工作台回调。"""
    settings = AgentSettings.load(ui.root / "profile")
    url = ui.work.agent.state["url"]

    async def invoke():
        async with client(url, settings.token, version=app_version()) as session:
            return await action(session)

    with ThreadPoolExecutor(1) as worker:
        future = worker.submit(asyncio.run, invoke())
        ui.wait(future.done, "等待 MCP 客户端完成", timeout=90)
        return future.result()


def running(ui):
    """等待服务绑定完成，遇到启动失败时显示具体消息。"""
    ui.wait(
        lambda: ui.work.agent.state["running"] or ui.work.agent.state["error"],
        "启动本机 MCP 服务",
        timeout=30,
    )
    assert not ui.work.agent.state["error"], ui.work.agent.state["error"]


@pytest.mark.integration
def test_connected_window(tmp_path, model_home):
    """从客户端导入、分析、成图，手动换色后核对版本与导出，重启后拒绝旧请求。"""
    source = tmp_path / "记录.jsonl"
    source.write_text(
        '{"create_at":"2026-03-02","content":"和朋友去书店散步。"}\n'
        '{"create_at":"2026-03-04","content":"去书店和朋友买书。"}\n'
        '{"create_at":"2025-05-02","content":"往年的回忆。"}\n',
        encoding="utf-8",
    )
    with (
        patch("wordkeep.qt.viewmodels.agent.Connection", partial(Connection, port=0)),
        launch(application(), tmp_path, "mcp") as ui,
    ):
        assert (
            not ui.work.agent.state["enabled"]
            and not (tmp_path / "profile/agent.json").exists()
        )
        ui.click("openSettings")
        ui.click("settingsSection4")
        agent = ui.work.agent
        for role in ("source", "export", "mask"):
            agent.setFolder(role, QUrl.fromLocalFile(str(tmp_path)))
        ui.click("agentRemove-mask")
        assert not agent.state["mask"]
        ui.click("toggleAgent")
        running(ui)
        ui.checkpoint("connection")
        with patch("wordkeep.qt.viewmodels.agent.QGuiApplication") as gui:
            ui.click("copyAgentConfig")
            config = json.loads(gui.clipboard.return_value.setText.call_args.args[0])[
                "mcpServers"
            ]["wordkeep"]
        assert config["url"] == agent.state["url"]
        assert (
            config["headers"]["Authorization"]
            == "Bearer " + AgentSettings.load(tmp_path / "profile").token
        )
        ui.click("resetAgentToken")
        running(ui)
        with httpx.Client(trust_env=False) as http:
            assert (
                http.post(
                    agent.state["url"], headers=config["headers"], json={}
                ).status_code
                == 401
            )
        assert AgentSettings.load(tmp_path / "profile").token not in str(agent.state)

        async def read(session):
            return await call(session, "get_state")

        settings = remote(ui, read)
        assert settings["in_settings"]
        assert settings["unavailable"]["import"] == "settings"
        ui.click("backFromSettings")

        async def render(session):
            state = await read(session)
            imported = await call(
                session,
                "import_files",
                paths=[source.name],
                expected_version=state["version"],
            )
            scope = await call(
                session,
                "set_scope",
                kind="month",
                year=2026,
                month=3,
                expected_version=imported["version"],
            )
            analysis = await call(session, "analyze", expected_version=scope["version"])
            terms = await call(session, "list_terms")
            assert any(t["word"] == "朋友" for t in terms["terms"])
            return await call(
                session,
                "generate_cloud",
                expected_version=analysis["version"],
                thumbnail=True,
            )

        confirmed = remote(ui, render)
        ui.ready()
        assert ui.work.state["selectionKey"] == "3"
        assert ui.item("exportCloud").isEnabled()
        assert (
            ui.work.studio.cloud["wordCount"] == confirmed["output"]["rendered_words"]
        )
        ui.work.readTerm("朋友")
        ui.ready()
        selected = ui.work.reading
        assert selected and selected.document_count == 2
        visible = ui.work.matches.visible()

        async def originals(session):
            hits = await call(session, "search_documents", term="朋友")
            assert hits["total"] == 2
            assert [d["date"] for d in hits["documents"]] == [
                "2026-03-04",
                "2026-03-02",
            ]
            result = await call(
                session,
                "read_document",
                document_id=hits["documents"][1]["document_id"],
                expected_version=hits["version"],
            )
            assert result["text"] == "和朋友去书店散步。"
            assert result["version"] == confirmed["version"]

        remote(ui, originals)
        assert ui.work.reading is selected and ui.work.matches.visible() == visible
        ui.work.closeReader()
        ui.choose("cloudPalette", "viridis")
        ui.ready()

        async def export(session):
            await call(
                session,
                "export_png",
                expected_version=confirmed["version"],
                filename="旧图",
                error="revision_changed",
            )
            state = await read(session)
            return await call(
                session,
                "export_png",
                expected_version=state["version"],
                filename="新图",
            )

        exported = remote(ui, export)
        assert not (tmp_path / "旧图.png").exists()
        assert (tmp_path / "新图.png").read_bytes() == ui.work.api.workspace.output.png

        def hold(*args, cancelled, **kwargs):
            """由测试显式取消本次生成，确保在同一任务期间检查两个入口。"""
            assert cancelled.wait(90)

        async def change_mask(session):
            state = await read(session)
            assert state["unavailable"]["mask"] == "busy"
            await call(
                session,
                "set_mask",
                kind="none",
                expected_version=state["version"],
                error="busy",
            )

        with patch(
            "wordkeep.application.cloud.commands.generate_in_process", side_effect=hold
        ):
            task = ui.work.api.generate_cloud(force=True)
            try:
                assert not ui.item("chooseMaskImage").isEnabled()
                remote(ui, change_mask)
            finally:
                ui.work.api.cancel(task.task_id)
                ui.ready()
        ui.desktop.close_window()
        ui.desktop.activate()
        ui.wait(
            lambda: ui.item("cloudPalette").property("count") > 1,
            "等待工作台恢复",
            timeout=60,
        )
        running(ui)
        assert remote(ui, read)["version"] != exported["version"]
        ui.click("openSettings")
        ui.click("settingsSection4")
        url = ui.work.agent.state["url"]
        ui.click("toggleAgent")
        assert not ui.work.agent.state["enabled"]
        with httpx.Client(trust_env=False) as http, pytest.raises(httpx.ConnectError):
            http.post(url, json={})


def test_settings_removal_and_dates_in_window(tmp_path):
    """设置双向生效，移除最后一篇由窗口确认，日期输入期间两端同步暂停分析。"""
    article = tmp_path / "游记.txt"
    article.write_text("在西湖散步", encoding="utf-8")
    records = tmp_path / "记录.jsonl"
    records.write_text('{"create_at":"2026-03-02","content":"看书"}', encoding="utf-8")
    with (
        patch("wordkeep.qt.viewmodels.agent.Connection", partial(Connection, port=0)),
        launch(application(), tmp_path, "mcp-settings") as ui,
    ):
        ui.work.agent.setFolder("source", QUrl.fromLocalFile(str(tmp_path)))
        ui.work.agent.setEnabled(True)
        running(ui)

        def tool(name, **kwargs):
            """用独立连接操作当前窗口。"""
            return remote(ui, lambda session: call(session, name, **kwargs))

        initial = tool("get_state")
        updated = tool(
            "set_analysis_settings",
            min_occurrences=4,
            expected_version=initial["version"],
        )
        ui.click("openSettings")
        assert ui.item("minimumOccurrences").property("value") == 4
        ui.work.settings.edit("minimum", 3)
        tool(
            "set_analysis_settings",
            min_occurrences=1,
            expected_version=updated["version"],
            error="settings",
        )
        ui.click("backFromSettings")
        assert tool("get_state")["confirmation"] == "confirm_settings"
        ui.click("wordPromptSave")
        saved = tool("get_state")
        assert saved["analysis_settings"]["min_occurrences"] == 3

        tool("import_files", paths=[article.name], expected_version=saved["version"])
        hits = tool("search_documents")
        for button in ("articlePromptCancel", "articlePromptSave"):
            waiting = tool(
                "remove_article",
                document_id=hits["documents"][0]["document_id"],
                expected_version=hits["version"],
            )
            assert (
                waiting["status"] == "waiting"
                and waiting["reason"] == "confirm_replace"
            )
            assert "最后一篇" in ui.work.articles.state["prompt"]["title"]
            ui.click(button)
        empty = tool("get_state")
        assert empty["source"] == "empty" and article.is_file()

        loaded = tool(
            "import_files", paths=[records.name], expected_version=empty["version"]
        )
        ui.click("dateEntry")
        ui.key("dateEntry", Qt.Key_End)
        ui.key("dateEntry", Qt.Key_Backspace)
        assert not ui.item("analyzePosts").isEnabled()
        assert tool("get_state")["date_draft"]
        tool("analyze", expected_version=loaded["version"], error="invalid_period")
        tool("set_scope", kind="all", expected_version=loaded["version"])
        assert ui.item("analyzePosts").isEnabled()
        assert ui.item("dateEntry").property("text") == "2026-03-02"
        assert not tool("get_state")["date_draft"]
