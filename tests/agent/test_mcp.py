"""用官方客户端经本机 HTTP 调用共享工作台，使用独立临时配置和真实词云生成。"""

import asyncio
import json
from contextlib import asynccontextmanager
from threading import Event, get_ident
from unittest.mock import Mock
from zipfile import ZipFile

import httpx
import pytest
from PIL import Image

from tests.agent.client import call, client
from wordkeep.agent.access import PORT, AgentSettings
from wordkeep.agent.connection import Connection
from wordkeep.application import Preferences, Status, WorkbenchAPI
from wordkeep.engines.analysis import AnalysisResult, Term
from wordkeep.infrastructure.system import SystemFont

TOOLS = {
    "get_state",
    "analyze",
    "generate_cloud",
    "export_png",
    "list_terms",
    "search_documents",
    "read_document",
    "set_scope",
    "set_analysis_settings",
    "list_files",
    "remove_file",
    "remove_article",
    "set_layout",
    "import_files",
    "get_word_lists",
    "set_word_membership",
    "preview_mask",
    "set_mask",
    "cancel_task",
}


@asynccontextmanager
async def host(root, font_path):
    """在测试所属线程运行工作台，HTTP 在独立线程监听临时端口。"""
    post = asyncio.get_running_loop().call_soon_threadsafe
    runner = Mock()
    runner.analyze.return_value = AnalysisResult(
        (Term("walk", 2, 1, frozenset(), ()), Term("book", 2, 1, frozenset(), ())), 1, 1
    )
    api = WorkbenchAPI(Preferences(root / "profile"), runner=runner, dispatch=post)
    fonts = (SystemFont("测试字体", font_path),)
    palettes = ("ocean", "viridis")
    api.set_layout("font", str(font_path))
    api.set_layout("width", 420)
    api.set_layout("height", 280)
    ready = asyncio.Queue()
    for name in ("source", "mask", "export"):
        (root / name).mkdir()
    service = Connection(api, post, lambda: (fonts, palettes), ready.put_nowait, port=0)
    threads = set()
    api.changed.connect(lambda: threads.add(get_ident()))
    service.start()
    try:
        assert await asyncio.wait_for(ready.get(), 20) == ""
        async with client(service.url) as session:
            yield api, service, runner, session
        assert threads <= {get_ident()}
    finally:
        service.stop()
        api.shutdown()


