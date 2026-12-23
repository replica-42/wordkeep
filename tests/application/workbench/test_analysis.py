"""验证查询、时段、词频与年度结果复用，以及重算和内存重试。"""

from datetime import date
from unittest.mock import Mock

import pytest

from wordkeep.application import (
    Action,
    Interaction,
    Preferences,
    Reason,
    Status,
    TermCount,
    WorkbenchAPI,
)
from wordkeep.domain.sources import AnalysisRange
from wordkeep.domain.wordlists import Membership


def test_period_is_a_target_and_queries_keep_selection(loaded, control):
    api = loaded
    assert api.snapshot().review_year == 2026
    control.finish(api.set_period("month", "03"))
    march = api.snapshot()
    assert march.period == AnalysisRange(date(2026, 3, 1), date(2026, 3, 31))
    assert (march.total_count, march.scope_count) == (2, 1)
    control.finish(api.set_period("month", "3"))
    assert api.set_period("month", "6").reason == Reason.EMPTY_SCOPE
    assert api.set_period("day", "?").reason == Reason.INVALID_PERIOD
    assert (
        api.set_dates(march.period.end, march.period.start).reason
        == Reason.INVALID_PERIOD
    )
    assert api.snapshot() == march
    control.finish(api.clear_period())
    assert api.snapshot().period == AnalysisRange.year(2026)
    control.finish(api.set_period("hour", "14"))
    assert api.snapshot().period.hour == 14
    control.finish(api.set_year(2026))
    control.finish(api.analyze())
    changed = Mock()
    unsubscribe = api.changed.connect(changed)
    control.finish(api.set_year(2026))
    control.finish(api.analyze())
    assert api.terms(" WALK ") == (TermCount("walk", 2, 2),)
    assert api.terms(offset=1, limit=1) == (TermCount("walk", 2, 2),)
    assert api.terms(sort_by="word", ascending=True)[0].word == "books"
    with pytest.raises(ValueError):
        api.terms(offset=-1)
    changed.assert_not_called()
    unsubscribe()
    control.finish(api.set_period("month", "3"))
    assert api.snapshot().stale_reason is None
    assert api.terms() == (TermCount("books", 2, 1),)
    assert api.snapshot().missing_count == 0


def test_no_source_and_guard_reasons(api, control, source):
    assert api.snapshot().source == "empty"
    assert api.analyze().reason == Reason.NO_SOURCE
    assert api.analyze_year().reason == Reason.NO_SOURCE
    control.finish(api.import_files([source]))
    for interaction, reason in (
        (Interaction(in_settings=True), Reason.SETTINGS),
        (Interaction(confirming_settings=True), Reason.CONFIRM_SETTINGS),
        (Interaction(dialog_open=True), Reason.DIALOG),
    ):
        api.set_interaction(interaction)
        assert api.unavailable(Action.ANALYZE) == api.analyze().reason == reason
        assert api.import_files([source]).reason == reason
    api.set_interaction(Interaction())
    control.finish(api.set_dates(date(2010, 1, 1), date(2010, 2, 1)))
    assert api.analyze().reason == Reason.EMPTY_SCOPE


def test_undated_documents_have_a_source_but_no_date_scope(api, control, tmp_path):
    """无日期原文可正常分析，只有日期操作缺少匹配内容。"""
    assert api.set_year(2026).reason == Reason.NO_SOURCE
    path = tmp_path / "待办.jsonl"
    path.write_text('{"content":"walk walk"}\n', encoding="utf-8")
    control.finish(api.import_files([path]))
    before = api.snapshot()
    assert before.total_count == 1 and before.dated_count == 0
    assert api.set_year(2026).reason == Reason.EMPTY_SCOPE
    assert api.set_period("month", "3").reason == Reason.EMPTY_SCOPE
    assert (
        api.set_dates(date(2026, 3, 1), date(2026, 3, 2)).reason == Reason.EMPTY_SCOPE
    )
    assert api.analyze_year().reason == Reason.EMPTY_SCOPE
    assert api.snapshot() == before
    assert api.unavailable(Action.ANALYZE) is None


