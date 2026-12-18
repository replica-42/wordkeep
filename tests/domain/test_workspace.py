"""验证来源变化、范围恢复、词表快照与缓存失效的关系。"""

from dataclasses import replace
from datetime import date

import pytest

from wordkeep.domain.analysis import AnalysisInputs, StaleReason
from wordkeep.domain.analysis_cache import AnalysisCache
from wordkeep.domain.articles import pasted
from wordkeep.domain.wordlists import Membership, WordListSnapshot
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
    diff = work.accept_analysis(work.request(), new)
    assert len(diff.added) == 30 and not diff.removed
    assert work.current_analysis is work.review_result is new
    assert len(work.keywords) == 24
    work.clear_cache()
    assert work.lookup(annual) is None and work.current_analysis is new


def test_reimport_resets_results_range_draft_and_cache(work, records, tmp_path, result):
    path = tmp_path / "a.jsonl"
    work.load_records(path, records)
    work.set_period("month", "3")
    work.set_review_year(2023)
    old = work.request()
    work.accept_analysis(old, result)
    work.edits.stage(["walk"], Membership.STOPWORDS)
    work.load_records(path, records)
    assert work.timeline.selection is None and len(work.timeline.visible) == 4
    assert work.timeline.review.year == 2024
    assert work.current_analysis is work.review_result is None
    assert not work.edits.pending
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
    assert work.stale_reason == reason and work.display.result is result
    assert work.current_analysis is work.review_result is None
    work.configure(AnalysisInputs())
    assert work.current_analysis is None and work.lookup(work.request()) is None
    with pytest.raises(ValueError):
        work.accept_analysis(old, result)
    assert work.lookup(work.request()) is None


def test_reanalysis_diff_and_unchanged_config(work, result):
    work.append_articles((pasted("", "walk"),))
    work.accept_analysis(work.request(), result)
    original = work.revision
    work.configure(AnalysisInputs())
    assert work.revision == original
    term = result.terms[0]
    updated = replace(
        result, terms=(replace(term, text="run"), replace(term, occurrences=7))
    )
    changes = work.accept_analysis(work.request(), updated)
    assert changes.changed == {"walk"} and changes.added == {"run"}
    assert work.accept_analysis(work.request(), result).removed == {"run"}


def test_paste_rename_and_body_edit(work, result):
    first = pasted("", "首行\r\n正文")
    work.append_articles((first,))
    request = work.request()
    work.accept_analysis(request, result)
    old = work.revision
    renamed = pasted("新标题", first.post.text, first)
    work.append_articles((renamed,))
    assert work.revision == old and work.current_analysis is result
    assert work.lookup(work.request()) is result and work.articles == (renamed,)
    work.edits.stage(["walk"], Membership.DICTIONARY)
    changed = pasted("新标题", "新正文", renamed)
    work.append_articles((changed,))
    assert work.request().posts == (Post(first.post.id, "新正文"),)
    assert work.display is None and work.current_analysis is None
    assert (
        work.revision.source == old.source + 1 and work.lookup(work.request()) is None
    )
    assert work.edits.pending == {"walk": Membership.DICTIONARY}
    with pytest.raises(ValueError):
        work.accept_analysis(request, result)


def test_remove_and_undo_restore_order_until_analysis(work, result):
    items = tuple(pasted("", word) for word in ("甲", "乙", "丙"))
    work.replace_articles(items)
    work.remove_article(items[1].post.id)
    assert work.can_undo and work.articles == (items[0], items[2])
    before = work.scope
    work.undo_remove()
    assert work.scope > before and not work.can_undo and work.articles == items
    work.remove_article(items[2].post.id)
    work.accept_analysis(work.request(), result)
    work.undo_remove()
    assert work.articles == items[:2] and not work.can_undo
    work.remove_article(items[1].post.id)
    with pytest.raises(ValueError):
        work.remove_article(items[0].post.id)
    work.replace_articles(())
    assert work.scope is None and not work.articles and not work.can_undo


def test_switch_source_and_bad_replacement_preserve_invariants(
    work, records, tmp_path, result
):
    path = tmp_path / "a.jsonl"
    work.load_records(path, records)
    work.set_period("month", "3")
    work.accept_analysis(work.request(), result)
    article = pasted("标题", "正文")
    for operation in (
        lambda: work.load_records(path, ()),
        lambda: work.append_articles((article,)),
    ):
        with pytest.raises(ValueError):
            operation()
        assert work.current_analysis is result
    work.replace_articles((article,))
    assert work.records_path is work.timeline is None
    assert work.display is None and work.request().posts == (article.post,)
    with pytest.raises(ValueError):
        work.request(annual=True)
    work.load_records(path, records)
    assert not work.articles and work.records_path == path


def test_pasted_duplicates_require_confirmation_and_renames_do_not(work, result):
    from wordkeep.domain.articles import ArticleIndex, ImportKind

    original = pasted("随笔", "去海边。")
    second = pasted("旅行", "去书店。")
    work.replace_articles((original, second))
    work.accept_analysis(work.request(), result)
    index = ArticleIndex(work.articles)
    duplicate = index.classify(pasted("重复", "去海边。"))
    assert duplicate.kind == ImportKind.DUPLICATE and duplicate.detail == "随笔"
    assert (
        index.classify(pasted("改稿", "去海边。", second)).kind == ImportKind.DUPLICATE
    )
    renamed = index.classify(pasted("新标题", "去海边。", original))
    assert renamed.kind == ImportKind.UPDATE
    assert work.current_analysis is result and work.articles == (original, second)


def test_undo_expires_without_sleeping():
    clock = [10.0]
    work = Workspace(clock=lambda: clock[0])
    first, second = pasted("", "甲"), pasted("", "乙")
    work.replace_articles((first, second))
    work.remove_article(first.post.id)
    assert work.can_undo
    clock[0] += 8
    assert not work.can_undo
    work.undo_remove()
    assert work.articles == (second,)
