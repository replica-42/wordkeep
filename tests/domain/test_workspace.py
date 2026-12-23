"""验证来源变化、范围恢复、词表快照与缓存失效的关系。"""

from dataclasses import replace
from datetime import date

import pytest

from wordkeep.domain.analysis import AnalysisInputs, StaleReason
from wordkeep.domain.sources import Scope
from wordkeep.domain.wordlists import WordListSnapshot
from wordkeep.domain.workspace import Workspace
from wordkeep.engines.analysis import (
    AnalysisConfig,
    AnalysisResult,
    DocumentStatistics,
    Post,
    Term,
)


def test_workspaces_own_separate_caches(work, records, result):
    other = Workspace()
    other.configure(work.inputs)
    for workspace in (work, other):
        workspace.replace_documents(records)
    work.accept_analysis(work.request(), result)
    assert other.lookup(other.request()) is None
    other.clear_cache()
    assert work.lookup(work.request()) is result


def test_document_statistics_survive_filters_and_drop_removed_ids(work, records):
    """空篇和低频词都要保留，重新导入相同标识后也要重新分词。"""
    work.replace_documents(records)
    request = work.request()
    rows = {p.id: DocumentStatistics(0, ()) for p in request.posts}
    with pytest.raises(ValueError, match="逐篇统计"):
        work.accept_analysis(request, AnalysisResult((), 4, 0), added={})
    assert work.missing_count == 4
    work.accept_analysis(request, AnalysisResult((), 4, 0), added=rows)
    work.set_year(2024)
    assert work.missing_count == 0
    assert list(work.statistics_for(work.request())) == ["c", "b", "a"]
    work.remove_document("d")
    work.append_documents((records[3],))
    work.set_year(None)
    assert work.missing_count == 1
    assert "d" not in work.statistics_for(work.request())
    work.clear_cache()
    assert work.missing_count == 4


def test_annual_and_custom_ranges_share_ordered_input(work, records):
    work.replace_documents(records)
    work.set_dates(date(2024, 2, 1), date(2024, 3, 31))
    empty = AnalysisResult((), 3, 3)
    work.accept_analysis(work.request(), empty)
    original = work.revision
    annual = work.request(annual=True)
    assert work.lookup(annual) is empty
    work.accept_analysis(annual, empty)
    assert work.revision == original and work.review_result is work.current_analysis
    work.set_year(2024)
    assert work.stale_reason is None and work.current_analysis is empty
    assert work.lookup(work.request()) is empty
    new = AnalysisResult(
        tuple(Term(str(i), 3, 1, frozenset(), ()) for i in range(30)), 3, 3
    )
    work.accept_analysis(work.request(), new)
    assert work.current_analysis is work.review_result is new
    assert len(work.keywords) == 24
    work.clear_cache()
    assert work.review_result is work.current_analysis is new


def test_reimport_resets_results_range_and_cache(work, records, result):
    work.replace_documents(records)
    work.set_period("month", "3")
    work.set_review_year(2023)
    old = work.request()
    work.accept_analysis(old, result)
    work.replace_documents(records)
    assert work.selection is None and len(work.visible_documents) == 4
    assert work.timeline.review.year == 2024
    assert work.current_analysis is work.review_result is None
    work.set_period("month", "3")
    assert work.lookup(work.request()) is None
    with pytest.raises(ValueError):
        work.accept_analysis(old, result)


@pytest.mark.parametrize(
    ("new", "reason"),
    [
        (None, StaleReason.UNREADABLE),
        (
            AnalysisInputs(config=AnalysisConfig(min_occurrences=3)),
            StaleReason.SETTINGS,
        ),
        (AnalysisInputs(lists=WordListSnapshot("朋友\n", "")), StaleReason.WORD_LISTS),
        (AnalysisInputs(lists=WordListSnapshot("", "朋友\n")), StaleReason.WORD_LISTS),
    ],
)
def test_input_changes_invalidate_main_annual_and_cache(
    work, records, result, new, reason
):
    work.replace_documents(records)
    work.set_period("month", "3")
    work.accept_analysis(work.request(), result)
    work.accept_analysis(work.request(annual=True), AnalysisResult((), 3, 3))
    old = work.request()
    work.configure(new)
    assert work.stale_reason == reason
    assert work.current_analysis is work.review_result is None
    work.configure(AnalysisInputs())
    assert work.current_analysis is None and work.lookup(work.request()) is None
    with pytest.raises(ValueError):
        work.accept_analysis(old, result)
    assert work.lookup(work.request()) is None


