"""验证原文范围、词频命中关系及分段阅读与工作台的一致性。"""

from dataclasses import replace
from datetime import date, time
from unittest.mock import Mock

import pytest

from wordkeep.application import Action, Reason, Status
from wordkeep.application.sources import DocumentScope, read_records
from wordkeep.domain.sources import DocumentTime, Scope
from wordkeep.engines.analysis import DocumentStatistics


def test_document_query_retains_title_and_time_together(make_article):
    """文件带有日期时仍按文件标识读取，检索结果能同时携带标题和时间。"""
    source = make_article("雨后散步", "日记.md")
    stamp = DocumentTime(date(2026, 3, 1), time(0))
    docs = DocumentScope((replace(source, timestamp=stamp),), ())
    (hit,) = docs.search().documents
    assert hit.document_id == source.post.id
    assert (hit.title, hit.date, hit.time) == ("日记.md", "2026-03-01", "00:00:00")
    assert docs.read(hit.document_id).text == source.post.text


def test_record_query_uses_scope_order_and_analysis_ids(loaded, runner, control):
    """同一个词在正文子串和分词结果中可以命中不同的记录。"""
    api = loaded
    docs = api.documents()
    first = docs.search(" WALK ", limit=1)
    assert first.total == 2 and first.next_offset == 1
    may = first.documents[0]
    assert (may.date, may.time, may.title) == ("2026-05-01", "12:00:00", None)
    other = docs.search("walk", offset=first.next_offset)
    assert other.total == 2 and other.next_offset is None
    march = other.documents[0]
    assert march.excerpt == "walk books books"
    assert docs.search("books").total == 1
    assert docs.search(".*").total == 0
    assert docs.search(offset=2).documents == ()

    records = api.workspace.visible_documents
    runner.analyze_documents.return_value = {
        records[0].post.id: DocumentStatistics(1, ()),
        records[1].post.id: DocumentStatistics(1, (("walk", 2, 1),)),
    }
    control.finish(api.analyze())
    before = api.snapshot()
    changed = Mock()
    disconnect = api.changed.connect(changed)
    current = api.documents()
    assert current.search(term="walk").documents == (march,)
    assert current.search(term="books").total == 0
    assert current.read(march.document_id).text == march.excerpt
    assert api.snapshot() == before
    changed.assert_not_called()
    disconnect()
    control.finish(api.set_period("month", "3"))
    assert api.documents().read(may.document_id) is None
    assert api.documents().read(march.document_id).text == march.excerpt
    assert api.documents().search().total == 1


def test_article_read_uses_imported_text_and_character_offsets(api, control, tmp_path):
    """原文来自导入快照，保留换行和多字节字符，移除后按现有范围查询。"""
    path = tmp_path / "札记.txt"
    text = "序" * 120 + "书店📚\n第二行" + "文" * 150
    path.write_text(text, encoding="utf-8")
    control.finish(api.import_files([path]))
    path.write_text("文件已修改", encoding="utf-8")
    docs = api.documents()
    (hit,) = docs.search("书店").documents
    assert hit.title == path.name and hit.date is None and hit.time is None
    assert hit.total_length == len(text) and hit.excerpt == text[88:184]
    first = docs.read(hit.document_id, length=123)
    assert first.text.endswith("书店📚") and first.next_offset == 123
    rest = docs.read(hit.document_id, offset=first.next_offset)
    assert rest.next_offset is None and first.text + rest.text == text
    assert docs.read(hit.document_id, offset=len(text)).text == ""
    assert docs.read(str(path)) is None
    for kwargs in (dict(offset=-1), dict(limit=0), dict(query="书", term="书")):
        with pytest.raises(ValueError):
            docs.search(**kwargs)
    with pytest.raises(ValueError):
        docs.read(hit.document_id, length=0)
    extra = tmp_path / "另一篇.txt"
    extra.write_text("散步", encoding="utf-8")
    control.finish(api.import_files([extra], append=True))
    assert api.documents().read(hit.document_id).text == text
    control.finish(api.remove_document(hit.document_id))
    assert api.documents().read(hit.document_id) is None


def test_replaced_records_with_same_line_numbers_have_distinct_ids(
    loaded, control, tmp_path
):
    """替换文件后，旧标识不能指向新文件的同一行。"""
    old = loaded.documents().search().documents[0]
    path = tmp_path / "替换.jsonl"
    path.write_text(
        '{"create_at":"2026-03-04","content":"新内容"}\n'
        '{"create_at":"2026-05-01","content":"另一条新内容"}\n',
        encoding="utf-8",
    )
    control.finish(loaded.import_files([path]), Status.WAITING)
    control.finish(loaded.confirm_replace(True))
    assert loaded.documents().read(old.document_id) is None
    assert loaded.documents().search().documents[0].excerpt == "另一条新内容"


