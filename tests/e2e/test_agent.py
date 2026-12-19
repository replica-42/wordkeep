"""验证 MCP 随窗口启停，用实际客户端和真实 Qt 工作台交替操作。"""

import asyncio
import json
import socket
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from zipfile import ZipFile

import httpx
import pytest
from PySide6.QtCore import Qt, QUrl

from tests.agent.client import call, client
from tests.e2e.ui import application, available_port, launch
from wordkeep.agent.access import AgentSettings
from wordkeep.agent.connection import local_url
from wordkeep.qt.adapters import app_version


def remote(ui, action):
    """在独立客户端线程运行请求，窗口线程持续交付工作台回调。"""
    url = ui.work.agent.state["url"]

    async def invoke():
        async with client(url, version=app_version()) as session:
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


def test_export_agent_packages(tmp_path):
    """关闭连接时从同一菜单导出三种格式，保留连接偏好。"""
    profile = tmp_path / "profile"
    disabled = AgentSettings(enabled=False, port=21432)
    disabled.save(profile)
    with launch(application(), tmp_path, "agent-packages") as ui:
        ui.click("openSettings")
        ui.click("settingsSection4")
        assert not ui.work.agent.state["enabled"]
        with patch("wordkeep.qt.viewmodels.agent.QGuiApplication") as gui:
            ui.click("copyInstallPrompt")
            prompt = gui.clipboard.return_value.setText.call_args.args[0]
            assert local_url(disabled.port) in prompt
        for name, member in (
            ("exportPortablePlugin", "plugin.json"),
            ("exportClaudePlugin", ".claude-plugin/plugin.json"),
            ("exportStandaloneSkill", "wordkeep/SKILL.md"),
        ):
            ui.click("exportAgentPackage")
            ui.checkpoint(name)
            path = ui.file(name, "agentPackageFile", f"{name}.zip")
            with ZipFile(path) as package:
                assert member in package.namelist()
                if member.endswith("plugin.json"):
                    mcp = ".mcp.json" if member.startswith(".") else "mcp.json"
                    config = json.loads(package.read(mcp))["mcpServers"]["wordkeep"]
                    assert config["url"] == local_url(disabled.port)
            assert path.name in ui.work.agent.state["notice"]
        assert AgentSettings.load(profile) == disabled
        assert not ui.work.agent.state["running"]


def test_invalid_agent_profile_keeps_window_offline(tmp_path):
    """损坏的配置留给用户处理，打开工作台时保留原文件。"""
    path = tmp_path / "profile/agent.json"
    path.parent.mkdir()
    path.write_text('{"enabled": true, "port": 0}', encoding="utf-8")
    with launch(application(), tmp_path, "agent-invalid") as ui:
        state = ui.work.agent.state
        assert state["error"] and not state["enabled"] and not state["running"]
        assert json.loads(path.read_text(encoding="utf-8"))["port"] == 0
        assert ui.item("importPosts").isEnabled()


def test_port_conflict_keeps_workbench_available(tmp_path):
    """占用端口后照常导入，从提示进入设置换端口，客户端直连同一份原文。"""
    profile = tmp_path / "profile"
    source = tmp_path / "游记.txt"
    source.write_text("西湖散步", encoding="utf-8")
    with socket.create_server(("127.0.0.1", 0)) as occupied:
        port = occupied.getsockname()[1]
        AgentSettings(port=port).save(profile)
        with launch(application(), tmp_path, "agent-conflict") as ui:
            warning = ui.item("agentWarning")
            ui.wait(warning.isVisible, "工作台显示端口占用提示")
            assert f"端口 {port} 已被占用" in warning.property("text")
            assert not ui.work.agent.state["running"]
            ui.checkpoint("warning")
            ui.file("importPosts", "postsFile", source.name)
            assert ui.work.api.snapshot().total_count == 1
            ui.click("resolveAgentError")
            field = ui.item("agentPort")
            assert field.isVisible() and field.property("text") == str(port)
            apply = ui.item("applyAgentPort")
            assert apply.property("text") == "重试连接"
            ui.checkpoint("port")
            for invalid in ("0", "65536", ""):
                field.setProperty("text", invalid)
                assert not apply.isEnabled()
            new_port = available_port()
            field.setProperty("text", str(new_port))
            ui.click("applyAgentPort")
            running(ui)
            expected = local_url(new_port)
            assert ui.work.agent.state["url"] == expected
            assert AgentSettings.load(profile) == AgentSettings(port=new_port)
            ui.checkpoint("connected")
            with patch("wordkeep.qt.viewmodels.agent.QGuiApplication") as gui:
                ui.click("copyAgentConfig")
                config = json.loads(
                    gui.clipboard.return_value.setText.call_args.args[0]
                )
                assert config["mcpServers"]["wordkeep"] == dict(
                    type="http", url=expected
                )
                ui.click("copyInstallPrompt")
                prompt = gui.clipboard.return_value.setText.call_args.args[0]
                assert expected in prompt and local_url(port) not in prompt
            ui.click("backFromSettings")
            assert not warning.isVisible()
            state = remote(ui, lambda session: call(session, "get_state"))
            assert state["total_count"] == 1

    with launch(application(), tmp_path, "agent-reopen") as ui:
        running(ui)
        assert ui.work.agent.state["url"] == expected