def test_cache_and_annual_reuse_preserve_current_output(analyzed, runner, control):
    api = analyzed
    control.finish(api.generate_cloud())
    before = api.snapshot()
    image = api.workspace.output
    assert api.analyze().task_id is None
    assert api.snapshot() == before and api.workspace.output is image
    assert "batch_size" not in runner.analyze_documents.call_args.kwargs
    assert api.analyze_year().status == Status.SUCCEEDED
    assert api.analyze_year().task_id is None
    assert api.workspace.review_result is api.workspace.current_analysis
    assert api.workspace.output is image and api.revision == before.revision
    control.finish(api.set_year(2026))
    assert api.analyze().status == Status.SUCCEEDED
    assert api.workspace.current_analysis is api.workspace.review_result
    runner.analyze_documents.assert_called_once()


def test_annual_analysis_allows_switching_main_period(loaded, runner, control):
    api = loaded
    control.finish(api.set_period("month", "5"))
    control.finish(api.analyze())
    annual = api.analyze_year()
    assert api.set_review_year(2026).reason == Reason.BUSY
    assert api.set_year(None).reason == Reason.BUSY
    control.finish(api.set_period("month", "3"))
    control.finish(annual)
    assert api.workspace.review_result and not api.workspace.current_analysis
    assert api.snapshot().task.kind == "aggregate"
    control.run()
    control.deliver()
    assert api.terms() == (TermCount("books", 2, 1),)
    assert api.snapshot().scope_count == 1
    assert runner.analyze_documents.call_count == 2


def test_stale_analysis_and_changed_word_file_are_rejected(loaded, control):
    api = loaded
    op = api.analyze()
    api.workspace.set_period("month", "3")
    assert control.finish(op, Status.BLOCKED).reason == Reason.REVISION_CHANGED
    assert api.snapshot().term_count is None
    op = api.analyze()
    control.run()
    api.preferences.word_lists.files.stopwords.write_bytes(b"walk")
    control.deliver()
    assert op.reason == Reason.REVISION_CHANGED
    assert api.workspace.current_analysis is None
    control.finish(api.analyze())


def test_formatting_change_during_analysis_keeps_result_and_refreshes_raw_files(
    loaded, control
):
    api = loaded
    dictionary = api.preferences.word_lists.files.dictionary
    dictionary.write_bytes(b"walk\nbooks\n")
    op = api.analyze()
    control.run()
    dictionary.write_bytes(b"books\r\nwalk\r\n")
    control.deliver()
    assert op.status == Status.SUCCEEDED and api.terms()
    assert api.workspace.inputs.lists == api.preferences.word_lists.read()
    control.finish(api.set_word_membership("walk", Membership.STOPWORDS))
    assert dictionary.read_bytes() == b"books\r\n"


def test_reanalysis_failure_is_independent_of_word_save(analyzed, control, runner):
    api = analyzed
    saved = api.set_word_membership("books", Membership.STOPWORDS)
    assert saved.status == Status.SUCCEEDED and not control.work
    runner.analyze_documents.side_effect = RuntimeError("分词失败")
    control.finish(api.analyze(), Status.FAILED)
    assert saved.status == Status.SUCCEEDED and not api.terms()
    assert api.preferences.word_lists.read().words.stopwords == {"books"}
    runner.analyze_documents.side_effect = None
    control.finish(api.analyze())
    assert runner.analyze_documents.call_args.kwargs["word_lists"].stopwords == {
        "books"
    }
    assert api.snapshot().stale_reason is None and not api.snapshot().error


def test_analysis_progress_and_failure_use_real_runner_recovery(tmp_path, source):
    from wordkeep.engines.analysis import AnalysisRunner, AnnotatedSentence, Token

    loads = []

    class Retry:
        """首次创建时模拟内存分配失败，第二次完成标注。"""

        def __init__(self):
            """记录标注器的实际加载次数。"""
            loads.append(1)
            if len(loads) == 1:
                raise RuntimeError("bad allocation")

        def annotate(self, sentences, dictionary):
            """把英文空格分隔的词作为名词返回。"""
            for sentence in sentences:
                yield AnnotatedSentence(
                    sentence, tuple(Token(w, "NN") for w in sentence.split())
                )

    api = WorkbenchAPI(
        Preferences(tmp_path / "profile"), runner=AnalysisRunner(Retry, workers=1)
    )
    events = []
    api.changed.connect(lambda: events.append(api.snapshot()))
    try:
        api.import_files([source])
        op = api.analyze()
        assert op.status == Status.SUCCEEDED and len(loads) == 2
        assert api.terms() == (TermCount("books", 2, 1), TermCount("walk", 2, 2))
        assert api.terms("walk") == (TermCount("walk", 2, 2),)
        assert not any(e.error for e in events)
        assert any(e.task and e.task.progress == 1 for e in events)
    finally:
        api.shutdown()


