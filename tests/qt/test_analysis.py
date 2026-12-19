"""检查分析任务、词表和成图在命令与窗口之间的同步。"""

from unittest.mock import patch
from zipfile import ZipFile

import pytest
from PySide6.QtGui import QImage

from tests.qt.scenario import WindowCase
from wordkeep.application import Reason, Status
from wordkeep.domain.wordlists import Membership


@pytest.mark.integration
@pytest.mark.usefixtures("model_home")
class AnalysisTests(WindowCase):
    """检查分析任务、词表和成图在命令与窗口之间的同步。"""

    def test_python_commands_and_window_share_one_cloud(self):
        """交替通过命令和窗口操作，核对版本保护和导出内容。"""
        with self.window() as ui:
            api = ui.work.api
            api.import_files([self.source])
            ui.ready()
            api.set_review_year(2025)
            events = []
            disconnect = api.changed.connect(lambda: events.append(api.snapshot()))
            api.set_period("month", "3", year=2026, expected=api.version)
            api.set_period("month", "3", year=2026)
            disconnect()
            self.assertEqual(events, [api.snapshot()])
            self.assertEqual(ui.item("reviewYear").property("currentText"), "2026")
            self.assertEqual(ui.work.state["selectionKey"], "3")
            self.assertEqual(ui.item("analyzePosts").property("text"), "分析 4 篇")
            api.analyze()
            ui.ready()
            self.assertEqual(api.terms("朋友")[0].document_count, 4)
            ui.work.searchTerms("朋友")
            page, detail = ui.work.termPage, ui.work.termDetail
            version = api.version
            api.terms("书店", sort_by="document_count")
            api.memberships(["朋友", "书店"])
            self.assertEqual((ui.work.termPage, ui.work.termDetail), (page, detail))
            self.assertEqual(api.version, version)
            self.assertEqual(ui.item("readTerm").property("text"), "查看 4 篇原文")
            self.assertTrue(ui.item("generateCloud").isEnabled())
            api.generate_cloud()
            ui.ready()
            self.assertTrue(ui.item("exportCloud").isEnabled())
            preview = ui.item("cloudPreview")
            first = preview.property("source")
            version = api.version
            ui.work.setDates("2026-03-", "2026-03-31")
            self.assertFalse(ui.item("generateCloud").isEnabled())
            self.assertFalse(ui.item("exportCloud").isEnabled())
            path = self.root / "current.png"
            for command in (api.analyze(), api.generate_cloud(), api.export_png(path)):
                self.assertEqual(command.reason, Reason.INVALID_PERIOD)
            self.assertFalse(path.exists())
            self.assertEqual(ui.work.state["start"], "2026-03-")
            self.assertEqual(api.version, version)
            ui.work.setDates("2026-03-01", "2026-03-31")
            self.assertTrue(ui.item("exportCloud").isEnabled())
            api.set_layout("colormap", "viridis")
            ui.ready()
            self.assertNotEqual(preview.property("source"), first)
            revision = api.revision
            output = self.generate(ui, "manual-layout")
            stale = api.export_png(path, expected=revision)
            self.assertEqual(stale.reason, Reason.REVISION_CHANGED)
            self.assertFalse(path.exists())
            saved = api.export_png(path, expected=api.revision)
            self.assertEqual(saved.status, Status.SUCCEEDED)
            self.assertEqual(path.read_bytes(), output.png)
            self.assertEqual(
                ui.work.images.frames["cloud"], QImage.fromData(path.read_bytes())
            )

    def test_global_membership_and_window_share_analysis(self):
        """在导入前加入专名，界面查看词典和分析结果，再从工作台移入停用词。"""
        with self.window() as ui:
            api = ui.work.api
            api.update_word_list(
                "旅行随笔", Membership.DICTIONARY, expected=api.version
            )
            ui.click("openSettings")
            ui.click("settingsSection1")
            self.assertEqual(ui.item("wordListRow0").property("text"), "旅行随笔")
            ui.click("backFromSettings")
            api.import_files([self.source])
            ui.ready()
            ui.click("analyzePosts")
            ui.ready()
            (term,) = api.terms("旅行随笔")
            self.assertEqual(
                (term.occurrences, term.membership), (1, Membership.DICTIONARY)
            )
            api.update_word_list("旅行随笔", Membership.STOPWORDS, expected=api.version)
            self.assertIn("词表", ui.work.state["staleReason"])
            self.assertTrue(ui.item("analyzePosts").isEnabled())
            self.assertFalse(ui.item("generateCloud").isEnabled())
            api.update_word_list("旅行随笔", Membership.NORMAL, expected=api.version)
            self.assertEqual(api.memberships("旅行随笔")["旅行随笔"], Membership.NORMAL)

    def test_batch_membership_commits_once(self):
        """多选词只执行一次保存，等待用户主动重算。"""
        with self.window() as ui:
            self.prepare_analysis(ui)
            api = ui.work.api
            rows = ui.work.termPage["rows"]
            words = [row["word"] for row in rows[:2]]
            ui.click("selectTerms")
            self.assertTrue(ui.item("stageStopwords").isVisible())
            self.assertTrue(ui.item("stageDictionary").isVisible())
            self.assertFalse(ui.item("stageDictionary").isEnabled())
            self.assertFalse(ui.item(f"editTerm-{words[0]}").isVisible())
            for word in words:
                ui.click(f"selectTerm-{word}")
            store = api.preferences.word_lists
            with (
                patch.object(store, "save", wraps=store.save) as save,
                patch.object(api, "analyze", wraps=api.analyze) as analyze,
            ):
                ui.click("stageDictionary")
                ui.ready()
                save.assert_called_once()
                analyze.assert_not_called()
            self.assertEqual(set(words), store.read().words.dictionary)
            self.assertIsNone(api.workspace.current_analysis)
            self.assertFalse(ui.item("generateCloud").isEnabled())

    def import_docx(self, ui, sentences):
        """准备指定句数的文档并从窗口导入。"""
        path = self.root / "日记.docx"
        body = "<w:p><w:r><w:t>和朋友去书店。</w:t></w:r></w:p>" * sentences
        with ZipFile(path, "w") as archive:
            archive.writestr(
                "word/document.xml",
                '<w:document xmlns:w="http://schemas.openxmlformats.org/'
                f'wordprocessingml/2006/main"><w:body>{body}</w:body></w:document>',
            )
        ui.file("importPosts", "postsFile", path.name)

    def analyze_docx_once(self, ui, sentences):
        """检查后台重试始终对应同一个前台分析任务。"""
        tasks = ui.work.api
        states = []

        def record():
            snapshot = tasks.snapshot()
            states.append((snapshot.task.id if snapshot.task else None, snapshot.error))

        disconnect = tasks.changed.connect(record)
        try:
            ui.click("analyzePosts")
            ui.ready()
        finally:
            disconnect()
        self.assertEqual(len({job for job, _ in states if job}), 1)
        self.assertFalse(any(error for _, error in states), states)
        self.assertEqual(
            ui.work.api.workspace.current_analysis.frequencies["朋友"], sentences
        )
        self.assertTrue(ui.item("generateCloud").isEnabled())

    def test_article_docx_retries_local_model_load_in_background(self):
        """模型首次分配失败后在后台重试。"""
        from wordkeep.engines.analysis import HanLPAnnotator

        attempts = 0

        def load():
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                raise MemoryError("bad allocation")
            return HanLPAnnotator()

        with (
            patch("wordkeep.engines.analysis.HanLPAnnotator", new=load),
            self.window() as ui,
        ):
            self.import_docx(ui, 3)
            with self.assertLogs("wordkeep.engines.analysis.runner", "WARNING") as logs:
                self.analyze_docx_once(ui, 3)
            self.assertEqual(attempts, 2)
            self.assertIn("stage=local_inference sentences=0/3", logs.output[0])
            self.assertIn("MemoryError: bad allocation", logs.output[0])

    def test_article_docx_recovers_from_worker_allocation_failure(self):
        """进程池启动失败后使用本地完整模型。"""
        with self.window() as ui:
            self.import_docx(ui, 65)
            backend = "wordkeep.engines.analysis.runner"
            # 仅模拟进程池启动失败，重试仍使用完整分词模型。
            with (
                patch(f"{backend}.worker_limit", return_value=2),
                patch(f"{backend}.available_memory", return_value=6 * 1024**3),
                patch(
                    f"{backend}.ProcessPoolExecutor",
                    side_effect=MemoryError("bad allocation"),
                ) as pool,
                self.assertLogs(backend, level="WARNING") as logs,
            ):
                self.analyze_docx_once(ui, 65)
            pool.assert_called_once()
            self.assertIn("stage=start_workers sentences=0/65", logs.output[0])
            self.assertIn("MemoryError: bad allocation", logs.output[0])
            ui.checkpoint("docx-recovered")