def test_retry_after_port_released(tmp_path):
    """占用解除后在原端口恢复连接，重试无需改写用户设置。"""
    with socket.create_server(("127.0.0.1", 0)) as occupied:
        port = occupied.getsockname()[1]
        AgentSettings(port=port).save(tmp_path / "profile")
        with launch(application(), tmp_path, "agent-retry") as ui:
            ui.click("resolveAgentError")
            occupied.close()
            with patch("wordkeep.agent.access.settings.atomic_write") as save:
                ui.click("applyAgentPort")
                running(ui)
                save.assert_not_called()
            assert ui.work.agent.state["url"] == local_url(port)
            assert remote(ui, lambda session: call(session, "get_state"))["in_settings"]


def test_change_port_while_listening(tmp_path):
    """保存失败保留原服务，成功后释放旧端口并在新端口接收请求。"""
    with launch(application(), tmp_path, "agent-change-port") as ui:
        running(ui)
        agent = ui.work.agent
        original = agent.state["url"]
        ui.click("openSettings")
        ui.click("settingsSection4")
        new_port = available_port()
        ui.click("agentPort")
        ui.key("agentPort", Qt.Key_End)
        for _ in str(agent.state["port"]):
            ui.key("agentPort", Qt.Key_Backspace)
        for digit in str(new_port):
            ui.key("agentPort", Qt.Key(ord(digit)), digit)
        with patch("wordkeep.agent.access.settings.atomic_write", side_effect=OSError):
            ui.key("agentPort", Qt.Key_Return)
        assert "保存失败" in agent.state["notice"]
        assert agent.state["running"] and agent.state["url"] == original
        ui.click("applyAgentPort")
        running(ui)
        assert agent.state["url"] == local_url(new_port)
        with httpx.Client(trust_env=False) as http, pytest.raises(httpx.ConnectError):
            http.post(original, json={})
        assert remote(ui, lambda session: call(session, "get_state"))["in_settings"]


def test_reading_focus_follows_visible_document(tmp_path):
    """同一时刻的记录只按当前全文标识区分，离开阅读时丢弃位置。"""
    diary = tmp_path / "同日.jsonl"
    diary.write_text(
        '{"create_at":"2026-03-03","content":"钥匙在蓝盒里。"}\n'
        '{"create_at":"2026-03-03","content":"地图在绿信封里。"}\n',
        encoding="utf-8",
    )
    with launch(application(), tmp_path, "reading-focus") as ui:
        running(ui)

        def state():
            return remote(ui, lambda session: call(session, "get_state"))

        assert "focus" not in state()
        ui.file("importPosts", "postsFile", diary.name)
        baseline = state()
        assert "focus" not in baseline
        seen = set()
        for index in (0, 1):
            ui.click(f"openArticle{index}")
            current = state()
            key = ui.work.documents.document["key"]
            assert current.pop("focus") == {"document_id": key}
            assert current == baseline
            seen.add(key)
            body = remote(
                ui,
                lambda session, key=key: call(
                    session,
                    "read_document",
                    document_id=key,
                    expected_version=baseline["version"],
                ),
            )
            assert body["text"] == ui.work.documents.document["plain"]
            ui.click("backFromReader")
            assert state() == baseline
        assert len(seen) == 2