def test_reanalysis_replaces_current_result_and_cache(work, result, make_article):
    work.append_documents((make_article("walk"),))
    work.accept_analysis(work.request(), result)
    original = work.revision
    work.configure(AnalysisInputs())
    assert work.revision == original
    term = result.terms[0]
    updated = replace(
        result, terms=(replace(term, text="run"), replace(term, occurrences=7))
    )
    work.accept_analysis(work.request(), updated)
    assert work.current_analysis is work.lookup(work.request()) is updated
    assert work.revision.analysis == original.analysis + 1


def test_formatting_only_refreshes_raw_word_lists(work, result, make_article):
    work.append_documents((make_article("walk"),))
    work.configure(AnalysisInputs(lists=WordListSnapshot("walk\nrun\n")))
    work.accept_analysis(work.request(), result)
    original = work.revision
    updated = AnalysisInputs(lists=WordListSnapshot("run\r\n walk\r\n"))
    work.configure(updated)
    assert work.inputs == updated and work.revision == original
    assert work.current_analysis is work.lookup(work.request()) is result


def test_append_invalidates_results_and_cache(work, result, make_article):
    first = make_article("第一篇")
    work.append_documents((first,))
    request = work.request()
    work.accept_analysis(request, result)
    old = work.revision
    second = make_article("第二篇", "日记.txt")
    work.append_documents((second,))
    assert work.request().posts == (first.post, second.post)
    assert work.current_analysis is None
    assert work.stale_reason is None
    assert work.revision.source == old.source + 1
    assert work.lookup(work.request()) is None
    with pytest.raises(ValueError):
        work.accept_analysis(request, result)


def test_append_rejects_source_id_and_text_collisions_atomically(
    work, result, make_article
):
    first = make_article("原文")
    other = make_article("另一篇", "另一篇.txt")
    work.replace_documents((first,))
    work.accept_analysis(work.request(), result)
    before = work.revision
    for collision in (
        replace(first, post=Post("新标识", "新内容")),
        replace(other, post=Post(first.post.id, "新内容")),
        replace(other, post=Post("新标识", first.post.text)),
    ):
        with pytest.raises(ValueError):
            work.append_documents((make_article("新增", "新增.txt"), collision))
        assert work.documents == (first,) and work.revision == before
        assert work.current_analysis is result


def test_remove_keeps_remaining_order_and_requires_confirmation_for_last(
    work, make_article
):
    items = tuple(make_article(word, f"{word}.txt") for word in ("甲", "乙", "丙"))
    work.replace_documents(items)
    before = work.revision
    work.remove_document(items[1].post.id)
    assert work.scope is before.scope is Scope.ALL
    assert work.revision.source == before.source + 1
    assert work.documents == (items[0], items[2])
    work.remove_document(items[2].post.id)
    with pytest.raises(ValueError):
        work.remove_document(items[0].post.id)
    work.replace_documents(())
    assert work.scope is None and not work.documents


def test_replacement_resets_timeline_and_file_metadata(
    work, records, result, make_article
):
    work.replace_documents(records)
    work.set_period("month", "3")
    work.accept_analysis(work.request(), result)
    article = make_article("正文")
    work.replace_documents((article,))
    assert work.records_path is work.timeline is None
    assert work.current_analysis is None and work.request().posts == (article.post,)
    with pytest.raises(ValueError):
        work.request(annual=True)
    work.replace_documents(records)
    assert work.source == "records" and work.records_path == records[0].origin.path


def test_identical_input_in_another_workspace_has_a_separate_version(
    work, records, result
):
    """同一批原文在不同工作台分析时，各自校验请求归属。"""
    other = Workspace()
    other.configure(work.inputs)
    for current in (work, other):
        current.replace_documents(records)
    for annual in (False, True):
        request = other.request(annual=annual)
        assert request.posts == work.request(annual=annual).posts
        with pytest.raises(ValueError, match="分析输入已变化"):
            work.accept_analysis(request, result)
    assert work.current_analysis is work.review_result is None


def test_full_span_and_all_diverge_when_undated_documents_arrive(
    work, records, result, make_article
):
    """显式日期跨度和全部内容可以命中同一缓存，但追加时各自沿用原筛选。"""
    work.replace_documents(records)
    all_docs = work.request()
    work.accept_analysis(all_docs, result)
    bounds = work.timeline.bounds
    work.set_dates(bounds.start, bounds.end)
    ranged = work.request()
    assert ranged.posts == all_docs.posts and ranged.scope != all_docs.scope
    assert not work.matches(all_docs) and work.lookup(ranged) is result
    work.accept_analysis(ranged, result)
    annual = work.request(annual=True)
    work.accept_analysis(annual, result)
    current = work.request()
    review = work.request(annual=True)
    revision = work.revision
    note = make_article(records[0].post.text)
    work.append_documents((note,))
    assert work.scope == bounds and work.request().posts == ranged.posts
    assert work.current_analysis is work.review_result is result
    assert (
        work.lookup(work.request()) is work.lookup(work.request(annual=True)) is result
    )
    assert work.revision == replace(revision, source=revision.source + 1)
    assert not work.matches(current) and not work.matches(review)
    work.set_scope(Scope.UNDATED)
    assert work.request().posts == (note.post,)
    work.accept_analysis(work.request(), result)
    assert work.request(annual=True).posts == annual.posts
    work.set_year(None)
    assert work.request().posts == (*ranged.posts, note.post)
    assert work.lookup(work.request()) is None
    work.set_scope(Scope.UNDATED)
    assert work.lookup(work.request()) is None


