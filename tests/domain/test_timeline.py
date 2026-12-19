"""验证按本地时间统计、图表筛选与摘句来源。"""

from dataclasses import replace
from datetime import date, time

import pytest

from wordkeep.domain.sources import AnalysisRange, AnnualSummary, DocumentTime, Scope
from wordkeep.engines.analysis import Post, Term


def test_date_precision_is_independent_of_document_origin(make_article):
    """同一文件来源类型可以表示无日期、仅日期或明确的午夜时刻。"""
    day = date(2026, 3, 1)
    undated = make_article("随笔")
    dated = replace(make_article("旅行", "旅行.md"), timestamp=DocumentTime(day))
    midnight = replace(
        make_article("夜读", "夜读.txt"), timestamp=DocumentTime(day, time(0))
    )
    entries = (undated, dated, midnight)
    period = AnalysisRange(day, day)
    assert [doc for doc in entries if period.includes(doc)] == [dated, midnight]
    hour = replace(period, hour=0)
    assert [doc for doc in entries if hour.includes(doc)] == [midnight]
    annual = AnnualSummary.for_year(day.year, entries)
    assert annual.records == (dated, midnight)
    assert annual.months[2] == 2 and annual.hours[0] == sum(annual.hours) == 1
    assert annual.excerpts()[0].select() == ("旅行", day)


def test_invalid_replacement_preserves_source(work, records, make_article):
    """整批替换前检查所有来源的标识，校验失败时保留原有结果。"""
    article = make_article("随笔")
    work.replace_documents((article,))
    before = work.revision
    repeated = replace(records[0], post=Post(article.post.id, "另一篇"))
    with pytest.raises(ValueError, match="原文标识重复"):
        work.replace_documents((article, repeated))
    assert work.revision == before and work.documents == (article,)


def test_leap_year_counts_hours_and_heatmap(records):
    summary = AnnualSummary.for_year(2024, records)
    assert len(summary.days) == 366 and summary.weeks == 53
    assert summary.active_days == 2 and summary.peak_month == 2
    assert summary.months[1:3] == (2, 1)
    assert sum(summary.hours) == 2 and summary.hours[23] == 1
    assert summary.peak_hour == 0
    day = summary.days[59]
    assert day.day == date(2024, 2, 29)
    assert (day.column, day.row, day.count, day.level) == (8, 3, 2, 4)
    assert [d.level for d in summary.days[58:61]] == [0, 4, 2]
    old = AnnualSummary.for_year(2023, records)
    assert old.peak_hour is old.peak_month is None and len(old.days) == 365


def test_annual_excerpts_are_limited_to_matching_records_and_original_text(records):
    summary = AnnualSummary.for_year(2024, records)
    term = Term("书店", 2, 2, frozenset(), (), post_ids=frozenset({"a", "c"}))
    choices = summary.excerpts(term)
    assert len(choices) == 2 and len(summary.excerpts()) == 3
    assert choices[-1].select() == ("去书店。", date(2024, 3, 1))
    assert choices[-1].select("散步", show_date=False) == ("散步", None)
    with pytest.raises(ValueError):
        choices[-1].select("看书")
    long = replace(records[0], post=Post("a", "甲" * 90 + "书店" + "乙" * 80))
    first = AnnualSummary.for_year(2024, (long,)).excerpts(term)[0]
    assert "书店" in first.suggestion and len(first.suggestion) == 72
    with pytest.raises(ValueError):
        first.select("甲" * 73)


def test_review_year_and_analysis_range_are_independent(work, records):
    work.replace_documents(records)
    assert work.timeline.years == (2024, 2023)
    assert work.timeline.review.year == 2024
    assert work.scope is Scope.ALL
    assert work.timeline.bounds == AnalysisRange(date(2023, 10, 1), date(2024, 3, 1))
    work.set_period("month", "2")
    first = work.revision
    work.set_period("month", "02")
    assert work.revision == first
    assert [p.id for p in work.request().posts] == ["b", "a"]
    work.set_review_year(2023)
    assert work.revision == first
    assert [p.id for p in work.request(annual=True).posts] == ["d"]
    work.clear_period()
    assert work.scope == AnalysisRange.year(2024)
    assert work.timeline.review.year == 2023
    work.set_year(None)
    assert len(work.visible_documents) == 4
    work.set_dates(date(2024, 2, 1), date(2024, 2, 29))
    assert work.scope == first.scope and work.selection is None


@pytest.mark.parametrize(
    ("kind", "key", "ids"),
    [
        ("day", "2024-02-29", ["b", "a"]),
        ("hour", "0", ["b"]),
        ("hour", "23", ["c"]),
        ("month", "3", ["c"]),
    ],
)
def test_chart_selection_changes_analysis_input(work, records, kind, key, ids):
    work.replace_documents(records)
    work.set_period(kind, key)
    assert [p.id for p in work.request().posts] == ids


def test_invalid_scope_keeps_previous_selection(work, records):
    work.replace_documents(records)
    previous = work.timeline
    for kind, key in [
        ("day", "2023-10-01"),
        ("hour", "24"),
        ("month", "1"),
        ("month", "13"),
    ]:
        with pytest.raises(ValueError):
            work.set_period(kind, key)
    with pytest.raises(ValueError):
        work.set_dates(date(2024, 2, 2), date(2024, 2, 1))
    with pytest.raises(ValueError):
        work.set_review_year(2025)
    assert work.timeline is previous


def test_time_precision_and_order_are_independent_of_origin(
    work, records, make_article
):
    """同一时刻按追加顺序排列，只有日期的文件参与年度统计并略过小时筛选。"""
    day = records[1].timestamp.day
    first = make_article("无日期一", "一.md")
    second = make_article("无日期二", "二.md")
    same_time = replace(
        make_article("同一时刻", "三.md"), timestamp=records[1].timestamp
    )
    date_only = replace(make_article("仅日期", "四.md"), timestamp=DocumentTime(day))
    work.replace_documents((first, records[1], records[3]))
    work.append_documents((date_only, second, same_time))
    assert work.documents == (
        records[1],
        same_time,
        date_only,
        records[3],
        first,
        second,
    )
    assert work.visible_documents is work.documents
    assert work.timeline.records == work.documents[:4]
    assert work.timeline.review.records == work.documents[:3]
    assert work.timeline.review.hours[0] == 2
    work.set_scope(Scope.UNDATED)
    assert work.visible_documents == (first, second)
    work.set_period("day", str(day))
    assert work.visible_documents == work.documents[:3]
    work.set_period("hour", "0")
    assert work.visible_documents == (records[1], same_time)