def test_explicit_period_is_atomic_and_preserves_previous_year_on_error(
    api, source, control
):
    """换年与选时段同时提交，失败或重复选择均保留原有状态。"""
    with source.open("a", encoding="utf-8") as stream:
        stream.write('{"create_at":"2025-12-31","content":"walk"}\n')
    control.finish(api.import_files([source]))
    original = api.version
    control.finish(api.set_review_year(2025, expected=original))
    assert api.revision == original.revision and api.version != original
    assert (
        api.set_period("month", "3", expected=original).reason
        == Reason.REVISION_CHANGED
    )
    annual = api.analyze_year()
    assert api.set_period("month", "3", year=2026).reason == Reason.BUSY
    control.finish(annual)
    previous = api.snapshot()
    assert previous.years == (2026, 2025)
    review = api.workspace.review_result
    events = []
    disconnect = api.changed.connect(lambda: events.append(api.snapshot()))
    for year, kind, key, reason in (
        (2026, "month", "13", Reason.INVALID_PERIOD),
        (2026, "month", "2", Reason.EMPTY_SCOPE),
        (2026, "day", "2025-12-31", Reason.INVALID_PERIOD),
        (2026, "hour", "24", Reason.INVALID_PERIOD),
        (2024, "month", "3", Reason.INVALID_PERIOD),
    ):
        assert api.set_period(kind, key, year=year).reason == reason
        assert api.snapshot() == previous and api.workspace.review_result is review
    control.finish(api.set_period("month", "3", year=2026, expected=previous.version))
    march = api.snapshot()
    assert march.review_year == 2026 and march.selection.kind == "month"
    assert march.period == AnalysisRange(date(2026, 3, 1), date(2026, 3, 31))
    assert api.workspace.review_result is None
    control.finish(api.set_period("month", "03", year=2026))
    assert events == [march]
    disconnect()
    control.finish(api.set_period("day", "2025-12-31", year=2025))
    control.finish(api.set_period("hour", "14", year=2026))
    assert api.snapshot().period == AnalysisRange.year(2026, 14)


def test_stale_version_blocks_commands_before_side_effects(
    analyzed, source, control, tmp_path
):
    """跨入口命令统一核对版本，过期请求不提交任务、写文件或刷新界面。"""
    api = analyzed
    old = api.version
    control.finish(api.set_layout("width", 420, expected=old))
    before = api.snapshot()
    changes = Mock()
    disconnect = api.changed.connect(changes)
    dest = tmp_path / "词云.png"
    for op in (
        api.import_files([source], expected=old),
        api.remove_document("a", expected=old),
        api.set_period("month", "3", year=2026, expected=old),
        api.clear_period(expected=old),
        api.set_year(None, expected=old),
        api.set_dates(date(2026, 2, 1), date(2026, 3, 31), expected=old),
        api.set_review_year(2026, expected=old),
        api.set_analysis_settings(3, expected=old),
        api.analyze(expected=old),
        api.analyze_year(expected=old),
        api.set_word_membership("walk", Membership.STOPWORDS, expected=old),
        api.update_word_list("books", Membership.DICTIONARY, expected=old),
        api.set_mask(tmp_path / "未读取.png", expected=old),
        api.set_layout("width", 300, expected=old),
        api.generate_cloud(expected=old),
        api.export_png(dest, expected=old),
        api.export_glyph_zip(dest, expected=old),
    ):
        assert op.status == Status.BLOCKED and op.reason == Reason.REVISION_CHANGED
    assert api.snapshot() == before
    assert not control.work and not dest.exists()
    assert api.preferences.word_lists.read() == api.workspace.inputs.lists
    changes.assert_not_called()
    disconnect()


