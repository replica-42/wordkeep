"""Exercise analysis reuse with the real task queue and a counted backend."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from unittest import TestCase
from unittest.mock import patch

from PySide6.QtCore import QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtTest import QSignalSpy, QTest
from wordcloud.wordcloud import FONT_PATH
from wordkeep_backend import AnalysisResult, Post, Term

from wordkeep_qt.analysis import AnalysisSession
from wordkeep_qt.controller import Workbench
from wordkeep_qt.settings import Preferences


class SessionTest(TestCase):
    def test_key_includes_post_order_and_eviction_respects_recent_use(self) -> None:
        session = AnalysisSession()
        posts = tuple(Post(str(i), "原文") for i in range(session.CACHE_SIZE))
        result = AnalysisResult((), len(posts), len(posts))
        session.remember(posts, result)
        self.assertIsNone(session.lookup(posts[::-1]))
        for post in posts[:-1]:
            session.remember((post,), AnalysisResult((), 1, 1))
        self.assertIs(session.lookup(posts), result)
        session.remember(posts[-1:], AnalysisResult((), 1, 1))
        self.assertIsNone(session.lookup(posts[:1]))
        self.assertIs(session.lookup(posts), result)


class WorkbenchAnalysisTest(TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QGuiApplication.instance() or QGuiApplication([])

    def setUp(self) -> None:
        root = Path(self.enterContext(TemporaryDirectory()))
        path = root / "posts.jsonl"
        path.write_text(
            '{"id":1,"created_at":"2026-03-04","text":"朋友散步"}\n'
            '{"id":2,"created_at":"2026-05-01","text":"朋友"}\n',
            encoding="utf-8",
        )
        self.url = QUrl.fromLocalFile(str(path))
        self.preferences = Preferences(root / "profile")
        self.work = Workbench(self.preferences)
        self.addCleanup(self.work.shutdown)
        self.run_analysis = self.enterContext(
            patch.object(self.work.backend, "analyze")
        )
        self.run_analysis.return_value = AnalysisResult((), 2, 2)
        self.work.openPosts(self.url)
        self.finish()

    def finish(self, error: str = "") -> None:
        deadline = monotonic() + 5
        while self.work.job and monotonic() < deadline:
            QTest.qWait(10)
        self.assertIsNone(self.work.job)
        self.assertEqual(self.work.error, error)

    def test_batch_word_changes_are_undoable_and_reanalyze_once(self) -> None:
        work = self.work
        self.preferences.dictionary.write_text("回家\n", encoding="utf-8")
        terms = tuple(
            Term(word, 2, 1, frozenset(), ())
            for word in ("朋友", "散步", "回家", "读书")
        )
        self.run_analysis.return_value = AnalysisResult(terms, 2, 2)
        work.analyze()
        self.finish()
        work.edits.stage("朋友", "dictionary")
        work.edits.toggle("散步")
        work.edits.toggle("回家")
        work.edits.stage("", "stopwords")
        work.edits.remove("散步")
        work.edits.undo()
        self.assertEqual(len(work.edits.pending), 3)
        self.assertEqual(self.preferences.stopwords.read_text(encoding="utf-8"), "")
        self.assertEqual(self.run_analysis.call_count, 1)
        work.searchTerms("读")
        work.selectTerm("读书")
        self.run_analysis.return_value = AnalysisResult((terms[0], terms[3]), 2, 2)
        self.assertTrue(work.applyWordEdits())
        self.finish()
        self.assertEqual(self.run_analysis.call_count, 2)
        self.assertEqual(
            self.preferences.dictionary.read_text(encoding="utf-8"), "朋友\n"
        )
        self.assertEqual(
            self.preferences.stopwords.read_text(encoding="utf-8"), "散步\n回家\n"
        )
        self.assertFalse(work.edits.pending)
        self.assertEqual(work.termPage["query"], "读")
        self.assertEqual(work.termDetail["word"], "读书")
        self.assertIn("4 → 2", work.status)
        work.jobs.clear_notice()
        self.assertEqual(work.status, "")

    def test_move_or_remove_historical_duplicates_and_undo(self) -> None:
        work = self.work
        self.preferences.dictionary.write_text("朋友\n散步\n", encoding="utf-8")
        self.preferences.stopwords.write_text("朋友\n天气\n", encoding="utf-8")
        self.run_analysis.return_value = AnalysisResult(
            (Term("朋友", 2, 2, frozenset(), ()),), 2, 2
        )
        work.analyze()
        self.finish()
        self.assertTrue(work.termDetail["dictionary"])
        self.assertFalse(work.termDetail["stopwords"])
        self.assertTrue(work.edits.state["cleanup"])
        work.edits.stage("朋友", "stopwords")
        work.edits.stage("散步", "normal")
        work.edits.stage("天气", "normal")
        self.assertEqual(
            [row["label"] for row in work.edits.state["pending"]],
            ["移至停用词", "移出个人词典", "移出停用词"],
        )
        work.edits.undo()
        self.assertTrue(work.applyWordEdits())
        self.finish()
        self.assertEqual(
            self.preferences.word_lists.read().words, (set(), {"朋友", "天气"})
        )
        self.assertFalse(work.edits.state["cleanup"])

    def test_move_confirmation_resumes_save_and_analyze_once(self) -> None:
        work = self.work
        self.preferences.dictionary.write_text("朋友\n", encoding="utf-8")
        work.openSettings(2, "朋友")
        work.saveAndAnalyze()
        self.assertTrue(work.settings.prompt)
        self.assertTrue(work.in_settings)
        self.assertEqual(self.run_analysis.call_count, 0)
        work.settings.resolvePrompt("save")
        self.finish()
        self.assertFalse(work.in_settings)
        self.assertEqual(self.run_analysis.call_count, 1)
        self.assertEqual(
            self.run_analysis.call_args.kwargs["word_lists"], (set(), {"朋友"})
        )

    def test_conflicting_file_edit_preserves_pending_and_disk(self) -> None:
        self.work.analyze()
        self.finish()
        self.work.edits.stage("朋友", "stopwords")
        self.preferences.stopwords.write_text("散步\n", encoding="utf-8")
        self.assertFalse(self.work.applyWordEdits())
        self.assertIn("词表已更改", self.work.error)
        self.assertEqual(
            self.preferences.stopwords.read_text(encoding="utf-8"), "散步\n"
        )
        self.assertEqual(self.work.edits.pending, {"朋友": "stopwords"})

    def test_import_checks_file_before_asking_and_keeps_original_on_cancel(self):
        work = self.work
        work.analyze()
        self.finish()
        work.edits.stage("朋友", "dictionary")
        original = work.details.analysis
        path = Path(self.url.toLocalFile()).with_name("next.jsonl")
        url = QUrl.fromLocalFile(str(path))
        path.write_text("broken", encoding="utf-8")
        with self.assertLogs("wordkeep_qt.tasks", level="ERROR") as logs:
            work.openPosts(url)
            self.finish("第 1 行：JSON 格式无效。")
        self.assertIn("import", logs.output[0])
        self.assertFalse(work.awaiting_confirmation)
        path.write_text('{"created_at":"2024-02-01","text":"看书"}', encoding="utf-8")
        self.assertTrue(work.dropPosts([url]))
        self.finish()
        self.assertIn(path.name, work.state["editsPrompt"]["message"])
        self.assertFalse(work.requestClose())
        work.resolveWordEdits("cancel")
        self.assertEqual(Path(work.document_path), Path(self.url.toLocalFile()))
        self.assertIs(work.details.analysis, original)
        self.assertEqual(work.edits.pending, {"朋友": "dictionary"})
        self.assertFalse(self.preferences.dictionary.read_text(encoding="utf-8"))
        work.openPosts(url)
        self.finish()
        work.resolveWordEdits("save")
        self.assertEqual(Path(work.document_path), path)
        self.assertEqual(
            self.preferences.dictionary.read_text(encoding="utf-8"), "朋友\n"
        )
        self.assertFalse(work.edits.pending)
        self.assertIsNone(work.details.analysis)
        self.assertEqual(self.run_analysis.call_count, 1)

    def test_only_entering_a_word_list_requires_resolving_pending_edits(self):
        work = self.work
        work.analyze()
        self.finish()
        work.edits.stage("朋友", "dictionary")
        work.setDates("2026-03-01", "2026-03-31")
        work.analyze()
        self.finish()
        work.openSettings(0, "")
        self.assertFalse(work.awaiting_confirmation)
        work.settings.navigate(1)
        self.assertTrue(work.state["editsPrompt"])
        work.resolveWordEdits("cancel")
        self.assertEqual(work.settings.section, 0)
        self.assertTrue(work.edits.pending)
        work.settings.navigate(1)
        work.resolveWordEdits("save")
        self.assertEqual(work.settings.section, 1)
        self.assertEqual(work.settings.draft["text"], "朋友\n")
        self.assertFalse(work.edits.pending)
        self.assertIn("个人词典新增 1 个词", work.state["staleReason"])
        self.assertEqual(self.run_analysis.call_count, 2)

    def test_close_on_conflict_preserves_draft_and_resumes_after_reanalysis(self):
        work = self.work
        ready = []
        work.closeReady.connect(lambda: ready.append(True))
        work.analyze()
        self.finish()
        work.edits.stage("朋友", "stopwords")
        self.preferences.dictionary.write_text("散步\n", encoding="utf-8")
        self.assertFalse(work.requestClose())
        work.resolveWordEdits("save")
        self.assertIn("词表已更改", work.state["editsPrompt"]["error"])
        self.assertFalse(ready)
        work.resolveWordEdits("cancel")
        self.assertFalse(work.jobs.closing)
        self.assertTrue(work.edits.pending)
        self.assertTrue(work.state["staleReason"])
        work.analyze()
        self.finish()
        self.assertFalse(work.requestClose())
        work.resolveWordEdits("save")
        self.assertEqual(ready, [True])
        self.assertTrue(work.requestClose())
        self.assertEqual(self.preferences.word_lists.read().words, ({"散步"}, {"朋友"}))
        self.assertEqual(self.run_analysis.call_count, 2)

    def test_close_with_dirty_settings_and_staged_edits_resolves_both_in_order(self):
        work = self.work
        work.analyze()
        self.finish()
        work.edits.stage("朋友", "stopwords")
        work.openSettings(0, "")
        new_minimum = work.settings.draft["minimum"] + 1
        work.settings.edit("minimum", new_minimum)
        self.assertFalse(work.requestClose())
        self.assertTrue(work.settings.state["prompt"])
        self.assertFalse(work.state["editsPrompt"])
        work.settings.resolvePrompt("save")
        self.assertEqual(self.preferences.analysis_values()["minimum"], new_minimum)
        self.assertTrue(work.state["editsPrompt"])
        self.assertFalse(work.settings.state["prompt"])
        work.resolveWordEdits("cancel")
        self.assertFalse(work.jobs.closing)
        self.assertTrue(work.edits.pending)

    def test_new_import_resets_the_period_and_review_year(self) -> None:
        work = self.work
        work.selectPeriod("month", "3")
        self.assertEqual(len(work.timeline.visible), 1)
        work.analyze()
        self.finish()
        path = self.preferences.profile / "other.jsonl"
        path.write_text(
            '{"create_at":"2026-03-05","content":"春游"}\n'
            '{"create_at":"2026-06-01","content":"海边"}\n'
            '{"create_at":"2025-03-04","content":"去年"}\n',
            encoding="utf-8",
        )
        work.openPosts(QUrl.fromLocalFile(str(path)))
        self.finish()
        self.assertTrue(work.state["fullFile"])
        self.assertEqual(len(work.timeline.visible), 3)
        self.assertIsNone(work.timeline.selection)
        work.setReviewYear("2025")
        work.setAnalysisYear("2026")
        self.assertEqual(work.review.year, 2025)
        work.openPosts(QUrl.fromLocalFile(str(path)))
        self.finish()
        self.assertTrue(work.state["fullFile"])
        self.assertEqual(work.review.year, 2026)
        workspace = self.preferences.profile / "workspace"
        self.assertFalse((workspace / "review_year.json").exists())
        self.assertFalse((workspace / "analysis_range.json").exists())

    def test_reimport_uses_saved_word_lists_and_clears_document_state(self) -> None:
        work = self.work
        self.run_analysis.return_value = AnalysisResult(
            (Term("walk", 2, 1, frozenset(), ()),), 2, 2
        )
        work.analyze()
        self.finish()
        work.edits.stage("walk", "dictionary")
        self.assertTrue(work.applyWordEdits())
        self.finish()
        work.studio.options.font = FONT_PATH
        work.studio.options.width, work.studio.options.height = 240, 160
        work.studio.generate()
        self.finish()
        self.assertTrue(work.studio.cloud["exportable"])
        work.edits.stage("walk", "stopwords")
        self.assertEqual(work.edits.pending, {"walk": "stopwords"})

        path = self.preferences.profile / "other.ndjson"
        path.write_text(
            '{"create_at":"2025-01-01","content":"散步"}\n', encoding="utf-8"
        )
        self.assertTrue(work.dropPosts([QUrl.fromLocalFile(str(path))]))
        self.finish()
        self.assertTrue(work.state["editsPrompt"])
        self.assertTrue(work.edits.pending)
        work.resolveWordEdits("discard")
        self.assertFalse(work.edits.pending)
        self.assertIsNone(work.details.analysis)
        self.assertIsNone(work.studio.output)
        self.assertFalse(work.studio.cloud["previous"])
        self.assertEqual(work.review.year, 2025)
        work.analyze()
        self.finish()
        self.assertEqual(work.analysis.inputs.dictionary, {"walk"})
        self.assertFalse(work.analysis.inputs.stopwords)

    def test_recolor_keeps_layout_and_updates_png_export(self) -> None:
        work = self.work
        self.run_analysis.return_value = AnalysisResult(
            (Term("walk", 2, 1, frozenset(), ()),), 2, 2
        )
        work.analyze()
        self.finish()
        studio = work.studio
        studio.options.font = FONT_PATH
        studio.options.width, studio.options.height = 240, 160
        studio.generate()
        self.finish()
        original = studio.output
        studio.setCloud("colormap", "viridis")
        self.finish()
        self.assertEqual(studio.output.layout, original.layout)
        self.assertNotEqual(studio.output.png, original.png)
        self.assertEqual(studio.export_png, studio.output.png)
        self.assertEqual(self.run_analysis.call_count, 1)
        self.assertIn("已换色", work.status)
        studio.setCloud("scale", 2.0)
        self.assertEqual(work.state["statusKind"], "stale")
        self.assertIn("导出倍率已改为 2 倍", work.status)
        self.assertIsNone(studio.export_png)
        studio.setCloud("words", 200)
        self.assertIn("排版已更改", work.status)
        studio.setCloud("scale", 1.0)
        self.assertEqual(work.state["statusKind"], "stale")
        work.setResultTab(1)
        self.finish()
        self.assertEqual(work.status, "")
        work.setResultTab(0)
        self.assertIn("排版已更改", work.status)
        studio.setCloud("words", 400)
        self.assertEqual(work.state["statusKind"], "idle")
        self.assertEqual(studio.export_png, studio.output.png)

    def test_shutdown_stops_the_notice_timer(self) -> None:
        self.work.jobs.notify("文件已读取")
        self.assertTrue(self.work.jobs._timeout.isActive())
        self.work.shutdown()
        self.assertFalse(self.work.jobs._timeout.isActive())

    def test_status_expires_and_a_new_task_supersedes_old_notices(self):
        work = self.work
        self.assertEqual(work.state["statusKind"], "notice")
        expired = QSignalSpy(work.jobs._timeout.timeout)
        work.jobs.notify("文件已读取", duration_ms=10)
        self.assertTrue(expired.wait(1000))
        self.assertEqual(work.state["statusKind"], "idle")
        self.assertEqual(work.status, "")
        work.jobs.notify("已保存", duration_ms=10)
        work.jobs.notify("已换色")
        self.assertFalse(expired.wait(50))
        self.assertEqual(work.status, "已换色")
        work.analyze()
        self.assertEqual(work.state["statusKind"], "running")
        self.finish()
        self.assertEqual(work.state["statusKind"], "notice")
        work.setDates("2026-01-01", "2026-04-30")
        self.assertEqual(work.status, "")
        self.assertTrue(work.state["stale"])

    def test_error_banner_clears_feedback_and_dismissal_restores_layout_hint(self):
        work = self.work
        self.run_analysis.return_value = AnalysisResult(
            (Term("walk", 2, 1, frozenset(), ()),), 2, 2
        )
        work.analyze()
        self.finish()
        studio = work.studio
        studio.options.font = FONT_PATH
        studio.options.width, studio.options.height = 240, 160
        studio.generate()
        self.finish()
        self.assertEqual(work.status, "词云已生成")
        studio.setCloud("width", 480)
        self.assertEqual(work.state["statusKind"], "stale")
        with (
            patch(
                "wordkeep_qt.studio.generate_wordcloud", side_effect=ValueError("失败")
            ),
            self.assertLogs("wordkeep_qt.tasks", level="ERROR") as logs,
        ):
            studio.generate()
            self.assertEqual(work.state["statusKind"], "running")
            self.finish(error="失败")
        self.assertIn("generate", logs.output[0])
        self.assertEqual(work.state["statusKind"], "error")
        self.assertFalse(work.status)
        work.dismissError()
        self.assertIn("请重新生成", work.status)
        self.assertFalse(studio.cloud["exportable"])
        work.setDates("2026-01-01", "2026-04-30")
        self.assertTrue(work.state["stale"])
        self.assertFalse(work.status)

    def test_setting_save_can_reanalyze_or_leave_the_last_picture_for_comparison(
        self,
    ) -> None:
        work = self.work
        self.run_analysis.return_value = AnalysisResult(
            (Term("walk", 2, 1, frozenset(), ()),), 2, 2
        )
        work.analyze()
        self.finish()
        work.studio.options.font = FONT_PATH
        work.studio.options.width, work.studio.options.height = 240, 160
        work.studio.generate()
        self.finish()
        self.assertTrue(work.studio.cloud["exportable"])
        work.openSettings(2, "散步")
        work.settings_session.save()
        self.assertIn("停用词新增 1 个词", work.state["staleReason"])
        self.assertTrue(work.studio.cloud["previous"])
        self.assertFalse(work.studio.cloud["exportable"])
        work.settings_session.edit("text", "散步\n朋友\n")
        work.saveAndAnalyze()
        self.finish()
        self.assertFalse(work.in_settings)
        self.assertEqual(self.run_analysis.call_count, 2)
        self.assertFalse(work.state["stale"])
        self.assertIn("/previous/", work.studio.cloud["previous"])

    def test_share_excerpt_comes_from_selected_original_and_optional_date(self) -> None:
        work = self.work
        term = Term("散步", 1, 1, frozenset(), (), post_ids=frozenset({"1"}))
        self.run_analysis.return_value = AnalysisResult((term,), 2, 2)
        work.setResultTab(1)
        self.finish()
        work.openShare()
        self.assertEqual([item["day"] for item in work.shareChoices()], ["2026-03-04"])
        # Different lengths keep the images distinct even with fallback glyphs.
        work.renderShare(True, 0, "朋友散步", True)
        image = work.images.frames["share"]
        work.renderShare(True, 0, "朋友散步", False)
        self.assertNotEqual(image, work.images.frames["share"])
        work.renderShare(True, 0, "朋友", True)
        self.assertNotEqual(image, work.images.frames["share"])
        work.renderShare(True, 0, "自拟句", True)
        self.assertTrue(work.share_error)
        self.assertNotIn("share", work.images.frames)

    def test_terms_to_review_keeps_selection_and_explicit_refresh_runs(self) -> None:
        friends = Term("朋友", 2, 2, frozenset(), (), post_ids=frozenset({"1", "2"}))
        walk = Term("散步", 1, 1, frozenset(), (), post_ids=frozenset({"1"}))
        first = AnalysisResult((friends, walk), 2, 2)
        self.run_analysis.return_value = first
        work = self.work
        work.analyze()
        self.finish()
        work.searchTerms("散")
        work.selectTerm("散步")
        work.setResultTab(1)
        self.assertIsNone(work.job)
        self.assertIs(work.review.result, first)
        work.selectKeyword("朋友")
        self.assertEqual(work.reader["page"]["count"], 2)
        work.setResultTab(0)
        self.assertEqual(work.termPage["query"], "散")
        self.assertEqual(work.termDetail["word"], "散步")
        self.assertEqual(work.state["start"], "2026-03-04")
        self.assertEqual(self.run_analysis.call_count, 1)

        # The selected date range and the calendar year cover the same records.
        work.setAnalysisYear("2026")
        work.analyze()
        self.assertIsNone(work.job)
        self.assertIs(work.details.analysis, first)
        refreshed = AnalysisResult((friends,), 2, 2)
        self.run_analysis.return_value = refreshed
        work.analyze()
        self.finish()
        self.assertEqual(self.run_analysis.call_count, 2)
        self.assertIs(work.details.analysis, refreshed)
        self.assertIs(work.review.result, refreshed)

    def test_empty_terms_hint_uses_selected_dates_and_configured_minimum(self) -> None:
        work = self.work
        path = Path(self.url.toLocalFile())
        outside_period = "夏" * 400
        path.write_text(
            '{"created_at":"2026-03-04","text":"春天"}\n'
            f'{{"created_at":"2026-05-01","text":"{outside_period}"}}\n',
            encoding="utf-8",
        )
        work.openPosts(self.url)
        self.finish()
        self.preferences.set_analysis(32, 3)
        work.setDates("2026-03-01", "2026-03-31")
        work.analyze()
        self.finish()
        self.assertIn("可能太短", work.termPage["emptyHint"])
        self.assertIn("至少出现 3 次", work.termPage["emptyHint"])

        self.preferences.set_analysis(32, 1)
        work.showAllYears()
        work.analyze()
        self.finish()
        hint = work.termPage["emptyHint"]
        self.assertNotIn("可能太短", hint)
        self.assertIn("1 次", hint)

    def test_reimport_and_config_changes_invalidate_even_empty_results(self) -> None:
        work = self.work
        work.setResultTab(1)
        self.finish()
        work.setResultTab(0)
        work.analyze()
        self.assertIsNone(work.job)
        self.assertTrue(work.state["analyzed"])
        self.assertEqual(self.run_analysis.call_count, 1)

        work.openPosts(self.url)
        self.finish()
        work.analyze()
        self.finish()
        self.assertEqual(self.run_analysis.call_count, 2)
        work.setResultTab(1)
        work.setResultTab(0)
        self.preferences.dictionary.write_text("朋友\n", encoding="utf-8")
        work.setResultTab(1)
        self.finish()
        self.assertTrue(work.state["stale"])
        self.assertEqual(self.run_analysis.call_count, 3)

        work.setResultTab(0)
        self.preferences.set_analysis(32, 3)
        work.analyze()
        self.finish()
        self.assertEqual(self.run_analysis.call_count, 4)
        self.assertEqual(self.run_analysis.call_args.args[0].min_occurrences, 3)
        work.openSettings(2, "朋友")
        work.settings.save()
        self.assertEqual(work.settings.prompt["accept"], "确认移动并保存")
        work.settings.resolvePrompt("save")
        work.settings.navigate(-1)
        work.analyze()
        self.finish()
        self.assertEqual(self.run_analysis.call_count, 5)

    def test_cancelled_and_failed_jobs_leave_no_reusable_result(self) -> None:
        work = self.work
        work.analyze()
        # Cancel after the worker sends its result, before the GUI processes it.
        self.assertTrue(work.jobs.pool.waitForDone(2000))
        work.cancel()
        self.assertEqual(work.state["statusKind"], "cancelling")
        self.finish()
        self.assertIn("已取消", work.status)
        self.assertFalse(work.state["analyzed"])
        self.run_analysis.side_effect = ValueError("分析失败")
        with self.assertLogs("wordkeep_qt.tasks", level="ERROR") as logs:
            work.setResultTab(1)
            self.finish(error="分析失败")
        self.assertIn("annual", logs.output[0])
        self.assertIsNone(work.review.result)
        self.run_analysis.side_effect = None
        work.analyzeYear()
        self.finish()
        self.assertIsNotNone(work.review.result)
        self.assertEqual(self.run_analysis.call_count, 3)

    def test_switching_tabs_during_analysis_uses_the_pending_result(self) -> None:
        work = self.work
        work.analyze()
        work.setResultTab(1)
        self.finish()
        QTest.qWait(20)
        self.assertIs(work.review.result, work.details.analysis)
        self.assertIsNotNone(work.review.result)
        self.assertEqual(self.run_analysis.call_count, 1)
