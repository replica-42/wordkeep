"""Exercise article workspaces with the real queue and a counted analyzer."""

import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest import TestCase
from unittest.mock import patch

from PySide6.QtCore import QEventLoop, QTimer, QUrl
from PySide6.QtGui import QGuiApplication
from wordkeep_backend import AnalysisResult, Post, Term
from wordkeep_backend.core.memory import available_memory

from wordkeep_qt.controller import Workbench
from wordkeep_qt.settings import Preferences


def analyze(config, entries, cancel, **kwargs):
    ids = frozenset(p.id for p in entries if "朋友" in p.text)
    count = sum(p.text.count("朋友") for p in entries)
    terms = ()
    if count >= config.min_occurrences:
        terms = (
            Term(
                "朋友", count, len(ids), frozenset(), ("朋友",), (entries[0].id,), ids
            ),
        )
    return AnalysisResult(terms, len(entries), len(entries))


class ArticleWorkspaceTest(TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QGuiApplication.instance() or QGuiApplication([])

    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.work = Workbench(Preferences(self.root / "profile"))
        self.addCleanup(self.work.shutdown)
        self.run_analysis = self.enterContext(
            patch.object(
                self.work.backend,
                "analyze",
                wraps=self.work.backend.analyze,
                side_effect=analyze,
            )
        )
        self.articles = self.work.articles

    def source(self, name, text):
        path = self.root / name
        path.write_text(text, encoding="utf-8")
        return QUrl.fromLocalFile(str(path))

    def finish(self, error=""):
        if self.work.job:
            loop = QEventLoop()

            def stop_when_idle():
                if self.work.job is None:
                    loop.quit()

            self.work.jobs.changed.connect(stop_when_idle)
            QTimer.singleShot(5000, loop, loop.quit)
            loop.exec()
            self.work.jobs.changed.disconnect(stop_when_idle)
        self.assertIsNone(self.work.job)
        self.assertEqual(self.work.error, error)

    def paste(self, title, body):
        self.articles.beginEdit(False)
        self.articles.saveText(title, body)
        self.finish()

    def test_append_only_submits_ordered_ids_and_body_on_request(self):
        self.paste("朋友标题", "周末和朋友出去散步。")
        self.assertFalse(self.work.state["hasTerms"])
        self.assertFalse(self.work.annual["hasPosts"])
        self.assertIsNone(self.work.timeline.period)
        first = self.articles.items[0]
        self.paste("第二篇", "我和朋友一起逛书店。")
        third = self.source("朋友.md", "# 春天\n\n天气晴朗。")
        self.assertTrue(self.work.dropPosts([third]))
        self.finish()
        self.assertEqual(self.run_analysis.call_count, 1)
        self.assertIsNone(self.work.details.analysis)
        self.work.analyze()
        self.finish()
        config, entries, _ = self.run_analysis.call_args.args
        self.assertEqual(config.min_occurrences, 2)
        self.assertEqual(entries[0], first.post)
        self.assertEqual(
            [p.text for p in entries],
            ["周末和朋友出去散步。", "我和朋友一起逛书店。", "春天\n天气晴朗。"],
        )
        self.assertTrue(all(type(p) is Post for p in entries))
        self.assertEqual(self.work.termDetail["docs"], 2)
        self.assertIn("朋友标题", self.work.termDetail["examples"])
        self.work.searchTerms("朋")
        self.work.readTerm("朋友")
        self.assertEqual(len(self.articles.page["rows"]), 2)
        self.articles.read(first.post.id)
        self.assertIn("<span", self.articles.document["text"])
        self.articles.back()
        self.assertTrue(self.articles.state["reading"])
        self.articles.back()
        self.assertEqual(self.work.termPage["query"], "朋")

    def test_empty_terms_hint_counts_bodies_across_articles(self):
        self.paste("标题不计入正文", "春" * 399)
        self.assertIn("可能太短", self.work.termPage["emptyHint"])
        self.paste("第二篇", "夏")
        self.assertEqual(self.work.termPage["emptyHint"], "")
        self.work.analyze()
        self.finish()
        hint = self.work.termPage["emptyHint"]
        self.assertNotIn("可能太短", hint)
        self.assertIn("至少出现 2 次", hint)

    def test_edit_and_duplicate_confirmation(self):
        self.paste("", "朋友\n朋友")
        article = self.articles.items[0]
        self.assertEqual(article.title, "朋友")
        result = self.work.details.analysis
        self.assertEqual(self.articles.beginEdit(True)["text"], article.post.text)
        self.articles.saveText("<b>标题</b>", article.post.text)
        self.assertIs(self.work.details.analysis, result)
        self.assertIn("&lt;b&gt;", self.work.termDetail["examples"])
        self.paste("重复", article.post.text)
        self.assertTrue(self.articles.prompt)
        self.articles.resolve(False)
        self.assertTrue(self.articles.editing)
        self.articles.cancel()
        self.assertIs(self.work.details.analysis, result)
        self.articles.beginEdit(True)
        self.articles.saveText("改稿", "新的内容")
        self.assertEqual(self.articles.items[0].post.id, article.post.id)
        self.assertIsNone(self.work.details.analysis)
        self.articles.remove(article.post.id)
        self.articles.resolve(False)
        self.assertTrue(self.work.filename)
        self.articles.remove(article.post.id)
        self.articles.resolve(True)
        self.assertFalse(self.work.filename)
        self.assertFalse(self.work.state["canAnalyze"])

    def test_word_edits_survive_append_and_cancelled_replacement(self):
        self.paste("原文", "朋友，朋友")
        self.work.edits.stage("朋友", "dictionary")
        other = self.source("补充.txt", "新朋友")
        self.work.dropPosts([other])
        self.finish()
        self.assertEqual(self.work.edits.pending, {"朋友": "dictionary"})
        self.work.analyze()
        self.finish()
        self.assertEqual(self.work.termDetail["docs"], 2)
        self.work.openFiles([other], False)
        self.finish()
        self.articles.accept()
        self.assertTrue(self.work.state["editsPrompt"])
        self.work.resolveWordEdits("cancel")
        self.articles.cancel()
        self.assertEqual(len(self.articles.items), 2)
        self.assertTrue(self.work.edits.pending)
        self.assertTrue(self.work.applyWordEdits())
        self.finish()
        self.assertFalse(self.work.edits.pending)
        self.assertEqual(
            self.work.preferences.dictionary.read_text(encoding="utf-8"), "朋友\n"
        )

    def test_mixed_or_failed_import_and_cancellation_preserve_snapshot(self):
        self.paste("随笔", "朋友和朋友")
        before = self.work.details.analysis
        other = self.source("新文章.txt", "新文章")
        blog = self.source("旧博文.jsonl", '{"content":"朋友"}')
        self.assertFalse(self.work.dropPosts([blog, other]))
        self.assertIn("单独", self.work.error)
        self.work.dismissError()
        broken = self.source("文档.doc", "损坏")
        self.work.dropPosts([broken])
        self.finish()
        self.assertFalse(self.articles.selected)
        self.articles.accept()
        self.articles.cancel()
        self.assertIs(before, self.work.details.analysis)
        waiting = Event()

        def pause(paths, current, cancel, progress):
            waiting.set()
            cancel.wait(3)

        with patch("wordkeep_qt.articles.read_articles", side_effect=pause):
            self.work.dropPosts([other])
            self.assertTrue(waiting.wait(2))
            self.assertTrue(self.work.state["cancellable"])
            with self.assertNoLogs("wordkeep_qt.tasks", level="ERROR"):
                self.work.cancel()
                self.finish()
        self.assertFalse(self.articles.batch)
        self.assertIs(before, self.work.details.analysis)
        self.assertEqual(len(self.articles.items), 1)

    def test_persistent_allocation_failure_reports_once_and_keeps_original(self):
        if sys.platform in ("win32", "darwin"):
            self.assertIsInstance(available_memory(), int)
        self.run_analysis.side_effect = None
        with (
            patch(
                "wordkeep_backend.core.inference._Model.annotate",
                side_effect=MemoryError("bad allocation"),
            ) as annotate,
            self.assertLogs("wordkeep_backend.core.inference", "WARNING") as retries,
            self.assertLogs("wordkeep_qt.tasks", level="ERROR") as logs,
        ):
            self.articles.beginEdit(False)
            self.articles.saveText("", "文章正文只在本地处理。")
            self.finish("可用内存不足。请关闭一些占用内存较多的应用后重试。")
        self.run_analysis.assert_called_once()
        self.assertEqual(annotate.call_count, 2)
        self.assertEqual(len(retries.output), 1)
        self.assertEqual(len(logs.output), 1)
        self.assertIn("analyze", logs.output[0])
        self.assertIn("Traceback", logs.output[0])
        self.assertIn("MemoryError: bad allocation", logs.output[0])
        self.assertNotIn("文章正文只在本地处理", logs.output[0])
        self.assertFalse(self.work.state["analyzed"])
        self.run_analysis.side_effect = analyze
        self.work.analyze()
        self.finish()
        self.assertTrue(self.work.state["analyzed"])

    def test_search_update_remove_undo_and_failure_retry(self):
        first = self.source("春.txt", "朋友朋友")
        second = self.source("秋.txt", "朋友散步")
        self.work.openFiles([first, second], False)
        self.finish()
        self.articles.accept()
        self.articles.search("秋")
        self.assertEqual(len(self.articles.page["rows"]), 1)
        self.work.analyze()
        self.finish()
        self.assertEqual(self.work.termDetail["docs"], 2)
        self.work.sortTerms(2)
        items = self.articles.items
        self.articles.remove(items[1].post.id)
        self.assertEqual(self.work.termPage["column"], 1)
        self.assertTrue(Path(second.toLocalFile()).is_file())
        self.articles.undo()
        self.assertEqual(self.articles.items, items)
        self.source("春.txt", "春天")
        self.work.dropPosts([first])
        self.finish()
        self.assertFalse(self.articles.selected)
        self.articles.choose(0, True)
        self.assertEqual(self.articles.preview["action"], "确认变更")
        self.articles.accept()
        self.assertEqual(self.articles.items[0].post.id, items[0].post.id)
        self.run_analysis.side_effect = ValueError("模拟失败")
        with self.assertLogs("wordkeep_qt.tasks", level="ERROR"):
            self.work.analyze()
            self.finish("模拟失败")
        self.assertEqual(len(self.articles.items), 2)
        self.assertFalse(self.work.state["analyzed"])
        self.run_analysis.side_effect = analyze
        self.work.analyze()
        self.finish()
        self.assertTrue(self.work.state["analyzed"])
        self.assertFalse(self.work.state["hasTerms"])
