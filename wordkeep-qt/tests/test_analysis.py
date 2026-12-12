"""Exercise analysis reuse with the real task queue and a counted backend."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from unittest import TestCase
from unittest.mock import patch

from PySide6.QtCore import QUrl
from PySide6.QtGui import QGuiApplication, QImage
from PySide6.QtTest import QTest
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
        self.assertEqual(self.preferences.stopwords.read_text(), "")
        self.assertEqual(self.run_analysis.call_count, 1)
        work.searchTerms("读")
        work.selectTerm("读书")
        self.run_analysis.return_value = AnalysisResult((terms[0], terms[3]), 2, 2)
        self.assertTrue(work.applyWordEdits())
        self.finish()
        self.assertEqual(self.run_analysis.call_count, 2)
        self.assertEqual(self.preferences.dictionary.read_text(), "朋友\n")
        self.assertEqual(self.preferences.stopwords.read_text(), "散步\n回家\n")
        self.assertFalse(work.edits.pending)
        self.assertEqual(work.termPage["query"], "读")
        self.assertEqual(work.termDetail["word"], "读书")
        self.assertIn("4 → 2", work.state["changes"])

    def test_conflicting_file_edit_preserves_pending_and_disk(self) -> None:
        self.work.analyze()
        self.finish()
        self.work.edits.stage("朋友", "stopwords")
        self.preferences.stopwords.write_text("散步\n", encoding="utf-8")
        self.assertFalse(self.work.applyWordEdits())
        self.assertIn("词表已更改", self.work.error)
        self.assertEqual(self.preferences.stopwords.read_text(), "散步\n")
        self.assertEqual(self.work.edits.pending, {"朋友": "stopwords"})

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

    def test_project_restores_scope_layout_sources_and_private_word_lists(self) -> None:
        work = self.work
        work.selectPeriod("month", "3")
        term = Term(
            "walk", 2, 1, frozenset({"pos"}), ("朋友散步",), ("1",), frozenset({"1"})
        )
        self.run_analysis.return_value = AnalysisResult((term,), 1, 1)
        work.analyze()
        self.finish()
        studio = work.studio
        studio.options.font = FONT_PATH
        studio.previewTextMask("WK", FONT_PATH, 640, 360, 0, True, True)
        self.finish()
        self.assertTrue(studio.applyTextMask())
        studio.generate()
        self.finish()
        picture = studio.output
        path = self.preferences.profile / "三月.wordkeep"
        work.saveProject(QUrl.fromLocalFile(str(path)))
        self.finish()
        work.clearSelection()
        self.preferences.stopwords.write_text("原词\n", encoding="utf-8")
        self.assertTrue(work.dropPosts([QUrl.fromLocalFile(str(path))]))
        self.finish()
        self.assertEqual(self.run_analysis.call_count, 1)
        self.assertEqual(work.timeline.selection.key, "3")
        self.assertEqual(work.details.analysis, self.run_analysis.return_value)
        self.assertEqual(studio.output, picture)
        self.assertEqual(len(studio.options.mask.glyphs), 2)
        self.assertTrue(studio.textMaskDefaults()["bold"])
        self.assertTrue(studio.cloud["exportable"])
        studio.setCloud("colormap", "viridis")
        self.finish()
        self.assertEqual(studio.output.layout, picture.layout)
        self.assertNotEqual(studio.output.png, picture.png)
        work.edits.stage("walk", "stopwords")
        self.assertTrue(work.applyWordEdits())
        self.finish()
        self.assertEqual(work.analysis.inputs.stopwords, {"walk"})
        self.assertEqual(self.preferences.stopwords.read_text(), "原词\n")
        work.openPosts(self.url)
        self.finish()
        self.assertFalse(work.state["project"])
        self.assertIs(work.settings_session.analysis_preferences, self.preferences)
        self.assertEqual(studio.options.colormap, "ocean")
        self.assertFalse(studio.cloud["previous"])

    def test_project_embeds_image_mask_without_an_export(self) -> None:
        work = self.work
        work.analyze()
        self.finish()
        image = QImage(120, 60, QImage.Format.Format_RGB32)
        image.fill(0xFF000000)
        mask_file = self.preferences.profile / "mask.jpg"
        self.assertTrue(image.save(str(mask_file)))
        work.studio.chooseMask(QUrl.fromLocalFile(str(mask_file)))
        raw = mask_file.read_bytes()
        path = self.preferences.profile / "图形.wordkeep"
        work.saveProject(QUrl.fromLocalFile(str(path)))
        self.finish()
        mask_file.unlink()
        work.openPosts(QUrl.fromLocalFile(str(path)))
        self.finish()
        self.assertEqual(work.studio.options.mask.read_bytes(), raw)
        self.assertFalse(work.studio.options.mask.is_text)
        self.assertEqual(work.studio.options.canvas(), (120, 60))
        self.assertFalse(work.studio.cloud["exportable"])
        self.assertEqual(self.run_analysis.call_count, 1)

    def test_invalid_project_keeps_original_posts(self) -> None:
        posts = self.work.timeline.posts
        path = self.preferences.profile / "invalid.wordkeep"
        path.write_bytes(b"invalid")
        self.work.openPosts(QUrl.fromLocalFile(str(path)))
        self.finish("作品文件无效或版本不受支持。File is not a zip file")
        self.assertIs(self.work.timeline.posts, posts)
        self.assertFalse(self.work.state["project"])

    def test_share_excerpt_comes_from_selected_original_and_optional_date(self) -> None:
        work = self.work
        term = Term("散步", 1, 1, frozenset(), (), post_ids=frozenset({"1"}))
        self.run_analysis.return_value = AnalysisResult((term,), 2, 2)
        work.setResultTab(1)
        self.finish()
        work.openShare()
        self.assertEqual([item["day"] for item in work.shareChoices()], ["2026-03-04"])
        work.renderShare(True, 0, "散步", True)
        image = work.images.frames["share"]
        work.renderShare(True, 0, "散步", False)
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
        self.preferences.set_analysis(32, 3, dictionary="", stopwords="")
        work.analyze()
        self.finish()
        self.assertEqual(self.run_analysis.call_count, 4)
        self.assertEqual(self.run_analysis.call_args.args[0].min_occurrences, 3)
        work.openSettings(2, "朋友")
        work.settings.save()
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
        self.finish()
        self.assertFalse(work.state["analyzed"])
        self.run_analysis.side_effect = ValueError("分析失败")
        work.setResultTab(1)
        self.finish(error="分析失败")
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
