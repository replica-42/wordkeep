"""通过主窗口驱动真实推理、阅读和图片导出。"""

import json
import shutil
import subprocess
import sys
from functools import partial
from multiprocessing import active_children
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZipFile

import pytest
from PySide6.QtCore import QMimeData, QPointF, QSize, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QImage, QTextDocumentFragment
from PySide6.QtTest import QTest

from tests.e2e.ui import ARTIFACTS, application, launch
from wordkeep.application import Reason, Status
from wordkeep.application.sources import read_records
from wordkeep.domain.wordlists import Membership
from wordkeep.infrastructure.storage import cached_system_fonts, font_catalog_path

POSTS = (
    ("2025-01-01", "去年冬天，朋友寄来了明信片。"),
    ("2026-03-01", "和朋友去书店买了一本旅行随笔。"),
    ("2026-03-02", "傍晚和朋友在海边散步。"),
    ("2026-03-03", "朋友推荐了这部电影。"),
    ("2026-03-04", "我和朋友在公园拍照。"),
    ("2026-04-01", "和朋友到海边看日落。"),
    ("2026-04-02", "周末约朋友去书店喝咖啡。"),
    ("2026-04-03", "电影散场以后，和朋友聊起了旅行。"),
    ("2026-04-04", "清晨和朋友去公园跑步。"),
)


def _hold_render(ready, *args, **kwargs):
    """通知窗口测试子进程已经进入计算，随后等待它被终止。"""
    ready.touch()
    Event().wait(30)
    raise TimeoutError("未能终止词云进程")