def test_http_tools(tmp_path, font_path):
    """从未导入到成图，涵盖词表、跨年范围、双蒙版、换色与过期导出。"""

    async def exercise():
        async with host(tmp_path, font_path) as (api, service, runner, session):
            listed = await session.list_tools()
            assert {tool.name for tool in listed.tools} == TOOLS
            for tool in listed.tools:
                if tool.name in {"list_files", "search_documents", "read_document"}:
                    assert tool.annotations.readOnlyHint
                if tool.name == "import_files":
                    assert tool.inputSchema["properties"]["mode"]["default"] == "append"
            initial = await call(session, "get_state", options=True)
            assert (
                initial["fonts"] == ["测试字体"]
                and initial["layout"]["font"] == "测试字体"
            )
            assert str(tmp_path) not in str(initial)
            assert "directories" not in initial
            v = initial["version"]
            await call(session, "analyze", error="invalid_argument")
            await call(session, "analyze", expected_version=v, error="no_source")
            args = dict(words=["walk", "walk"], target="dictionary", expected_version=v)
            planned = await call(session, "set_word_membership", **args)
            assert planned["status"] == "preview" and planned["added"] == ["walk"]
            assert not api.preferences.word_lists.read().dictionary
            updated = await call(session, "set_word_membership", **args, apply=True)
            assert (await call(session, "get_word_lists", kind="dictionary"))[
                "words"
            ] == ["walk"]
            assert (await call(session, "get_word_lists", words=["walk", "book"]))[
                "memberships"
            ] == {"walk": "dictionary", "book": "normal"}
            await call(
                session,
                "set_word_membership",
                **args,
                apply=True,
                error="revision_changed",
            )
            v = updated["version"]
            source = tmp_path / "source" / "记录.jsonl"
            source.write_text(
                '{"create_at":"2025-11-10","content":"book"}\n'
                '{"create_at":"2026-03-02 12:00","content":"walk walk book book"}\n',
                encoding="utf-8",
            )
            imported = await call(
                session, "import_files", paths=[str(source)], expected_version=v
            )
            v = imported["version"]
            assert api.snapshot().total_count == 2
            replaced = await call(
                session,
                "import_files",
                paths=[str(source)],
                mode="replace",
                expected_version=v,
            )
            assert replaced["status"] == "succeeded" and replaced["imported_count"] == 2
            assert replaced["version"] != v and api.confirmation is None
            v = replaced["version"]
            for fields in (
                dict(kind="year", year=2025),
                dict(kind="day", day="2026-03-02"),
                dict(kind="hour", hour=12, year=2026),
                dict(kind="range", start="2025-01-01", end="2026-04-01"),
                dict(kind="all"),
                dict(kind="month", year=2026, month=3),
            ):
                selected = await call(
                    session, "set_scope", **fields, expected_version=v
                )
                v = selected["version"]
            assert (
                api.snapshot().scope_count == 1
                and api.snapshot().selection.kind == "month"
            )
            await call(
                session,
                "set_scope",
                kind="month",
                month=3,
                expected_version=v,
                error="invalid_period",
            )
            result = await call(session, "analyze", expected_version=v)
            assert result["analysis"] == "ready"
            v = result["version"]
            terms = await call(session, "list_terms", query="walk", limit=1)
            assert terms["terms"] == [
                dict(
                    word="walk",
                    occurrences=2,
                    document_count=1,
                    membership="dictionary",
                )
            ]
            recipe = dict(
                kind="text", text="WK", bold=True, italic=True, width=720, height=360
            )
            preview = await call(session, "preview_mask", **recipe)
            assert preview["font_size"] and api.workspace.layout.mask is None
            await call(
                session,
                "set_mask",
                **recipe,
                digest="wrong",
                expected_version=v,
                error="mask_changed",
            )
            applied = await call(
                session,
                "set_mask",
                **recipe,
                digest=preview["digest"],
                expected_version=v,
            )
            v = applied["version"]
            mask = tmp_path / "mask" / "mask.png"
            Image.new("RGB", (300, 160)).save(mask)
            outline = await call(session, "preview_mask", kind="image", path=str(mask))
            applied = await call(
                session,
                "set_mask",
                kind="image",
                path=str(mask),
                expected_version=v,
                digest=outline["digest"],
            )
            assert api.snapshot().layout.mask_kind == "image"
            cleared = await call(
                session, "set_mask", kind="none", expected_version=applied["version"]
            )
            assert (
                api.snapshot().layout.mask_kind == "none"
                and api.snapshot().term_count == 2
            )
            v = cleared["version"]
            for key, value in [("font", "测试字体"), ("max_words", 50), ("scale", 1.5)]:
                updated = await call(
                    session, "set_layout", key=key, value=value, expected_version=v
                )
                v = updated["version"]
            generated = await call(
                session, "generate_cloud", thumbnail=True, expected_version=v
            )
            assert generated["output"]["rendered_words"] == 2
            before = api.workspace.output
            old = generated["version"]
            assert (await call(session, "generate_cloud", expected_version=old))[
                "version"
            ] == old
            colored = await call(
                session,
                "set_layout",
                key="colormap",
                value="viridis",
                expected_version=old,
            )
            assert (
                before.layout == api.workspace.output.layout
                and before.png != api.workspace.output.png
            )
            v = colored["version"]
            await call(
                session,
                "export_png",
                expected_version=old,
                filename=str(tmp_path / "export" / "result"),
                error="revision_changed",
            )
            output = await call(
                session,
                "export_png",
                expected_version=v,
                filename=str(tmp_path / "export" / "result"),
            )
            path = tmp_path / "export" / "result.png"
            assert (
                output["path"] == str(path)
                and path.read_bytes() == api.workspace.output.png
            )
            await call(
                session,
                "export_png",
                expected_version=v,
                filename=str(path),
                error="file_exists",
            )
            assert path.read_bytes() == api.workspace.output.png
            changed = await call(
                session,
                "set_word_membership",
                words=["walk"],
                target="stopwords",
                apply=True,
                expected_version=v,
            )
            assert changed["analysis"] == "stale" and changed["output"] is None
            await call(session, "list_terms", error="stale_analysis")

    asyncio.run(exercise())