def test_mixed_sources_share_order_and_ids_across_queries_and_analysis(
    api, tmp_path, make_article, control, runner
):
    """两份相同外部标识的记录与同正文文件保留独立的命中关系。"""
    paths = [tmp_path / name for name in ("一.jsonl", "二.jsonl")]
    for path in paths:
        path.write_text(
            '{"id":1,"created_at":"2025-05-01","text":"散步"}\n', encoding="utf-8"
        )
    first, second = (read_records(path)[0] for path in paths)
    assert first.origin.external_id == second.origin.external_id == "1"
    note = make_article("散步")
    work = api.workspace
    work.replace_documents((first,))
    original = api.documents().search().documents[0]
    work.append_documents((note, second))
    state = api.snapshot()
    assert state.source == "mixed" and state.scope is Scope.ALL
    assert state.period is None and state.years == (2025,)
    assert (state.total_count, state.scope_count) == (3, 3)
    assert (state.dated_count, state.undated_count) == (2, 1)
    assert state.unavailable(Action.ANALYZE) is state.unavailable(Action.REVIEW) is None
    ids = [doc.post.id for doc in (first, second, note)]
    assert len(set(ids)) == 3
    page = api.documents().search()
    assert page.documents[0] == original
    assert [hit.document_id for hit in page.documents] == ids
    runner.analyze_documents.return_value = {
        key: DocumentStatistics(1, (("散步", 1, 1),) if key in ids[1:] else ())
        for key in ids
    }
    control.finish(api.analyze())
    assert [post.id for post in runner.analyze_documents.call_args.args[0]] == ids
    assert api.documents().search(term="散步").documents == page.documents[1:]

    control.finish(api.set_year(2025))
    assert api.snapshot().scope_count == 2 and not api.terms()
    assert api.documents().search().documents == page.documents[:2]
    assert api.documents().read(note.post.id) is None
    assert work.request().posts == work.request(annual=True).posts
    work.set_scope(Scope.UNDATED)
    assert api.snapshot().scope_count == 1 and api.snapshot().period is None
    assert api.documents().search().documents == (page.documents[-1],)
    assert api.documents().read(original.document_id) is None
    assert work.request().posts == (note.post,)
    control.finish(api.set_year(None))
    assert api.documents().search() == page

    work.remove_document(second.post.id)
    work.append_documents(read_records(paths[1]))
    assert api.documents().read(second.post.id) is None
    restored = api.documents().search().documents
    assert restored[0] == original and restored[2] == page.documents[2]
    assert restored[1].document_id not in ids


def test_out_of_range_changes_keep_output_but_require_latest_version(
    analyzed, control, tmp_path, make_article, runner
):
    """范围外增删保留词频和成图，导出及成图回调仍须核对最新来源版本。"""
    api = analyzed
    work = api.workspace
    control.finish(api.set_year(2026))
    control.finish(api.analyze())
    control.finish(api.generate_cloud())
    before = api.snapshot()
    output = work.output
    analysis = work.current_analysis
    calls = runner.analyze_documents.call_count
    assert before.exportable and output is not None
    note = make_article("随笔")
    work.append_documents((note,))
    after = api.snapshot()
    assert after.scope == before.scope and after.scope_count == before.scope_count
    assert after.total_count == before.total_count + 1
    assert after.exportable and work.output is output and api.terms()
    assert after.revision.image == before.revision.image
    assert work.current_analysis is analysis
    control.finish(api.analyze())
    assert runner.analyze_documents.call_count == calls and work.output is output
    with pytest.raises(ValueError, match="成图输入已变化"):
        work.accept_output(before.revision, output)
    target = tmp_path / "过期.png"
    assert (
        api.export_png(target, expected=before.version).reason
        == Reason.REVISION_CHANGED
    )
    assert not target.exists()
    control.finish(api.export_png(target, expected=after.version))
    assert target.read_bytes() == output.png
    control.finish(api.remove_file(note.origin.path, confirmed=True))
    assert api.snapshot().exportable and work.output is output
    assert work.current_analysis is analysis
    assert api.set_year(None, expected=after.version).reason == Reason.REVISION_CHANGED
    control.finish(api.remove_document(work.visible_documents[0].post.id))
    assert work.current_analysis.frequencies == {"books": 2}
    assert work.export_png is None and not api.snapshot().exportable


def test_out_of_range_append_rejects_pending_analysis(loaded, control, make_article):
    """来源版本变化时，仍然拒绝尚未交付的旧任务。"""
    api = loaded
    work = api.workspace
    control.finish(api.set_year(2026))
    op = api.analyze()
    control.run()
    work.append_documents((make_article("随笔"),))
    control.deliver()
    assert op.reason == Reason.REVISION_CHANGED
    assert work.current_analysis is None and work.lookup(work.request()) is None