def test_analysis_settings_share_invalidation_and_version(analyzed, control):
    """只有有效的新设置会写盘并让已有词频和成图失效。"""
    api = analyzed
    control.finish(api.generate_cloud())
    before = api.snapshot()
    assert before.analysis_settings.min_occurrences == 2
    for invalid in (0, True, 1.5, 2**53):
        assert api.set_analysis_settings(invalid).reason == Reason.INVALID_ARGUMENT
    control.finish(api.set_analysis_settings(2))
    assert api.snapshot() == before
    api.set_interaction(Interaction(in_settings=True, confirming_settings=True))
    assert api.set_analysis_settings(3).reason == Reason.CONFIRM_SETTINGS
    control.finish(api.set_analysis_settings(3, from_settings=True))
    api.set_interaction(Interaction())
    after = api.snapshot()
    assert (
        after.version != before.version
        and after.stale_reason is None
        and after.term_count == 0
    )
    assert not after.has_output and api.terms() == ()
    assert after.analysis_settings.min_occurrences == 3
    assert api.preferences.inputs().config.min_occurrences == 3
    assert (
        before.analysis_settings.min_word_length
        == after.analysis_settings.min_word_length
    )


def test_date_draft_and_committed_period(loaded, control, tmp_path):
    """草稿按来源绑定，提交同一范围时也要通知界面恢复分析入口。"""
    api = loaded
    control.finish(api.set_year(2026))
    before = api.snapshot()
    control.finish(api.edit_dates("2026-01-01", "2026-12-31", submit=False))
    assert api.snapshot().date_draft.start == "2026-01-01"
    assert api.unavailable(Action.ANALYZE) == Reason.INVALID_PERIOD
    assert api.edit_dates("2026-01-", "").reason == Reason.INVALID_PERIOD
    assert api.set_period("month", "13").reason == Reason.INVALID_PERIOD
    control.finish(api.set_review_year(2026))
    assert api.snapshot().date_draft.start == "2026-01-"
    assert api.snapshot().version == before.version
    changed = Mock()
    disconnect = api.changed.connect(changed)
    control.finish(api.set_year(2026))
    changed.assert_called_once()
    disconnect()
    assert api.snapshot() == before
    api.edit_dates("", "")
    replacement = tmp_path / "第二份.jsonl"
    replacement.write_text(
        '{"create_at":"2024-02-01","content":"散步"}', encoding="utf-8"
    )
    control.finish(api.import_files([replacement]), Status.WAITING)
    control.finish(api.confirm_replace(True))
    assert api.snapshot().date_draft is None
    assert api.unavailable(Action.ANALYZE) is None


def test_partial_scope_and_append_analyze_only_missing_documents(
    loaded, runner, control, tmp_path
):
    """先分析三月，扩到全年、追加和移除后核对实际推理输入与篇数。"""
    api = loaded
    control.finish(api.set_period("month", "3"))
    control.finish(api.analyze())
    assert api.terms() == (TermCount("books", 2, 1),)
    control.finish(api.set_year(None))
    assert api.snapshot().missing_count == 1
    assert api.snapshot().term_count is None and not api.terms()
    control.finish(api.analyze())
    assert api.terms("walk") == (TermCount("walk", 2, 2),)
    extra = tmp_path / "补充.txt"
    extra.write_text("walk books", encoding="utf-8")
    control.finish(api.import_files([extra], append=True))
    assert api.snapshot().missing_count == 1 and not api.terms()
    control.finish(api.analyze())
    assert api.terms("walk") == (TermCount("walk", 3, 3),)
    assert api.documents().search(term="books").total == 2
    control.finish(api.remove_file(extra, confirmed=True))
    assert api.terms("books") == (TermCount("books", 2, 1),)
    assert api.documents().search(term="walk").total == 2
    assert [
        [p.text for p in c.args[0]] for c in runner.analyze_documents.call_args_list
    ] == [["walk books books"], ["walk"], ["walk books"]]


def test_month_and_year_reaggregate_with_new_threshold(analyzed, runner, control):
    """年度和月份分别筛选，放宽次数后可找回原本低于门槛的词。"""
    api = analyzed
    control.finish(api.analyze_year())
    control.finish(api.set_period("month", "5"))
    assert api.snapshot().term_count == 0 and api.snapshot().missing_count == 0
    assert len(api.workspace.keywords) == 2
    control.finish(api.set_analysis_settings(3))
    assert api.snapshot().term_count == 0 and api.workspace.keywords == ()
    control.finish(api.set_analysis_settings(1))
    assert api.terms() == (TermCount("walk", 1, 1),)
    assert api.workspace.review_result.frequencies == {"books": 2, "walk": 2}
    control.finish(api.clear_period())
    assert api.workspace.review_result is api.workspace.current_analysis
    runner.analyze_documents.assert_called_once()