def test_http_cancellation_and_progress(tmp_path, font_path):
    """并发查询、上报进度，先拒绝过期的取消再停止指定任务。"""

    async def exercise():
        async with host(tmp_path, font_path) as (api, service, runner, session):
            path = tmp_path / "source" / "文章.txt"
            path.write_text("walk walk", encoding="utf-8")
            state = await call(session, "get_state")
            imported = await call(
                session,
                "import_files",
                paths=[str(path)],
                expected_version=state["version"],
            )
            progress = asyncio.Event()
            stopped = Event()

            async def report(done, total, message):
                if done == 1 and total == 2:
                    progress.set()

            def wait(*args, on_progress, cancelled, **kwargs):
                on_progress(1, 2)
                if cancelled.wait(10):
                    stopped.set()
                return runner.analyze.return_value

            runner.analyze.side_effect = wait
            active = asyncio.create_task(
                session.call_tool(
                    "analyze",
                    {"expected_version": imported["version"]},
                    progress_callback=report,
                )
            )
            await asyncio.wait_for(progress.wait(), 8)
            busy = await call(session, "get_state")
            assert (
                busy["task"]["progress"] == 0.5
                and busy["version"] == imported["version"]
            )
            await call(
                session, "analyze", expected_version=busy["version"], error="busy"
            )
            await call(session, "cancel_task", task_id="other", error="not_cancellable")
            cancelled = await call(session, "cancel_task", task_id=busy["task"]["id"])
            assert cancelled["status"] == Status.CANCELLED and stopped.is_set()
            assert (await active).structuredContent["status"] == "cancelled"
            assert (
                api.snapshot().task is None and api.workspace.current_analysis is None
            )

    asyncio.run(exercise())


def test_http_origin_paths_and_port_conflict(tmp_path, font_path):
    """校验 Host 和来源，文件工具使用客户端提供的绝对路径。"""

    async def exercise():
        async with host(tmp_path, font_path) as (api, service, _, session):
            async with httpx.AsyncClient(trust_env=False) as http:
                for headers, expected in (
                    ({"Origin": "https://example.org"}, 403),
                    ({"Host": "example.org"}, 421),
                ):
                    result = await http.post(service.url, json={}, headers=headers)
                    assert result.status_code == expected
                assert (await http.post(service.url + "/other")).status_code == 404
                assert (await http.get(service.url)).status_code == 405
            conflict = asyncio.Queue()
            other = Connection(
                api,
                asyncio.get_running_loop().call_soon_threadsafe,
                lambda: ((), ()),
                conflict.put_nowait,
                port=service.port,
            )
            other.start()
            try:
                message = await asyncio.wait_for(conflict.get(), 20)
                assert f"端口 {service.port} 已被占用" in message
            finally:
                other.stop()
            v = (await call(session, "get_state"))["version"]
            for name, values in (
                ("import_files", {"paths": ["散步.txt"]}),
                ("preview_mask", {"kind": "image", "path": "mask.png"}),
                ("export_png", {"filename": "cloud.png"}),
                ("remove_file", {"path": "散步.txt"}),
            ):
                if name != "preview_mask":
                    values["expected_version"] = v
                await call(session, name, **values, error="invalid_argument")
            await call(
                session,
                "set_layout",
                key="font",
                value=str(font_path),
                expected_version=v,
                error="no_font",
            )
            for invalid_scale in (True, 4.01):
                await call(
                    session,
                    "set_layout",
                    key="scale",
                    value=invalid_scale,
                    expected_version=v,
                    error="invalid_argument",
                )
            assert (await call(session, "get_state"))["version"] == v

    asyncio.run(exercise())