@pytest.mark.integration
class Workflows(TestCase):
    """使用真实模型与临时目录复跑完整窗口流程。"""

    cache = ARTIFACTS.parent / "e2e-cache"

    @classmethod
    def setUpClass(cls):
        """创建共享的应用与字体目录缓存。"""
        cls.app = application()
        cached_system_fonts(cls.cache)

    def setUp(self):
        """为每条流程创建独立配置与测试记录。"""
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        # 只共享字体扫描结果，每个场景独立创建用户目录。
        catalog = font_catalog_path(self.root / "profile")
        catalog.parent.mkdir(parents=True)
        shutil.copyfile(font_catalog_path(self.cache), catalog)
        self.source = self.root / "随笔.jsonl"
        self.source.write_text(
            "".join(
                json.dumps({"create_at": day, "content": text}, ensure_ascii=False)
                + "\n"
                for day, text in POSTS
            ),
            encoding="utf-8",
        )

    def window(self):
        """打开本次测试的工作台。"""
        return launch(self.app, self.root, self._testMethodName)

    def load_posts(self, ui):
        """导入跨年记录并检查首页与年度入口。"""
        self.assertFalse(ui.item("annualTab").isVisible())
        self.assertTrue(ui.item("emptyCanvas").isVisible())
        self.assertFalse(ui.item("cloudPreviewHint").isVisible())
        self.assertFalse(ui.item("cloudZoom").isVisible())
        ui.file("importPosts", "postsFile", self.source.name)
        self.assertEqual(ui.work.state["totalPosts"], str(len(POSTS)))
        self.assertTrue(ui.item("annualTab").isVisible())
        self.assertEqual(ui.item("reviewYear").property("currentText"), "2026")
        self.assertTrue(ui.item("emptyCanvas").isVisible())
        self.assertEqual(
            ui.item("cloudPreviewHint").property("text"), "分析后可生成词云"
        )
        ui.checkpoint("import")

    def analyze(self, ui):
        """通过年份控件选择记录并执行分析。"""
        self.load_posts(ui)
        ui.choose("analysisYear", "2026")
        self.assertEqual(ui.item("analyzePosts").property("text"), "分析 8 篇")
        ui.click("analyzePosts")
        ui.ready()
        self.assertEqual(ui.item("analyzePosts").property("text"), "已分析")
        self.assertFalse(ui.item("analyzePosts").isEnabled())
        self.assertTrue(ui.item("emptyCanvas").isVisible())
        self.assertEqual(ui.item("cloudPreviewHint").property("text"), "尚未生成词云")
        self.assertEqual(ui.work.termDetail["word"], "朋友")
        self.assertEqual(ui.item("readTerm").property("text"), "查看 8 篇原文")
        ui.checkpoint("analysis")

    def generate(self, ui, checkpoint="generated"):
        """点击生成并返回对应成图。"""
        ui.click("generateCloud")
        ui.ready()
        self.assertTrue(ui.item("cloudZoom").isVisible())
        self.assertTrue(ui.item("exportCloud").isEnabled())
        self.assertTrue(ui.work.api.workspace.output.rendered_words)
        ui.checkpoint(checkpoint)
        return ui.work.api.workspace.output

    def test_cancel_and_close_terminate_render_process(self):
        """在子进程计算期间取消或关窗，核对进程退出、旧图保留和再次生成。"""
        with self.window() as ui:
            api = ui.work.api
            api.import_files([self.source])
            ui.ready()
            api.analyze()
            ui.ready()
            previous = self.generate(ui)
            revision = api.revision

            def start_render(name):
                ready = self.root / name
                existing = set(active_children())
                with patch(
                    "wordkeep.application.cloud.runner.generate_wordcloud",
                    partial(_hold_render, ready),
                ):
                    operation = api.generate_cloud(force=True)
                    ui.wait(ready.exists, "等待子进程开始排版")
                (worker,) = set(active_children()) - existing
                return operation, worker

            task, worker = start_render("cancel")
            ui.click("cancelJob")
            ui.ready()
            ui.wait(lambda: not worker.is_alive(), "取消后回收进程")
            self.assertNotEqual(worker.exitcode, 0)
            self.assertEqual(task.status, Status.CANCELLED)
            self.assertEqual(api.revision, revision)
            self.assertIs(api.workspace.output, previous)
            self.assertTrue(ui.item("exportCloud").isEnabled())
            self.assertIsNot(self.generate(ui), previous)

            escaping, worker = start_render("escape")
            QTest.keyClick(ui.window, Qt.Key_Escape)
            ui.wait(lambda: escaping.done, "Esc 取消工作台发起的生成")
            ui.wait(lambda: not worker.is_alive(), "Esc 取消后回收进程")
            self.assertEqual(escaping.status, Status.CANCELLED)

            closing_task, closing_worker = start_render("close")
            ui.window.close()
            ui.wait(lambda: closing_task.done, "关闭窗口时取消生成")
            ui.wait(lambda: not closing_worker.is_alive(), "关窗后回收进程")
            self.assertNotEqual(closing_worker.exitcode, 0)
            self.assertEqual(closing_task.status, Status.CANCELLED)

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

    def test_preview_and_copy_import_prompt(self):
        """验证整理指令预览、复制及不同窗口宽度的入口。"""
        guide = Path(__file__).resolve().parents[2] / "docs/usage/LLM_USAGE.md"
        expected = (
            guide.read_text(encoding="utf-8").split("```text\n")[1].split("\n```")[0]
        )
        with self.window() as ui:
            ui.window.resize(1180, 780)
            QTest.qWait(50)
            self.assertTrue(ui.item("importPosts").isEnabled())
            self.assertFalse(ui.item("importFormats").isVisible())
            ui.checkpoint("home")
            # 隔离系统剪贴板并核对复制内容。
            with patch("wordkeep.qt.viewmodels.controller.QGuiApplication") as gui:
                write = gui.clipboard.return_value.setText
                ui.click("previewImportPrompt")
                write.assert_not_called()
                self.assertFalse(ui.item("articleDateExplanation").isVisible())
                self.assertIn(
                    "先确定素材范围", ui.item("importPromptBody").property("text")
                )
                ui.checkpoint("preview")
                ui.click("copyImportPrompt")
                write.assert_called_once_with(expected)
                lines = [line for line in expected.splitlines() if line.startswith("{")]
                sample = self.root / "posts.jsonl"
                sample.write_text("\n".join(lines), encoding="utf-8")
                dated, undated, timed = read_records(sample)
                self.assertIsNone(dated.require_time().clock)
                self.assertIsNone(undated.timestamp)
                self.assertEqual(timed.require_time().raw, "2026-04-06T18:30:00+08:00")
                self.assertIn("\n", timed.post.text)
                self.assertIn("已复制", ui.item("promptCopyFeedback").property("text"))
                ui.checkpoint("copied")
                ui.click("closeImportPrompt")
            ui.window.resize(900, 660)
            QTest.qWait(50)
            ui.checkpoint("compact")
            ui.click("toggleImportFormats")
            formats = ui.item("importFormats")
            self.assertTrue(formats.isVisible())
            for suffix in ("TXT", "MD", "DOC", "DOCX", "JSONL", "NDJSON"):
                self.assertIn(suffix, formats.property("text"))
            ui.checkpoint("formats")
            ui.click("previewImportPrompt")
            self.assertEqual(ui.item("promptCopyFeedback").property("text"), "")
            ui.checkpoint("compact-preview")
            QTest.keyClick(ui.window, Qt.Key_Escape)
            ui.wait(lambda: not ui.item("importPromptBody").isVisible(), "关闭指令预览")
            self.assertTrue(formats.isVisible())
            ui.click("toggleImportFormats")
            self.assertFalse(formats.isVisible())
            self.load_posts(ui)
            self.assertFalse(ui.item("previewImportPrompt").isVisible())
            self.assertFalse(ui.item("articleDateHelp").isVisible())
            ui.click("blogImportPrompt")
            self.assertTrue(ui.item("importPromptBody").isVisible())
            self.assertFalse(ui.item("articleDateExplanation").isVisible())
            ui.click("closeImportPrompt")
            self.assertTrue(ui.item("annualTab").isVisible())

    def import_text(self, ui, text):
        """通过文件选择器读取文章并手动分析。"""
        path = self.root / "春天.txt"
        path.write_text(text, encoding="utf-8")
        ui.file("importPosts", "postsFile", path.name)
        ui.click("analyzePosts")
        ui.ready()

    def test_article_date_help_preserves_original_and_result(self):
        """查看日期说明后保持原文与成图。"""
        with self.window() as ui:
            ui.window.resize(900, 660)
            text = "2026-03-02 朋友约我去书店。\n2026-04-07 和朋友在书店喝咖啡。"
            self.import_text(ui, text)
            cloud = self.generate(ui)
            result = ui.work.api.workspace.current_analysis
            ui.click("sourcesTab")
            ui.checkpoint("source")
            with patch("wordkeep.qt.viewmodels.controller.QGuiApplication") as gui:
                copy = gui.clipboard.return_value.setText
                ui.click("articleDateHelp")
                copy.assert_not_called()
                self.assertTrue(ui.item("articleDateExplanation").isVisible())
                ui.checkpoint("dates")
                ui.click("copyImportPrompt")
                copy.assert_called_once_with(ui.work.importPrompt()["text"])
                ui.click("closeImportPrompt")
            self.assertTrue(ui.item("articleText").isVisible())
            self.assertEqual(ui.work.documents.document["plain"], text)
            self.assertIs(ui.work.api.workspace.current_analysis, result)
            self.assertIs(ui.work.api.workspace.output, cloud)
            self.assertTrue(ui.item("exportCloud").isEnabled())
            self.assertFalse(ui.item("annualTab").isVisible())

    def test_import_analyze_and_read(self):
        """从记录导入一直读到命中原文。"""
        with self.window() as ui:
            self.analyze(ui)
            ui.click("readTerm")
            self.assertEqual(ui.item("readingWord").property("text"), "朋友")
            self.assertEqual(
                [
                    QTextDocumentFragment.fromHtml(row["excerpt"]).toPlainText()
                    for row in ui.work.documents.page["rows"]
                ],
                [text for _, text in reversed(POSTS[1:])],
            )
            ui.checkpoint("reader")
            ui.click("backFromReader")
            self.assertTrue(ui.item("readTerm").isVisible())

    def test_article_append_and_read(self):
        """追加嵌套压缩包、跳过重复项并只读查看原文。"""
        archive = self.root / "江南手记.zip"
        with ZipFile(archive, "w") as z:
            z.writestr("杭州/三月/夜船.md", "# 夜船\n朋友一起去书店。")
            z.writestr("绍兴/桥边.txt", "路过书店，和朋友逛老街。")
            z.writestr("附件/重复.txt", "朋友在书店买书。朋友又去了书店。")
            z.writestr("附件/损坏.docx", b"broken")
        with self.window() as ui:
            self.import_text(ui, "朋友在书店买书。朋友又去了书店。")
            self.assertFalse(ui.item("annualTab").isVisible())
            self.assertFalse(ui.item("analysisYear").isVisible())
            self.assertEqual(ui.item("readTerm").property("text"), "在原文中查看")
            ui.click("readTerm")
            self.assertEqual(ui.item("articlePosition").property("text"), "1 / 2")
            ui.click("nextMatch")
            self.assertEqual(ui.item("articlePosition").property("text"), "2 / 2")
            ui.click("articleDateHelp")
            ui.wait(lambda: ui.item("importPromptBody").isVisible(), "打开预览")
            ui.key("importPromptBody", Qt.Key_Escape)
            ui.wait(lambda: not ui.item("importPromptBody").isVisible(), "关闭预览")
            self.assertTrue(ui.item("articlePosition").isVisible())
            self.assertEqual(ui.item("articlePosition").property("text"), "2 / 2")
            ui.click("backFromReader")
            self.generate(ui)
            mime = QMimeData()
            mime.setUrls([QUrl.fromLocalFile(str(archive))])
            args = (
                QPointF(160, 160),
                Qt.CopyAction,
                mime,
                Qt.LeftButton,
                Qt.NoModifier,
            )
            for event in (QDragEnterEvent(*args), QDropEvent(*args)):
                self.app.sendEvent(ui.window, event)
                self.assertTrue(event.isAccepted())
            ui.ready()
            self.assertEqual(ui.item("acceptImport").property("text"), "追加 2 篇")
            ui.checkpoint("append")
            self.assertEqual(ui.work.imports.preview["selected"], 2)
            self.assertTrue(
                any(
                    "重复" in row["note"] or "相同" in row["note"]
                    for row in ui.work.imports.candidates
                )
            )
            ui.click("toggleArticles")
            self.assertFalse(ui.item("acceptImport").isEnabled())
            ui.click("importRow0")
            ui.click("importRow1")
            ui.click("acceptImport")
            self.assertFalse(ui.item("exportCloud").isEnabled())
            self.assertFalse(ui.item("generateCloud").isEnabled())
            self.assertFalse(ui.work.studio.cloud["image"])
            self.assertEqual(ui.item("analyzePosts").property("text"), "分析 3 篇")
            self.assertTrue(ui.item("articleDateHelp").isVisible())
            ui.checkpoint("pending")

            ui.click("analyzePosts")
            ui.ready()
            terms = {t.text: t for t in ui.work.api.workspace.current_analysis.terms}
            self.assertEqual(terms["朋友"].occurrences, 4)
            self.assertEqual(terms["朋友"].document_count, 3)
            merged = self.generate(ui, "merged")
            png = ui.file("exportCloud", "cloudSaveFile", "文章词云.png")
            self.assertEqual(png.read_bytes(), merged.png)
            ui.click("readTerm")
            ui.checkpoint("matches")
            ui.click("openArticle1")
            self.assertIn("江南手记.zip", ui.work.documents.document["location"])
            ui.checkpoint("article")
            ui.click("backFromReader")
            ui.click("backFromReader")
            self.assertTrue(ui.item("readTerm").isVisible())
            ui.click("sourcesTab")
            ui.click("removeArticle1")
            self.assertEqual(len(ui.work.api.workspace.documents), 2)
            self.assertFalse(ui.item("exportCloud").isEnabled())

    def test_article_large_archive_selection(self):
        """在超过两千篇的清单中滚动选择最后一篇。"""
        archive = self.root / "随笔.zip"
        with ZipFile(archive, "w") as z:
            for i in range(2001):
                z.writestr(f"旅行/春天/{i:04d}.txt", f"第 {i} 篇随笔，朋友和我在书店。")
        with self.window() as ui:
            ui.checkpoint("welcome")
            ui.file("importPosts", "postsFile", archive.name)
            files = ui.item("articleFiles")
            self.assertEqual(files.property("count"), 2001)
            files.setProperty(
                "contentY", files.property("contentHeight") - files.height()
            )
            ui.wait(lambda: files.property("atYEnd"), "滚到最后一篇")
            ui.click("importRow2000")
            self.assertEqual(ui.work.imports.preview["selected"], 2000)
            self.assertTrue(files.property("atYEnd"))
            ui.click("toggleArticles")
            ui.click("toggleArticles")
            self.assertTrue(files.property("atYEnd"))
            ui.click("importRow2000")
            ui.click("acceptImport")
            self.assertEqual(ui.work.state["filename"], "2000.txt")
            self.assertEqual(ui.item("analyzePosts").property("text"), "分析全文")
            self.assertEqual(
                ui.work.documents.document["plain"], "第 2000 篇随笔，朋友和我在书店。"
            )
            self.assertFalse(ui.work.imports.batch)

    def test_article_empty_terms_settings_shortcut(self):
        """使用空结果提示进入设置并主动重算。"""
        with self.window() as ui:
            ui.window.resize(900, 660)
            shortcut = ui.item("emptyTermsSettings")
            self.assertFalse(shortcut.isVisible())
            self.import_text(ui, "周末坐火车去海边。午后逛了书店，傍晚在码头看日落。")
            self.assertTrue(shortcut.isVisible())
            self.assertFalse(ui.item("analyzePosts").isEnabled())
            hint = ui.item("emptyTerms").property("hint")
            self.assertIn("可能太短", hint)
            self.assertIn("至少出现 2 次", hint)
            self.assertIn("设置", hint)
            self.assertNotIn("400", hint)
            self.assertFalse(ui.item("generateCloud").isEnabled())
            ui.checkpoint("short")

            ui.click("emptyTermsSettings")
            ui.click("minimumOccurrences")
            ui.key("minimumOccurrences", Qt.Key_Down)
            ui.click("saveSettings")
            ui.click("backFromSettings")
            self.assertTrue(ui.work.state["stale"])
            self.assertFalse(ui.item("emptyTerms").isVisible())
            self.assertFalse(shortcut.isVisible())
            ui.click("analyzePosts")
            ui.ready()
            self.assertTrue(ui.item("generateCloud").isEnabled())
            ui.work.searchTerms("不存在的词语")
            self.assertEqual(ui.work.termPage["rows"], [])
            self.assertFalse(ui.item("emptyTerms").isVisible())
            self.assertFalse(shortcut.isVisible())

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

    def test_article_file_and_blog_switch(self):
        """在文章和带日期的记录之间确认切换来源。"""
        path = self.root / "春天.txt"
        path.write_text("周末和朋友出去散步。", encoding="utf-8")
        with self.window() as ui:
            ui.window.resize(900, 660)
            ui.file("importPosts", "postsFile", path.name)
            self.assertEqual(ui.item("analyzePosts").property("text"), "分析全文")
            self.assertFalse(ui.item("dateStart").isVisible())
            ui.click("analyzePosts")
            ui.ready()
            self.assertFalse(ui.work.state["hasTerms"])
            ui.click("importPosts")
            other = self.root / "书店.txt"
            other.write_text("我和朋友一起逛书店。", encoding="utf-8")
            ui.file("appendFile", "postsFile", other.name)
            ui.click("analyzePosts")
            ui.ready()
            self.assertEqual(ui.work.termDetail["word"], "朋友")
            self.assertEqual(ui.work.termDetail["docs"], 2)
            self.assertEqual(ui.work.termPage["rows"][0]["count"], "2")
            ui.checkpoint("narrow")
            ui.click("filesTab")
            ui.click("replaceMenu")
            ui.file("replaceFiles", "postsFile", self.source.name)
            ui.click("articlePromptCancel")
            self.assertEqual(ui.work.termDetail["docs"], 2)
            ui.click("filesTab")
            ui.click("replaceMenu")
            ui.file("replaceFiles", "postsFile", self.source.name)
            ui.click("articlePromptSave")
            self.assertTrue(ui.item("annualTab").isVisible())
            self.assertTrue(ui.item("dateStart").isVisible())
            self.assertEqual(ui.work.state["totalPosts"], str(len(POSTS)))
            ui.click("annualTab")
            ui.ready()
            ui.click("filesTab")
            ui.click("replaceMenu")
            ui.file("replaceFiles", "postsFile", path.name)
            ui.click("articlePromptSave")
            self.assertEqual(ui.work.state["resultIndex"], 0)
            self.assertFalse(ui.item("annualTab").isVisible())
            self.assertTrue(ui.item("articleText").isVisible())

    def test_recolor_scale_and_export(self):
        """换色保留位置，修改倍率后生成新图再导出。"""
        with self.window() as ui:
            self.analyze(ui)
            before = self.generate(ui)
            api = ui.work.api
            confirmed = api.version
            ui.choose("cloudPalette", "viridis")
            ui.ready()
            path = self.root / "换色.png"
            self.assertEqual(
                api.export_png(path, expected=confirmed).reason, Reason.REVISION_CHANGED
            )
            self.assertFalse(path.exists())
            after = api.workspace.output
            self.assertEqual(
                api.export_png(path, expected=api.version).status, Status.SUCCEEDED
            )
            self.assertEqual(path.read_bytes(), after.png)
            self.assertEqual(before.layout, after.layout)
            self.assertNotEqual(before.png, after.png)
            ui.checkpoint("recolored")
            ui.click("exportScale")
            ui.key("exportScale", Qt.Key_Up)
            self.assertFalse(ui.item("exportCloud").isEnabled())
            self.assertEqual(ui.work.api.snapshot().layout.scale, 1.5)
            self.assertFalse(ui.work.studio.cloud["image"])
            ui.checkpoint("stale")
            ui.key("exportScale", Qt.Key_Down)
            self.assertFalse(ui.item("exportCloud").isEnabled())
            ui.key("exportScale", Qt.Key_Up)
            generated = self.generate(ui, "scaled")
            png = ui.file("exportCloud", "cloudSaveFile", "词云.png")
            self.assertEqual(png.read_bytes(), generated.png)
            self.assertEqual(QImage(str(png)).size(), QSize(2880, 1620))

    def test_text_mask_and_glyph_zip(self):
        """手动预览并应用文字蒙版，检查按字裁切和透明度。"""
        with self.window() as ui:
            self.analyze(ui)
            ui.click("createTextMask")
            self.assertEqual(ui.item("textMaskText").property("text"), "拾言")
            ui.click("renderTextMask")
            ui.ready()
            self.assertTrue(ui.item("applyTextMask").isEnabled())
            ui.click("textMaskBold")
            self.assertFalse(ui.item("applyTextMask").isEnabled())
            self.assertIn("重新预览", ui.item("textMaskHint").property("text"))
            ui.click("renderTextMask")
            ui.ready()
            ui.checkpoint("shape")
            ui.click("applyTextMask")
            ui.ready()
            self.assertIn("内置样例词", ui.item("cloudPreviewTitle").property("text"))
            self.assertFalse(ui.item("exportGlyphZip").isEnabled())
            ui.checkpoint("sample")
            self.generate(ui)
            archive = ui.file("exportGlyphZip", "glyphZipSaveFile", "按字.zip")
            with ZipFile(archive) as pieces:
                self.assertEqual(pieces.namelist(), ["01-拾.png", "02-言.png"])
                for name in pieces.namelist():
                    image = QImage.fromData(pieces.read(name))
                    self.assertFalse(image.isNull())
                    self.assertTrue(image.hasAlphaChannel())
                    self.assertEqual(image.pixelColor(0, 0).alpha(), 0)

    def test_stopword_and_reanalysis(self):
        """保存停用词后由用户单独发起分析。"""
        original = self.source.read_bytes()
        with self.window() as ui:
            self.analyze(ui)
            self.generate(ui)
            self.assertFalse(ui.item("stageStopwords").isVisible())
            self.assertFalse(ui.item("stageDictionary").isVisible())
            self.assertTrue(ui.item("readTerm").isVisible())
            ui.click("editTerm-朋友")
            ui.click("termStopwords-朋友")
            ui.ready()
            self.assertEqual(
                ui.work.api.preferences.word_lists.read().stopwords.strip(), "朋友"
            )
            self.assertIsNone(ui.work.api.workspace.current_analysis)
            self.assertIsNone(ui.work.api.workspace.output)
            self.assertIn("词表", ui.work.state["staleReason"])
            self.assertTrue(ui.item("analyzePosts").isEnabled())
            ui.checkpoint("saved")
            ui.click("analyzePosts")
            ui.ready()
            self.assertNotIn("朋友", ui.work.api.workspace.current_analysis.frequencies)
            self.assertTrue(ui.work.api.workspace.current_analysis.terms)
            self.assertFalse(ui.work.studio.cloud["image"])
            self.assertFalse(ui.item("exportCloud").isEnabled())
            self.assertEqual(self.source.read_bytes(), original)
            ui.checkpoint("reanalyzed")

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
            self.analyze(ui)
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

    def test_review_keeps_tab_until_last_dated_document_is_removed(self):
        """追加和移除时更新日历并清空旧关键词，最后一个日期消失才退出回顾。"""
        diary = self.root / "日记.jsonl"
        diary.write_text(
            '{"created_at":"2026-03-02","text":"和朋友散步。"}\n'
            '{"created_at":"2026-03-01","text":"朋友推荐了电影。"}\n',
            encoding="utf-8",
        )
        note = self.root / "待办.ndjson"
        note.write_text('{"text":"明天去书店。"}\n', encoding="utf-8")
        with self.window() as ui:
            ui.file("importPosts", "postsFile", diary.name)
            ui.choose("analysisYear", "2026")
            ui.click("annualTab")
            ui.ready()
            self.assertTrue(ui.work.annual["attempted"])
            ui.click("removeArticle0")
            self.assertEqual(ui.work.state["resultIndex"], 1)
            self.assertFalse(ui.work.annual["attempted"])
            self.assertEqual(len(ui.work.api.workspace.timeline.review.records), 1)
            self.assertTrue(ui.work.dropPosts([QUrl.fromLocalFile(str(note))]))
            ui.ready()
            self.assertEqual(ui.work.state["resultIndex"], 1)
            self.assertEqual(ui.work.state["reviewYear"], "2026")
            self.assertEqual(
                ui.work.state["status"], "已追加 1 篇，其中 1 篇在当前范围外"
            )
            self.assertTrue(ui.item("annualExcluded").isVisible())
            ui.click("removeArticle0")
            self.assertEqual(ui.work.state["resultIndex"], 0)
            self.assertFalse(ui.item("annualTab").isVisible())
            self.assertEqual(ui.work.documents.document["plain"], "明天去书店。")

    def test_review_filter_read_and_share(self):
        """在回顾中切换月份、查看原文并核对分享卡。"""
        with self.window() as ui:
            self.load_posts(ui)
            ui.click("annualTab")
            ui.ready()
            self.assertIn("原文", ui.item("sourcesTab").property("text"))
            story = ui.item("annualStory")
            self.assertAlmostEqual(
                story.property("lineHeight") / story.property("font").pixelSize(),
                1.6,
                delta=0.04,
            )
            self.assertNotIn("时段", ui.item("reviewPeriodHint").property("text"))
            ui.click("filesTab")
            ui.click("reviewMonth-3")
            self.assertEqual(ui.work.state["detailIndex"], 1)
            self.assertEqual(ui.item("analyzePosts").property("text"), "分析 4 篇")
            self.assertEqual(
                ui.item("activeFilter").property("text"), "2026 年 3 月 · 4 篇原文"
            )
            ui.checkpoint("march")
            ui.click("reviewMonth-3")
            self.assertEqual(ui.item("analyzePosts").property("text"), "分析 8 篇")
            ui.scroll_to_keywords()
            ui.click("reviewKeyword-朋友")
            self.assertEqual(ui.item("readingWord").property("text"), "朋友")
            self.assertEqual(ui.work.documents.state["countText"], "8 次 · 8 条记录")
            self.assertEqual(ui.item("backFromReader").property("text"), "返回年度回顾")
            ui.checkpoint("keyword")
            ui.click("openShareCard")
            ui.click("includeShareTerm")
            before_quote = ui.work.images.frames["share"]
            ui.click("includeShareQuote")
            self.assertIn("朋友", ui.item("shareOriginal").property("text"))
            self.assertTrue(ui.item("includeShareDate").property("checked"))
            self.assertEqual(
                ui.item("includeShareDate").property("text"), "显示原文日期"
            )
            ui.checkpoint("card")
            expected = ui.work.images.frames["share"]
            self.assertNotEqual(expected, before_quote)
            png = ui.file("saveShareCard", "shareSaveFile", "回顾.png")
            image = QImage(str(png))
            self.assertEqual(image.size(), QSize(900, 1350))
            self.assertEqual(image.convertToFormat(expected.format()), expected)

    def test_about_and_licenses(self):
        """检查离开确认、支持链接与本地许可展示。"""
        with self.window() as ui:
            ui.click("openSettings")
            ui.click("minimumOccurrences")
            ui.key("minimumOccurrences", Qt.Key_Up)
            ui.click("settingsSection5")
            ui.click("wordPromptCancel")
            self.assertTrue(ui.work.settings.state["dirty"])
            ui.click("settingsSection5")
            ui.click("wordPromptOther")
            self.assertFalse(ui.item("saveSettings").isVisible())
            info = ui.work.settings.aboutInfo()
            version = ui.item("aboutVersion").property("text")
            self.assertIn(info["version"], version)
            self.assertIn(info["platform"], version)
            ui.checkpoint("about")

            ui.window.resize(900, 660)
            QTest.qWait(40)
            ui.checkpoint("compact")
            with patch("wordkeep.qt.viewmodels.settings.QDesktopServices") as desktop:
                desktop.openUrl.return_value = True
                for link in info["links"]:
                    ui.click("support-" + link["key"])
                    desktop.openUrl.assert_called_with(QUrl(link["url"]))

            ui.click("openLicenses")
            self.assertIn("MIT License", ui.item("licenseText").property("text"))
            ui.checkpoint("licenses")
            ui.click("licenseChoice")
            ui.key("licenseChoice", Qt.Key_Down)
            ui.key("licenseChoice", Qt.Key_Down)
            ui.key("licenseChoice", Qt.Key_Return)
            self.assertEqual(
                ui.item("licenseChoice").property("currentText"), "Qt for Python"
            )
            self.assertIn("PySide6", ui.item("licenseText").property("text"))
            ui.checkpoint("qt-license")
            ui.key("licenseChoice", Qt.Key_Down)
            self.assertIn(
                "GNU LESSER GENERAL PUBLIC LICENSE",
                ui.item("licenseText").property("text"),
            )
            ui.click("closeLicenses")
            ui.click("openLicenses")
            QTest.keyClick(ui.window, Qt.Key_Escape)
            ui.wait(lambda: not ui.item("licenseText").isVisible(), "关闭许可弹窗")
            self.assertTrue(ui.work.state["settings"])
            ui.click("backFromSettings")
            self.assertFalse(ui.work.state["settings"])

    def test_settings_survive_restart(self):
        """读取旧版配置与词表，修改分析设置后在新进程打开窗口。"""
        profile = self.root / "profile"
        (profile / "config.json").write_text(
            '{"analysis":{"min_occurrences":4,"batch_size":16},'
            '"runtime":{"log_level":"INFO"}}',
            encoding="utf-8",
        )
        lists = profile / "wordlists"
        lists.mkdir(exist_ok=True)
        (lists / "dict.txt").write_text("拾言\n", encoding="utf-8")
        (lists / "stopwords.txt").write_text("今天\n", encoding="utf-8")
        with self.window() as ui:
            ui.click("openSettings")
            self.assertEqual(ui.item("minimumOccurrences").property("value"), 4)
            self.assertEqual(ui.work.settings.state["draft"], {"minimum": 4})
            ui.click("minimumOccurrences")
            ui.key("minimumOccurrences", Qt.Key_Up)
            ui.click("saveSettings")
            self.assertFalse(ui.item("saveSettings").isEnabled())
            ui.checkpoint("saved")
            self.assertTrue(ui.window.close())
        subprocess.run(
            [
                sys.executable,
                "-m",
                "tests.e2e.verify_restart",
                str(self.root),
            ],
            check=True,
            timeout=120,
        )
