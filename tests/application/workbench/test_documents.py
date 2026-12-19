"""验证原文范围、词频命中关系及分段阅读与工作台的一致性。"""

from dataclasses import replace
from datetime import date, time
from unittest.mock import Mock

import pytest

from wordkeep.application.sources import DocumentScope
from wordkeep.domain.sources import DocumentTime
from wordkeep.engines.analysis import AnalysisResult, Term


def test_document_query_retains_title_and_time_together(make_article):
    """文件带有日期时仍按文件标识读取，检索结果能同时携带标题和时间。"""
    source = make_article("雨后散步", "日记.md")
    stamp = DocumentTime(date(2026, 3, 1), time(0))
    docs = DocumentScope((replace(source, timestamp=stamp),), (), "record:")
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

    records = api.workspace.timeline.visible
    runner.analyze.return_value = AnalysisResult(
        (
            Term(
                "walk", 1, 1, frozenset(), (), post_ids=frozenset({records[1].post.id})
            ),
        ),
        2,
        2,
    )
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
    control.finish(api.remove_article(hit.document_id))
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
    control.finish(loaded.import_files([path]))
    assert loaded.documents().read(old.document_id) is None
    assert loaded.documents().search().documents[0].excerpt == "另一条新内容"