def test_agent_settings_defaults_and_persistence(tmp_path):
    """首次启动无需写入，改过的端口和开关下次启动仍然生效。"""
    profile = tmp_path / "profile"
    assert AgentSettings.load(profile) == AgentSettings(enabled=True, port=17942)
    assert not profile.exists()
    custom = AgentSettings(enabled=False, port=65535)
    custom.save(profile)
    assert AgentSettings.load(profile) == custom


@pytest.mark.parametrize("enabled", [True, False])
def test_old_agent_config_keeps_connection_only(tmp_path, enabled):
    """迁移旧配置时保留开关，清理过期凭据和目录。"""
    path = tmp_path / "agent.json"
    old = dict(enabled=enabled, token="old", source="old", mask=None, export="old")
    path.write_text(json.dumps(old), encoding="utf-8")
    assert AgentSettings.load(tmp_path) == AgentSettings(enabled=enabled)
    assert json.loads(path.read_text(encoding="utf-8")) == {
        "enabled": enabled,
        "port": PORT,
    }


@pytest.mark.parametrize("port", [0, -1, 65536, "17942", 1.5, True, None])
def test_invalid_agent_port(tmp_path, port):
    """拒绝无效端口并保留原文件。"""
    path = tmp_path / "agent.json"
    data = json.dumps({"enabled": True, "port": port})
    path.write_text(data, encoding="utf-8")
    with pytest.raises(ValueError, match="端口"):
        AgentSettings.load(tmp_path)
    assert path.read_text(encoding="utf-8") == data


def test_client_disconnect_leaves_task_in_window(tmp_path, font_path):
    """客户端离开后从另一个连接查到同一任务，可继续取消并释放工作台。"""

    async def exercise():
        async with host(tmp_path, font_path) as (api, service, runner, session):
            path = tmp_path / "source" / "旧稿.txt"
            path.write_text("散步 散步", encoding="utf-8")
            state = await call(session, "get_state")
            imported = await call(
                session,
                "import_files",
                paths=[str(path)],
                expected_version=state["version"],
            )
            started = asyncio.Event()
            post = asyncio.get_running_loop().call_soon_threadsafe

            def hold(*args, cancelled, **kwargs):
                post(started.set)
                assert cancelled.wait(30)
                return runner.analyze.return_value

            runner.analyze.side_effect = hold
            async with client(service.url) as other:
                request = asyncio.create_task(
                    other.call_tool(
                        "analyze", {"expected_version": imported["version"]}
                    )
                )
                await asyncio.wait_for(started.wait(), 15)
                task = api.snapshot().task
                request.cancel()
                await asyncio.gather(request, return_exceptions=True)
            current = await call(session, "get_state")
            assert current["task"]["id"] == task.id and current["task"]["cancellable"]
            cancelled = await call(session, "cancel_task", task_id=task.id)
            assert cancelled["status"] == "cancelled"

    asyncio.run(exercise())


def test_batch_append_and_change_after_preview(tmp_path, font_path):
    """目录自动导入全部文章，重复追加保持版本，蒙版改动后要求重新预览。"""

    async def exercise():
        async with host(tmp_path, font_path) as (api, _, _, session):
            state = await call(session, "get_state")
            folder = tmp_path / "source" / "文章"
            folder.mkdir()
            (folder / "a.md").write_text("一起散步", encoding="utf-8")
            (folder / "b.txt").write_text("读书", encoding="utf-8")
            one = await call(
                session,
                "import_files",
                paths=[str(folder)],
                expected_version=state["version"],
            )
            assert one["status"] == "succeeded" and one["source"] == "articles"
            assert one["total_count"] == one["imported_count"] == 2
            assert api.import_review is None and api.snapshot().task is None
            two = await call(
                session,
                "import_files",
                paths=[str(folder / "b.txt")],
                mode="append",
                expected_version=one["version"],
            )
            assert two["total_count"] == 2 and two["imported_count"] == 0
            assert two["version"] == one["version"]
            assert two["skipped_files"][0]["name"] == "b.txt"
            page = await call(session, "search_documents", query="散步")
            (item,) = page["documents"]
            assert item["title"] == "a.md" and item["date"] is None
            assert str(tmp_path) not in str(page)
            text = await call(session, "read_document", document_id=item["document_id"])
            assert text["text"] == "一起散步" and text["next_offset"] is None
            image = tmp_path / "mask" / "轮廓.png"
            Image.new("RGB", (220, 100)).save(image)
            preview = await call(session, "preview_mask", kind="image", path=str(image))
            Image.new("RGB", (210, 110)).save(image)
            await call(
                session,
                "set_mask",
                kind="image",
                path=str(image),
                digest=preview["digest"],
                expected_version=two["version"],
                error="mask_changed",
            )
            assert api.snapshot().layout.mask_kind == "none"

    asyncio.run(exercise())