def test_only_latest_aggregation_can_publish(analyzed, runner, control):
    """第一份结果已算完但还未投递，第二次切换只能展示五月的结果。"""
    api = analyzed
    first = api.set_period("month", "3")
    assert first.kind == "aggregate"
    control.run()
    latest = api.set_period("month", "5")
    assert first.reason == Reason.REVISION_CHANGED
    control.deliver()
    assert api.workspace.current_analysis is None
    assert api.snapshot().task.id == latest.task_id
    control.finish(latest)
    assert api.snapshot().term_count == 0
    assert api.workspace.current_analysis.post_count == 1
    runner.analyze_documents.assert_called_once()


def test_cancelled_incremental_analysis_keeps_only_previous_statistics(
    loaded, runner, control
):
    """取消补算只丢弃未提交批次，旧范围仍能直接汇总。"""
    api = loaded
    control.finish(api.set_period("month", "3"))
    control.finish(api.analyze())
    control.finish(api.clear_period())
    pending = api.analyze()
    control.run()
    api.cancel(pending.task_id)
    control.deliver()
    assert pending.status == Status.CANCELLED
    assert api.snapshot().missing_count == 1 and not api.terms()
    control.finish(api.set_period("month", "3"))
    assert api.terms() == (TermCount("books", 2, 1),)
    assert runner.analyze_documents.call_count == 2


def test_empty_documents_are_covered_and_word_changes_discard_statistics(
    api, runner, control, tmp_path
):
    """标注后没有候选词的原文也算已处理，修改词表后才需要再分析。"""
    path = tmp_path / "空词.jsonl"
    path.write_text(
        '{"created_at":"2025-01-01","text":"a"}\n'
        '{"created_at":"2025-02-01","text":"b"}\n',
        encoding="utf-8",
    )
    control.finish(api.import_files([path]))
    control.finish(api.analyze())
    control.finish(api.set_period("month", "1"))
    assert api.snapshot().missing_count == api.snapshot().term_count == 0
    control.finish(api.update_word_list("a", Membership.DICTIONARY))
    assert api.snapshot().missing_count == 1
    control.finish(api.analyze())
    assert api.terms()[0].word == "a"
    control.finish(api.clear_period())
    assert api.snapshot().missing_count == 1
    control.finish(api.update_word_list("b", Membership.STOPWORDS))
    assert api.snapshot().missing_count == 2
    assert runner.analyze_documents.call_count == 2


def test_equal_documents_keep_image_and_clear_cache_keeps_current_view(
    analyzed, control, runner
):
    """筛选标签变化但有序原文相同时保留成图，清缓存后换范围才需分词。"""
    api = analyzed
    control.finish(api.generate_cloud())
    image = api.workspace.output
    result = api.workspace.current_analysis
    control.finish(api.set_year(2026))
    control.finish(api.clear_cache())
    assert api.workspace.current_analysis is result and api.workspace.output is not None
    assert api.workspace.export_png == image.png
    assert api.snapshot().missing_count == 0
    control.finish(api.set_period("month", "5"))
    assert api.snapshot().missing_count == 1
    assert api.workspace.current_analysis is api.workspace.output is None
    control.finish(api.analyze())
    assert api.snapshot().term_count == 0
    assert runner.analyze_documents.call_count == 2


def test_aggregation_rechecks_external_word_list_before_commit(
    analyzed, control, runner
):
    """词表在汇总完成后、投递前改变时，旧范围结果和逐篇统计同时失效。"""
    api = analyzed
    pending = api.set_period("month", "3")
    control.run()
    api.preferences.word_lists.files.dictionary.write_text("walk", encoding="utf-8")
    control.deliver()
    assert pending.reason == Reason.REVISION_CHANGED
    assert api.workspace.current_analysis is None and api.snapshot().missing_count == 1
    control.finish(api.clear_period())
    assert api.snapshot().missing_count == 2
    runner.analyze_documents.assert_called_once()
