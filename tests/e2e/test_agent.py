"""验证 MCP 随窗口启停，用实际客户端和真实 Qt 工作台交替操作。"""

from unittest.mock import patch

import pytest

from tests.agent.client import call
from tests.qt.agent import remote, running
from tests.qt.ui import launch
from wordkeep.agent.access import AgentSettings


@pytest.mark.integration
def test_connected_window(qtbot, tmp_path, model_home):
    """客户端连续完成批量导入、分析和成图，手动换色后核对导出，重启后核对版本。"""
    source = tmp_path / "记录.jsonl"
    source.write_text(
        '{"create_at":"2026-03-02","content":"和朋友去书店散步。"}\n'
        '{"create_at":"2026-03-04","content":"去书店和朋友买书。"}\n',
        encoding="utf-8",
    )
    note = tmp_path / "2025-05-02.txt"
    note.write_text("往年的回忆。", encoding="utf-8")
    extra = tmp_path / "随笔.md"
    extra.write_text("街边新开了一家旧书店。", encoding="utf-8")
    with launch(qtbot, tmp_path, "mcp") as ui:
        running(ui)
        assert ui.work.agent.state["enabled"]
        initial = remote(ui, lambda session: call(session, "get_state"))
        assert initial["total_count"] == 0

        async def render(session):
            state = await call(session, "get_state")
            imported = await call(
                session,
                "import_files",
                paths=[str(source), str(note)],
                expected_version=state["version"],
            )
            assert imported["status"] == "succeeded" and imported["imported_count"] == 3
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
        image = ui.work.studio.cloud["image"]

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
            return await call(
                session,
                "import_files",
                paths=[str(extra)],
                expected_version=result["version"],
            )

        # 客户端省略 mode，追加无日期文章后仍能查看并导出三月的成图。
        appended = remote(ui, originals)
        assert appended["version"] != confirmed["version"]
        assert appended["total_count"] == 4 and appended["scope_count"] == 2
        assert appended["imported_count"] == appended["outside_scope_count"] == 1
        assert (
            appended["analysis"] == "ready"
            and appended["output"] == confirmed["output"]
        )
        assert (
            ui.work.studio.cloud["image"] == image
            and ui.item("exportCloud").isEnabled()
        )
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
                expected_version=appended["version"],
                filename=str(tmp_path / "旧图"),
                error="revision_changed",
            )
            state = await call(session, "get_state")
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
            state = await call(session, "get_state")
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
        assert (
            remote(ui, lambda session: call(session, "get_state"))["version"]
            != exported["version"]
        )
