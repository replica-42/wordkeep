"""验证来源变化、范围恢复、词表快照与缓存失效的关系。"""

from dataclasses import replace
from datetime import date

import pytest

from wordkeep.domain.analysis import AnalysisCache, AnalysisInputs, StaleReason
from wordkeep.domain.wordlists import WordListSnapshot
from wordkeep.domain.workspace import Workspace
from wordkeep.engines.analysis import AnalysisConfig, AnalysisResult, Post, Term


def test_workspaces_own_separate_caches(work, records, tmp_path, result):
    other = Workspace()
    other.configure(work.inputs)
    for workspace in (work, other):
        workspace.load_records(tmp_path / "a.jsonl", records)
    work.accept_analysis(work.request(), result)
    assert other.lookup(other.request()) is None
    other.clear_cache()
    assert work.lookup(work.request()) is result


def test_cache_key_preserves_order_and_evicts_least_recent(result):
    cache = AnalysisCache()
    posts = tuple(Post(str(i), "原文") for i in range(8))
    cache.remember(posts, result)
    assert cache.lookup(posts[::-1]) is None
    for post in posts[:-1]:
        cache.remember((post,), result)
    assert cache.lookup(posts) is result
    cache.remember(posts[-1:], result)
    assert cache.lookup(posts[:1]) is None and cache.lookup(posts) is result


def test_annual_and_custom_ranges_share_ordered_input(work, records, tmp_path):
    work.load_records(tmp_path / "a.jsonl", records)
    work.set_dates(date(2024, 2, 1), date(2024, 3, 31))
    empty = AnalysisResult((), 3, 3)
    work.accept_analysis(work.request(), empty)
    original = work.revision
    annual = work.request(annual=True)
    assert work.lookup(annual) is empty
    work.accept_analysis(annual, empty)
    assert work.revision == original and work.review_result is work.current_analysis
    work.set_year(2024)
    assert work.stale_reason == StaleReason.PERIOD and work.current_analysis is None
    assert work.lookup(work.request()) is empty
    new = AnalysisResult(
        tuple(Term(str(i), 3, 1, frozenset(), ()) for i in range(30)), 3, 3
    )
    work.accept_analysis(work.request(), new)
    assert work.current_analysis is work.review_result is new
    assert len(work.keywords) == 24
    work.clear_cache()
    assert work.lookup(annual) is None and work.current_analysis is new


def test_reimport_resets_results_range_and_cache(work, records, tmp_path, result):
    path = tmp_path / "a.jsonl"
    work.load_records(path, records)
    work.set_period("month", "3")
    work.set_review_year(2023)
    old = work.request()
    work.accept_analysis(old, result)
    work.load_records(path, records)
    assert work.timeline.selection is None and len(work.timeline.visible) == 4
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
        (AnalysisInputs(batch_size=64), StaleReason.SETTINGS),
        (
            AnalysisInputs(config=AnalysisConfig(min_occurrences=3)),
            StaleReason.SETTINGS,
        ),
        (AnalysisInputs(lists=WordListSnapshot("朋友\n", "")), StaleReason.WORD_LISTS),
        (AnalysisInputs(lists=WordListSnapshot("", "朋友\n")), StaleReason.WORD_LISTS),
    ],
)
def test_input_changes_invalidate_main_annual_and_cache(
    work, records, tmp_path, result, new, reason
):
    work.load_records(tmp_path / "a.jsonl", records)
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
    work.append_articles((make_article("walk"),))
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
    work.append_articles((make_article("walk"),))
    work.configure(AnalysisInputs(lists=WordListSnapshot("walk\nrun\n")))
    work.accept_analysis(work.request(), result)
    original = work.revision
    updated = AnalysisInputs(lists=WordListSnapshot("run\r\n walk\r\n"))
    work.configure(updated)
    assert work.inputs == updated and work.revision == original
    assert work.current_analysis is work.lookup(work.request()) is result


def test_append_invalidates_results_and_cache(work, result, make_article):
    first = make_article("第一篇")
    work.append_articles((first,))
    request = work.request()
    work.accept_analysis(request, result)
    old = work.revision
    second = make_article("第二篇", "日记.txt")
    work.append_articles((second,))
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
    work.replace_articles((first,))
    work.accept_analysis(work.request(), result)
    before = work.revision
    for collision in (
        replace(first, post=Post("新标识", "新内容")),
        replace(other, post=Post(first.post.id, "新内容")),
        replace(other, post=Post("新标识", first.post.text)),
    ):
        with pytest.raises(ValueError):
            work.append_articles((make_article("新增", "新增.txt"), collision))
        assert work.articles == (first,) and work.revision == before
        assert work.current_analysis is result


def test_remove_keeps_remaining_order_and_requires_confirmation_for_last(
    work, make_article
):
    items = tuple(make_article(word, f"{word}.txt") for word in ("甲", "乙", "丙"))
    work.replace_articles(items)
    before = work.scope
    work.remove_article(items[1].post.id)
    assert work.scope > before and work.articles == (items[0], items[2])
    work.remove_article(items[2].post.id)
    with pytest.raises(ValueError):
        work.remove_article(items[0].post.id)
    work.replace_articles(())
    assert work.scope is None and not work.articles


def test_switch_source_and_bad_replacement_preserve_invariants(
    work, records, tmp_path, result, make_article
):
    path = tmp_path / "a.jsonl"
    work.load_records(path, records)
    work.set_period("month", "3")
    work.accept_analysis(work.request(), result)
    article = make_article("正文")
    for operation in (
        lambda: work.load_records(path, ()),
        lambda: work.append_articles((article,)),
    ):
        with pytest.raises(ValueError):
            operation()
        assert work.current_analysis is result
    work.replace_articles((article,))
    assert work.records_path is work.timeline is None
    assert work.current_analysis is None and work.request().posts == (article.post,)
    with pytest.raises(ValueError):
        work.request(annual=True)
    work.load_records(path, records)
    assert not work.articles and work.records_path == path