def test_import_usable_files_and_report_exclusions(tmp_path, font_path):
    """自动提交可用项，按文件汇报错误。整批重复或替换失败时保留分析结果。"""
    archive = tmp_path / "随笔.zip"
    with ZipFile(archive, "w") as bundle:
        bundle.writestr("三月/1.txt", "江边散步")
        bundle.writestr("三月/2.md", "江边散步")
        bundle.writestr("三月/3.txt", "")
        bundle.writestr("三月/照片.png", b"")
    records = tmp_path / "记录.jsonl"
    records.write_text('{"text":"清晨"}\n{"text":"黄昏"}', encoding="utf-8")
    broken = tmp_path / "格式错误.ndjson"
    broken.write_text("{}", encoding="utf-8")
    unsupported = tmp_path / "旧稿.pdf"
    unsupported.write_bytes(b"")

    async def exercise():
        async with host(tmp_path, font_path) as (api, _, _, session):
            original = await call(session, "get_state")
            result = await call(
                session,
                "import_files",
                paths=[str(p) for p in (archive, records, broken, unsupported)],
                expected_version=original["version"],
            )
            assert result["status"] == "succeeded"
            assert result["imported_count"] == result["total_count"] == 3
            assert result["scan_skipped"] == {"其他格式": 1}
            (duplicate,) = result["skipped_files"]
            assert duplicate["name"] == "2.md" and "1.txt" in duplicate["reason"]
            assert duplicate["location"] == "随笔.zip/三月"
            errors = {item["name"]: item["reason"] for item in result["failed_files"]}
            assert "正文为空" in errors["3.txt"]
            assert "第 1 行" in errors[broken.name]
            assert "不支持" in errors[unsupported.name]
            assert "江边散步" not in str(result)
            assert api.snapshot().task is None and api.import_review is None

            ready = await call(session, "analyze", expected_version=result["version"])
            version = ready["version"]
            analysis = api.workspace.current_analysis
            skipped = await call(
                session,
                "import_files",
                paths=[str(records), str(records)],
                mode="append",
                expected_version=version,
            )
            assert skipped["imported_count"] == skipped["outside_scope_count"] == 0
            assert len(skipped["skipped_files"]) == 2 and skipped["version"] == version
            failed = await call(
                session,
                "import_files",
                paths=[str(broken), str(unsupported)],
                mode="replace",
                expected_version=version,
                error="operation_failed",
            )
            assert failed["imported_count"] == 0 and len(failed["failed_files"]) == 2
            assert failed["version"] == version and failed["total_count"] == 3
            assert analysis is not None and api.workspace.current_analysis is analysis
            assert api.confirmation is None and api.snapshot().task is None

    asyncio.run(exercise())