def test_main_scope_and_review_follow_their_own_documents(work, records, result):
    """同年不同月只影响年度关键词，切换回顾年份后反向验证主分析。"""
    february, _, march, previous_year = records
    work.replace_documents((march, previous_year))
    work.set_period("month", "3")
    work.accept_analysis(work.request(), result)
    work.accept_analysis(work.request(annual=True), result)
    work.append_documents((february,))
    assert work.current_analysis is result and work.review_result is None
    assert work.lookup(work.request(annual=True)) is None
    work.accept_analysis(work.request(annual=True), result)
    work.remove_document(february.post.id)
    assert work.current_analysis is result and work.review_result is None

    work.set_review_year(2023)
    work.accept_analysis(work.request(annual=True), result)
    work.remove_document(march.post.id)
    assert work.scope is Scope.ALL and work.current_analysis is None
    assert work.review_year == 2023 and work.review_result is result
    assert work.lookup(work.request()) is result


def test_removal_drops_only_cache_entries_containing_removed_posts(
    work, records, result
):
    """删除原文后保留无关时段的缓存，原标识再次出现也不能命中已删除的缓存。"""
    work.replace_documents(records)
    work.set_year(2023)
    work.accept_analysis(work.request(), result)
    work.set_year(2024)
    empty = AnalysisResult((), 3, 3)
    work.accept_analysis(work.request(), empty)
    work.remove_document(records[3].post.id)
    assert work.current_analysis is work.lookup(work.request()) is empty
    work.append_documents((records[3],))
    assert work.current_analysis is empty
    work.set_year(2023)
    assert work.lookup(work.request()) is None


def test_mixed_removal_falls_back_only_when_current_scope_becomes_empty(
    work, records, make_article
):
    """增删优先保留图表选择与回顾年份，各自失去最后一篇时才回退。"""
    old, recent = records[3], records[2]
    note = make_article("无日期")
    work.replace_documents((old, note))
    work.set_period("month", "10")
    choice = work.selection
    work.append_documents((recent,))
    assert work.review_year == 2023 and work.selection == choice
    assert work.visible_documents == (old,)
    work.remove_document(old.post.id)
    assert work.review_year == 2024 and work.selection is None
    assert work.scope is Scope.ALL and work.visible_documents == (recent, note)
    work.set_scope(Scope.UNDATED)
    work.remove_document(note.post.id)
    assert work.scope is Scope.ALL and work.visible_documents == (recent,)
    before = work.revision
    with pytest.raises(ValueError):
        work.set_scope(Scope.UNDATED)
    assert work.revision == before
    work.set_year(2024)
    work.append_documents((note,))
    work.remove_document(recent.post.id)
    assert work.timeline is work.review_year is None
    assert work.scope is Scope.ALL and work.visible_documents == (note,)
    with pytest.raises(ValueError, match="确认"):
        work.remove_document(note.post.id)
    assert work.documents == (note,)


def test_duplicate_id_in_mixed_append_preserves_selection_and_analysis(
    work, records, result, make_article
):
    work.replace_documents(records)
    work.set_period("month", "2")
    work.accept_analysis(work.request(), result)
    before, visible = work.revision, work.visible_documents
    collision = replace(make_article("冲突"), post=Post(records[0].post.id, "冲突"))
    with pytest.raises(ValueError, match="标识重复"):
        work.append_documents((make_article("新文章", "新增.txt"), collision))
    assert work.revision == before and work.visible_documents is visible
    assert work.current_analysis is result and work.selection.kind == "month"


def test_returning_to_previous_scope_rejects_older_tasks(work, records, result):
    """回到同一批原文时，之前的任务与已经提交过的请求均失效。"""
    work.replace_documents(records)
    main, annual = work.request(), work.request(annual=True)
    work.set_year(2023)
    work.set_year(None)
    assert main.posts == work.request().posts
    assert not work.matches(main) and work.matches(annual)
    current = work.request()
    work.set_review_year(2023)
    work.set_review_year(2024)
    assert work.matches(current) and not work.matches(annual)
    work.accept_analysis(current, result)
    with pytest.raises(ValueError, match="分析输入已变化"):
        work.accept_analysis(current, AnalysisResult((), 0, 0))
    assert work.current_analysis is result