@pytest.mark.integration
def test_term_focus_shares_selection_and_limits_payload(tmp_path, model_home):
    """验证单选、多选、跨页签、隐藏状态和多选响应预算。"""
    note = tmp_path / "候车室.txt"
    note.write_text(
        "书店。朋友。灯塔。渡船。地图。照片。码头。钥匙。铅笔。摄影师。火车。公园。"
        * 4,
        encoding="utf-8",
    )
    with launch(application(), tmp_path, "term-focus") as ui:
        running(ui)

        def state():
            return remote(ui, lambda session: call(session, "get_state"))

        ui.file("importPosts", "postsFile", note.name)
        doc = ui.work.documents.document["key"]
        assert state()["focus"] == {"document_id": doc}
        ui.click("analyzePosts")
        ui.ready()
        words = [row["word"] for row in ui.work.termPage["rows"]]
        assert len(words) >= 9
        ui.work.selectTerm(words[1])
        baseline = state()
        assert baseline.pop("focus") == {"words": [words[1]]}
        ui.click("selectTerms")
        assert state() == baseline
        for word in words[:2]:
            ui.click(f"selectTerm-{word}")
        assert state()["focus"] == {"words": words[:2]}
        ui.click("openSettings")
        assert "focus" not in state()
        ui.click("backFromSettings")
        ui.click("filesTab")
        assert "focus" not in state()
        ui.work.setDetailTab(0)
        assert state()["focus"] == {"words": words[:2]}
        for word in words[2:8]:
            ui.work.toggleTerm(word)
        current = state()
        assert current["focus"] == {"words": words[:8]}
        packed = json.dumps(current["focus"], ensure_ascii=False, separators=(",", ":"))
        assert len((',"focus":' + packed).encode()) <= 128
        ui.work.toggleTerm(words[8])
        assert state()["focus"] == {"word_count": 9}
        ui.click("selectTerms")
        assert state()["focus"] == {"words": [words[1]]}
        ui.work.readTerm(words[0])
        current = state()
        assert current.pop("focus") == {"document_id": doc, "words": [words[0]]}
        assert current == baseline
        ui.click("backFromReader")
        ui.click("sourcesTab")
        assert state()["focus"] == {"document_id": doc}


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
    with launch(application(), tmp_path, "mcp") as ui:
        running(ui)
        assert ui.work.agent.state["enabled"]
        initial = remote(ui, lambda session: call(session, "get_state"))
        assert initial["total_count"] == 0
        ui.click("openSettings")
        ui.click("settingsSection4")
        agent = ui.work.agent
        assert not {"mask", "source", "export"}.intersection(agent.state)
        ui.checkpoint("connection")
        with patch("wordkeep.qt.viewmodels.agent.QGuiApplication") as gui:
            ui.click("copyInstallPrompt")
            prompt = gui.clipboard.return_value.setText.call_args.args[0]
            assert agent.state["url"] in prompt and "get_state" in prompt
            assert "令牌" not in prompt and "Authorization" not in prompt
            ui.click("copyAgentConfig")
            config = json.loads(gui.clipboard.return_value.setText.call_args.args[0])[
                "mcpServers"
            ]["wordkeep"]
        assert config == {"type": "http", "url": agent.state["url"]}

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
                paths=[str(source)],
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
        selected = ui.work.documents.term
        assert selected and selected.document_count == 2
        visible = ui.work.documents.matches.visible()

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
        assert (
            ui.work.documents.term is selected
            and ui.work.documents.matches.visible() == visible
        )
        ui.work.closeReader()
        ui.choose("cloudPalette", "viridis")
        ui.ready()

        async def export(session):
            await call(
                session,
                "export_png",
                expected_version=confirmed["version"],
                filename=str(tmp_path / "旧图"),
                error="revision_changed",
            )
            state = await read(session)
            return await call(
                session,
                "export_png",
                expected_version=state["version"],
                filename=str(tmp_path / "新图"),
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
        saved = AgentSettings.load(tmp_path / "profile")
        ui.desktop.close_window()
        ui.desktop.activate()
        ui.wait(
            lambda: ui.item("cloudPalette").property("count") > 1,
            "等待工作台恢复",
            timeout=60,
        )
        running(ui)
        assert AgentSettings.load(tmp_path / "profile") == saved
        assert remote(ui, read)["version"] != exported["version"]
        ui.click("openSettings")
        ui.click("settingsSection4")
        url = ui.work.agent.state["url"]
        ui.click("toggleAgent")
        assert not ui.work.agent.state["enabled"]
        with httpx.Client(trust_env=False) as http, pytest.raises(httpx.ConnectError):
            http.post(url, json={})

    with launch(application(), tmp_path, "mcp-reopen-disabled") as ui:
        assert not ui.work.agent.state["enabled"]
        assert not ui.work.agent.state["running"]
        ui.click("openSettings")
        ui.click("settingsSection4")
        ui.click("toggleAgent")
        running(ui)
        assert AgentSettings.load(tmp_path / "profile") == saved


def test_settings_removal_and_dates_in_window(tmp_path):
    """设置双向生效，移除最后一篇由窗口确认，日期输入期间两端同步暂停分析。"""
    article = tmp_path / "游记.txt"
    article.write_text("在西湖散步", encoding="utf-8")
    records = tmp_path / "记录.jsonl"
    records.write_text('{"create_at":"2026-03-02","content":"看书"}', encoding="utf-8")
    with launch(application(), tmp_path, "mcp-settings") as ui:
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

        tool("import_files", paths=[str(article)], expected_version=saved["version"])
        hits = tool("search_documents")
        tool(
            "set_scope",
            kind="year",
            year=2026,
            expected_version=hits["version"],
            error="empty_scope",
        )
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
            assert "最后一篇" in ui.work.imports.state["prompt"]["title"]
            ui.click(button)
        empty = tool("get_state")
        assert empty["source"] == "empty" and article.is_file()

        loaded = tool(
            "import_files", paths=[str(records)], expected_version=empty["version"]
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


@pytest.mark.integration
def test_mixed_scope_read_and_remove_across_window_and_mcp(tmp_path, model_home):
    """窗口和 MCP 交替操作同一范围，核对命中、年度统计和移除回退。"""
    record = tmp_path / "日记.jsonl"
    record.write_text(
        '{"created_at":"2026-03-02","text":"和朋友去书店。"}', encoding="utf-8"
    )
    article = tmp_path / "游记.txt"
    article.write_text("朋友一起去书店。", encoding="utf-8")
    with launch(application(), tmp_path, "mixed-scope") as ui:
        running(ui)

        def tool(name, **kwargs):
            """用真实客户端查询或更新正在显示的工作台。"""
            return remote(ui, lambda session: call(session, name, **kwargs))

        ui.file("importPosts", "postsFile", record.name)
        ui.choose("analysisYear", "2026")
        before = tool("get_state")
        appended = tool(
            "import_files",
            mode="append",
            paths=[str(article)],
            expected_version=before["version"],
        )
        assert appended["source"] == "mixed" and appended["scope"] == "range"
        assert appended["scope_count"] == appended["outside_scope_count"] == 1
        assert "1 篇在当前范围外" in ui.work.state["status"]
        assert (
            ui.item("dateCoverage").property("text") == "共 2 篇 · 有日期 1 · 无日期 1"
        )
        assert ui.item("analyzePosts").property("text") == "分析 1 篇"
        ui.click("analysisYear")
        ui.key("analysisYear", Qt.Key_Home)
        ui.key("analysisYear", Qt.Key_Down)
        ui.key("analysisYear", Qt.Key_Return)
        undated = tool("get_state")
        assert undated["scope"] == "undated" and undated["period"] is None
        notes = tool("search_documents")
        assert notes["total"] == 1 and notes["documents"][0]["title"] == article.name
        ui.checkpoint("undated")
        all_docs = tool("set_scope", kind="all", expected_version=undated["version"])
        assert all_docs["scope_count"] == 2 and all_docs["scope"] == "all"
        assert ui.item("analysisYear").property("currentText") == "全部内容"
        ui.click("analyzePosts")
        ui.ready()
        term = ui.work.termDetail["word"]
        assert term and ui.work.termDetail["docs"] == 2
        ui.click("readTerm")
        hits = tool("search_documents", term=term)
        dated, note = hits["documents"]
        assert dated["date"] == "2026-03-02" and note["date"] is None
        assert [row["key"] for row in ui.work.documents.page["rows"]] == [
            dated["document_id"],
            note["document_id"],
        ]
        ui.checkpoint("mixed-hits")
        assert tool("get_state")["focus"] == {"words": [term]}
        ui.click("openArticle1")
        assert ui.work.documents.document["key"] == note["document_id"]
        assert tool("get_state")["focus"] == {
            "document_id": note["document_id"],
            "words": [term],
        }
        assert tool("read_document", document_id=note["document_id"])[
            "text"
        ] == article.read_text(encoding="utf-8")
        ui.click("backFromReader")
        assert tool("get_state")["focus"] == {"words": [term]}
        ui.click("backFromReader")
        scoped = tool("set_scope", kind="undated", expected_version=hits["version"])
        assert "focus" not in tool("get_state")
        assert ui.item("analysisYear").property("currentText") == "无日期"
        tool(
            "remove_article",
            document_id=dated["document_id"],
            expected_version=scoped["version"],
            error="invalid_argument",
        )
        ui.choose("analysisYear", "2026")
        ui.click("annualTab")
        ui.ready()
        assert ui.item("annualExcluded").isVisible()
        assert "1 篇" in ui.item("annualExcluded").property("text")
        assert len(ui.work.api.workspace.timeline.review.records) == 1
        ui.checkpoint("mixed-annual")
        ui.click("removeArticle0")
        assert (
            not ui.item("annualTab").isVisible()
            and not ui.item("analysisYear").isVisible()
        )
        assert ui.work.state["resultIndex"] == 0
        assert ui.work.documents.document["key"] == note["document_id"]
        assert ui.work.dropPosts([QUrl.fromLocalFile(str(record))])
        ui.ready()
        again = tool("search_documents")
        new_id = again["documents"][0]["document_id"]
        assert new_id != dated["document_id"]
        removed = tool(
            "remove_article",
            document_id=note["document_id"],
            expected_version=again["version"],
        )
        assert removed["dated_count"] == 1 and removed["undated_count"] == 0
        for button in ("articlePromptCancel", "articlePromptSave"):
            pending = tool(
                "remove_article",
                document_id=new_id,
                expected_version=removed["version"],
            )
            assert pending["status"] == "waiting"
            ui.click(button)
        assert (
            tool("get_state")["source"] == "empty"
            and record.is_file()
            and article.is_file()
        )


def test_mixed_file_review_and_cancel(tmp_path):
    """从 MCP 发起混选，窗口按文件勾选，取消时保留原有内容。"""
    note = tmp_path / "文章.txt"
    note.write_text("今天去书店", encoding="utf-8")
    records = tmp_path / "记录.ndjson"
    records.write_text(
        '{"created_at":"2026-01-01","text":"读书"}\n' * 2, encoding="utf-8"
    )
    with launch(application(), tmp_path, "mixed-review") as ui:
        running(ui)

        async def request(session):
            state = await call(session, "get_state")
            return await call(
                session,
                "import_files",
                paths=[str(note), str(records)],
                expected_version=state["version"],
            )

        pending = remote(ui, request)
        assert pending["reason"] == "import_review"
        assert ui.work.imports.candidates[1]["note"] == "2 篇原文"
        assert ui.item("acceptImport").property("text") == "导入 3 篇"
        assert ui.work.imports.preview["summary"] == "已选 2 个文件，共 3 篇原文"
        ui.checkpoint("mixed-selection")
        ui.click("importRow0")
        assert ui.item("acceptImport").property("text") == "导入 2 篇"
        assert ui.work.imports.preview["summary"] == "已选 1 个文件，共 2 篇原文"
        ui.click("importRow0")
        ui.click("importRow1")
        assert ui.item("acceptImport").property("text") == "导入 1 篇"
        assert ui.work.imports.preview["summary"] == "已选 1 个文件，共 1 篇原文"
        ui.click("cancelImport")
        assert ui.work.api.snapshot().total_count == 0
        remote(ui, request)
        ui.click("acceptImport")
        ui.ready()
        state = remote(ui, lambda session: call(session, "get_state"))
        assert (state["total_count"], state["dated_count"], state["undated_count"]) == (
            3,
            2,
            1,
        )
        ui.checkpoint("mixed-list")

        def tool(name, **arguments):
            """通过客户端操作同一个窗口的文件清单。"""
            return remote(ui, lambda session: call(session, name, **arguments))

        selected = tool("set_scope", kind="undated", expected_version=state["version"])
        ui.click("filesTab")
        listing = tool("list_files")
        assert [row["path"] for row in listing["files"]] == [
            row["path"] for row in ui.work.imports.files
        ]
        diary = next(row for row in listing["files"] if row["name"] == records.name)
        assert diary["document_count"] == 2 and selected["scope_count"] == 1
        args = dict(path=diary["path"], expected_version=listing["version"])
        for action in ("articlePromptCancel", "articlePromptSave"):
            pending = tool("remove_file", **args)
            assert pending["status"] == "waiting"
            assert tool("get_state")["task"]["kind"] == "remove_file"
            prompt = ui.work.imports.state["prompt"]
            assert (
                records.name in prompt["message"]
                and "2 篇在当前范围外" in prompt["message"]
            )
            ui.click(action)
            if action == "articlePromptCancel":
                assert tool("list_files") == listing
        assert ui.item("sourceFiles").property("count") == 1
        assert tool("list_files")["files"][0]["name"] == note.name
        assert records.exists() and note.exists()
        tool("remove_file", **args, error="revision_changed")
        ui.click("removeFile0")
        ui.click("articlePromptSave")
        assert tool("list_files")["files"] == []


def test_optional_dates_across_window_and_mcp(tmp_path):
    """两端从原文日期派生范围和时间精度，覆盖带日期的文章与无日期的记录。"""
    diary = tmp_path / "笔记.ndjson"
    diary.write_text(
        '{"content":"待办"}\n{"content":"出门","create_at":"2024-02-29T23:42-06:00"}\n',
        encoding="utf-8",
    )
    note = tmp_path / "2025-03-01 随笔.md"
    note.write_text("---\ndate: 2024-02-29T00:15+08:00\n---\n# 夜读", encoding="utf-8")
    trip = tmp_path / "2024-02-29 旅行.txt"
    trip.write_text("抵达", encoding="utf-8")
    with launch(application(), tmp_path, "document-dates") as ui:
        running(ui)
        ui.file("importPosts", "postsFile", diary.name)
        assert (
            ui.item("dateCoverage").property("text") == "共 2 篇 · 有日期 1 · 无日期 1"
        )
        assert ui.work.documents.page["rows"][1]["title"] == "无日期"

        async def add_articles(session):
            state = await call(session, "get_state")
            assert state["source"] == "records" and state["undated_count"] == 1
            return await call(
                session,
                "import_files",
                paths=[str(note), str(trip)],
                mode="append",
                expected_version=state["version"],
            )

        pending = remote(ui, add_articles)
        assert pending["reason"] == "import_review"
        assert ui.work.imports.preview["summary"] == "现有 2 篇，追加后 4 篇"
        ui.click("acceptImport")
        ui.ready()
        assert (
            ui.item("dateCoverage").property("text") == "共 4 篇 · 有日期 3 · 无日期 1"
        )
        assert ui.work.state["years"] == ["2024"]
        rows = ui.work.documents.page["rows"]
        assert rows[1]["location"].startswith("文档日期 2024-02-29 00:15+08:00")
        assert rows[2]["location"] == str(trip.resolve().parent)
        ui.checkpoint("dates")
        review = ui.work.api.workspace.timeline.review
        assert review.active_days == 1 and len(review.records) == 3
        assert sum(review.hours) == 2 and review.hours[0] == review.hours[23] == 1

        async def verify_dates(session):
            result = await call(session, "search_documents")
            assert [
                (d["title"], d["date"], d["time"], d["excerpt"])
                for d in result["documents"]
            ] == [
                (None, "2024-02-29", "23:42:00", "出门"),
                (note.name, "2024-02-29", "00:15:00", "夜读"),
                (trip.name, "2024-02-29", None, "抵达"),
                (None, None, None, "待办"),
            ]
            selected = await call(
                session,
                "set_scope",
                kind="hour",
                year=2024,
                hour=0,
                expected_version=result["version"],
            )
            assert selected["scope_count"] == 1

        remote(ui, verify_dates)
        (row,) = ui.work.documents.page["rows"]
        assert row["title"] == note.name and "00:15+08:00" in row["location"]
        ui.click("openArticle0")
        assert ui.work.documents.document["plain"] == "夜读"