def test_originals_in_current_scope(tmp_path, font_path):
    """按字面或分词命中检索，分页续读，并在切换时段后拦截范围外的记录。"""

    async def exercise():
        async with host(tmp_path, font_path) as (api, _, runner, session):
            await call(session, "search_documents", error="no_source")
            source = tmp_path / "source/记录.jsonl"
            source.write_text(
                '{"create_at":"2026-03-01","content":"书店里读书"}\n'
                '{"create_at":"2026-05-15","content":"读书📚\\n读书会"}\n',
                encoding="utf-8",
            )
            state = await call(session, "get_state")
            imported = await call(
                session,
                "import_files",
                paths=[str(source)],
                expected_version=state["version"],
            )
            state = await call(session, "get_state")
            assert "书店里读书" not in str(state)
            await call(session, "search_documents", term="读书", error="no_analysis")
            await call(
                session,
                "search_documents",
                query="读",
                term="读书",
                error="invalid_argument",
            )
            await call(session, "search_documents", offset=-1, error="invalid_argument")
            page = await call(session, "search_documents", query="读书", limit=1)
            assert page["total"] == 2 and page["next_offset"] == 1
            (hit,) = page["documents"]
            assert hit["date"] == "2026-05-15" and hit["time"] is None
            doc = hit["document_id"]
            second = await call(
                session,
                "search_documents",
                query="读书",
                offset=page["next_offset"],
                expected_version=page["version"],
            )
            assert second["documents"][0]["date"] == "2026-03-01"
            assert (
                second["next_offset"] is None
                and second["version"] == imported["version"]
            )
            start = await call(session, "read_document", document_id=doc, length=3)
            rest = await call(
                session,
                "read_document",
                document_id=doc,
                expected_version=start["version"],
                offset=start["next_offset"],
            )
            assert start["text"] == "读书📚" and rest["text"] == "\n读书会"
            assert rest["next_offset"] is None and rest["total_length"] == 7
            await call(
                session,
                "read_document",
                document_id=doc,
                length=0,
                error="invalid_argument",
            )
            await call(
                session,
                "read_document",
                document_id=str(source),
                error="document_not_found",
            )

            march = api.workspace.visible_documents[1]
            runner.analyze.return_value = AnalysisResult(
                (
                    Term(
                        "读书",
                        1,
                        1,
                        frozenset(),
                        (),
                        post_ids=frozenset({march.post.id}),
                    ),
                ),
                2,
                2,
            )
            result = await call(session, "analyze", expected_version=page["version"])
            matches = await call(session, "search_documents", term="读书")
            assert matches["total"] == 1 and matches["documents"] == second["documents"]
            await call(
                session,
                "set_scope",
                kind="month",
                year=2026,
                month=3,
                expected_version=result["version"],
            )
            await call(session, "search_documents", term="读书", error="stale_analysis")
            await call(
                session,
                "search_documents",
                expected_version=result["version"],
                error="revision_changed",
            )
            await call(
                session,
                "read_document",
                document_id=doc,
                expected_version=result["version"],
                error="revision_changed",
            )
            await call(
                session, "read_document", document_id=doc, error="document_not_found"
            )
            listed = await call(session, "search_documents")
            assert listed["documents"] == second["documents"]

    asyncio.run(exercise())


def test_analysis_settings_and_empty_result(tmp_path, font_path):
    """修改最少出现次数后重新分析，空结果返回与桌面端一致的说明。"""

    async def exercise():
        async with host(tmp_path, font_path) as (api, _, runner, session):
            state = await call(session, "get_state")
            assert state["analysis_settings"] == {
                "min_occurrences": 2,
                "min_word_length": 2,
            }
            for invalid in (True, 0, 1.5, 2**53):
                error = await call(
                    session,
                    "set_analysis_settings",
                    min_occurrences=invalid,
                    expected_version=state["version"],
                    error="invalid_argument",
                )
                assert error["fields"] == ["min_occurrences"]
            source = tmp_path / "source" / "记录.jsonl"
            source.write_text("{}", encoding="utf-8")
            failed = await call(
                session,
                "import_files",
                paths=[str(source)],
                expected_version=state["version"],
                error="operation_failed",
            )
            assert "第 1 行" in failed["message"]
            assert (
                failed["message"]
                == api.snapshot().error
                == (await call(session, "get_state"))["error"]
            )
            source.write_text(
                '{"create_at":"2026-03-02","content":"散步"}', encoding="utf-8"
            )
            loaded = await call(
                session,
                "import_files",
                paths=[str(source)],
                expected_version=state["version"],
            )
            await call(
                session,
                "remove_article",
                document_id="1",
                expected_version=loaded["version"],
                error="invalid_argument",
            )
            result = await call(session, "analyze", expected_version=loaded["version"])
            changed = await call(
                session,
                "set_analysis_settings",
                min_occurrences=4,
                expected_version=result["version"],
            )
            assert changed["stale_reason"] == "settings_changed"
            assert changed["analysis_settings"]["min_occurrences"] == 4
            await call(
                session,
                "set_analysis_settings",
                min_occurrences=1,
                expected_version=result["version"],
                error="revision_changed",
            )
            runner.analyze.return_value = AnalysisResult((), 1, 1)
            empty = await call(session, "analyze", expected_version=changed["version"])
            assert empty["analysis"] == "empty"
            hint = empty["empty_hint"]
            assert "太短" in hint and "4 次" in hint
            assert (
                hint
                == api.snapshot().empty_hint
                == (await call(session, "get_state"))["empty_hint"]
            )

    asyncio.run(exercise())


def test_remove_article_by_document_id(tmp_path, font_path):
    """按检索所得标识移除文章，保留源文件并拒绝过期请求。"""

    async def exercise():
        async with host(tmp_path, font_path) as (_, _, _, session):
            state = await call(session, "get_state")
            files = {"散步.txt": "清晨散步", "读书.md": "午后读书"}
            for name, body in files.items():
                (tmp_path / "source" / name).write_text(body, encoding="utf-8")
                state = await call(
                    session,
                    "import_files",
                    paths=[str(tmp_path / "source" / name)],
                    mode="append",
                    expected_version=state["version"],
                )
            assert state["total_count"] == 2
            await call(session, "analyze", expected_version=state["version"])
            hits = await call(session, "search_documents", query="读书")
            args = dict(
                document_id=hits["documents"][0]["document_id"],
                expected_version=hits["version"],
            )
            removed = await call(session, "remove_article", **args)
            assert removed["total_count"] == 1 and removed["term_count"] is None
            await call(session, "remove_article", **args, error="revision_changed")
            remaining = await call(session, "search_documents")
            assert remaining["documents"][0]["title"] == "散步.txt"
            last = await call(
                session,
                "remove_article",
                document_id=remaining["documents"][0]["document_id"],
                expected_version=remaining["version"],
            )
            assert last["status"] == "succeeded" and last["source"] == "empty"
            for name, body in files.items():
                assert (tmp_path / "source" / name).read_text(encoding="utf-8") == body

    asyncio.run(exercise())


def test_list_and_remove_files_by_path(tmp_path, font_path):
    """文件清单可分页，按路径区分同名来源。移除只依赖已导入的工作区。"""

    async def exercise():
        async with host(tmp_path, font_path) as (api, _, _, session):
            first = tmp_path / "a.txt"
            second = tmp_path / "source" / first.name
            first.write_text("清晨散步", encoding="utf-8")
            second.write_text("夕阳", encoding="utf-8")
            empty = await call(session, "list_files")
            assert empty["total"] == 0 and empty["files"] == []
            assert (await call(session, "get_state"))["unavailable"][
                "remove_file"
            ] == "no_source"
            imported = await call(
                session,
                "import_files",
                paths=[str(second), str(first)],
                expected_version=empty["version"],
            )
            assert imported["status"] == "succeeded" and imported["total_count"] == 2
            await call(
                session,
                "list_files",
                expected_version=empty["version"],
                error="revision_changed",
            )
            page = await call(session, "list_files", limit=1)
            assert page["total"] == 2 and page["next_offset"] == 1
            assert page["files"] == [
                dict(name=first.name, path=str(first.resolve()), document_count=1)
            ]
            v = page["version"]
            more = await call(
                session, "list_files", offset=page["next_offset"], expected_version=v
            )
            assert more["next_offset"] is None and more["files"][0]["path"] == str(
                second.resolve()
            )
            await call(
                session,
                "remove_file",
                path=str(tmp_path / "unknown"),
                expected_version=v,
                error="invalid_argument",
            )
            first.rename(tmp_path / "已移动.txt")
            removed = await call(
                session,
                "remove_file",
                path=page["files"][0]["path"],
                expected_version=v,
            )
            assert removed["status"] == "succeeded" and removed["total_count"] == 1
            assert api.confirmation is None and removed["version"] != v
            assert (await call(session, "list_files"))["files"] == more["files"]
            assert second.read_text(encoding="utf-8") == "夕阳"

    asyncio.run(exercise())
