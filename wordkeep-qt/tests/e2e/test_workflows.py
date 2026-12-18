"""Whole-window journeys using the real inference runtime and the actual exporters."""

import json
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZipFile

from PySide6.QtCore import QMimeData, QPointF, QSize, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QImage
from PySide6.QtTest import QTest
from ui import ARTIFACTS, application, launch
from wordkeep_backend.core.font_catalog import cached_system_fonts, font_catalog_path

from wordkeep_qt.operations import Reason, Status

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


class Workflows(TestCase):
    cache = ARTIFACTS.parent / "e2e-cache"

    @classmethod
    def setUpClass(cls):
        cls.app = application()
        cached_system_fonts(cls.cache)

    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        # Only the system font scan is shared. Each case has its own profile.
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
        return launch(self.app, self.root, self._testMethodName)

    def load_posts(self, ui):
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
        self.load_posts(ui)
        ui.choose("analysisYear", "2026")
        self.assertEqual(ui.item("analyzePosts").property("text"), "分析 8 条")
        ui.click("analyzePosts")
        ui.ready()
        self.assertTrue(ui.item("emptyCanvas").isVisible())
        self.assertEqual(ui.item("cloudPreviewHint").property("text"), "尚未生成词云")
        self.assertEqual(ui.work.termDetail["word"], "朋友")
        self.assertEqual(ui.item("readTerm").property("text"), "查看 8 条原文")
        ui.checkpoint("analysis")

    def generate(self, ui, checkpoint="generated"):
        ui.click("generateCloud")
        ui.ready()
        self.assertTrue(ui.item("cloudZoom").isVisible())
        self.assertTrue(ui.item("exportCloud").isEnabled())
        self.assertTrue(ui.work.studio.output.rendered_words)
        ui.checkpoint(checkpoint)
        return ui.work.studio.output

    def test_python_commands_and_window_share_one_cloud(self):
        with self.window() as ui:
            api = ui.work.api
            api.import_files([self.source])
            ui.ready()
            api.set_period("month", "3")
            api.set_period("month", "3")
            self.assertEqual(ui.item("analyzePosts").property("text"), "分析 4 条")
            api.analyze()
            ui.ready()
            self.assertEqual(api.terms("朋友")[0].document_count, 4)
            self.assertEqual(ui.item("readTerm").property("text"), "查看 4 条原文")
            self.assertTrue(ui.item("generateCloud").isEnabled())
            api.generate_cloud()
            ui.ready()
            self.assertTrue(ui.item("exportCloud").isEnabled())
            preview = ui.item("cloudPreview")
            first = preview.property("source")
            api.set_layout("colormap", "viridis")
            ui.ready()
            self.assertNotEqual(preview.property("source"), first)
            revision = api.revision
            output = self.generate(ui, "manual-layout")
            path = self.root / "current.png"
            stale = api.export_png(path, expected=revision)
            self.assertEqual(stale.reason, Reason.REVISION_CHANGED)
            self.assertFalse(path.exists())
            saved = api.export_png(path, expected=api.revision)
            self.assertEqual(saved.status, Status.SUCCEEDED)
            self.assertEqual(path.read_bytes(), output.png)

    def test_preview_and_copy_import_prompt(self):
        guide = Path(__file__).resolve().parents[3] / "docs/usage/LLM_USAGE.md"
        expected = (
            guide.read_text(encoding="utf-8").split("```text\n")[1].split("\n```")[0]
        )
        with self.window() as ui:
            ui.window.resize(1180, 780)
            QTest.qWait(50)
            self.assertEqual(ui.item("pasteArticle").property("text"), "粘贴文字…")
            self.assertFalse(ui.item("importFormats").isVisible())
            ui.checkpoint("home")
            # Keep the user's clipboard intact when exercising a visible window.
            with patch("wordkeep_qt.controller.QGuiApplication") as gui:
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
            ui.click("sourceMenu")
            ui.click("blogImportPrompt")
            self.assertTrue(ui.item("importPromptBody").isVisible())
            self.assertFalse(ui.item("articleDateExplanation").isVisible())
            ui.click("closeImportPrompt")
            self.assertTrue(ui.item("annualTab").isVisible())

    def test_article_date_help_preserves_draft_and_result(self):
        with self.window() as ui:
            ui.window.resize(900, 660)
            text = "2026-03-02 朋友约我去书店。\n2026-04-07 和朋友在书店喝咖啡。"
            ui.click("pasteArticle")
            ui.item("articleTitle").setProperty("text", "春天")
            ui.item("articleBody").setProperty("text", text)
            ui.click("editorDateHelp")
            self.assertTrue(ui.item("articleDateExplanation").isVisible())
            QTest.keyClick(ui.window, Qt.Key_Escape)
            ui.wait(lambda: not ui.item("importPromptBody").isVisible(), "关闭预览")
            self.assertTrue(ui.item("articleBody").isVisible())
            self.assertEqual(ui.item("articleTitle").property("text"), "春天")
            self.assertEqual(ui.item("articleBody").property("text"), text)
            ui.click("saveArticle")
            ui.ready()
            cloud = self.generate(ui)
            result = ui.work.details.analysis
            ui.click("sourcesTab")
            ui.checkpoint("source")
            with patch("wordkeep_qt.controller.QGuiApplication") as gui:
                copy = gui.clipboard.return_value.setText
                ui.click("articleDateHelp")
                copy.assert_not_called()
                self.assertTrue(ui.item("articleDateExplanation").isVisible())
                ui.checkpoint("dates")
                ui.click("copyImportPrompt")
                copy.assert_called_once_with(ui.work.importPrompt()["text"])
                ui.click("closeImportPrompt")
            self.assertTrue(ui.item("articleText").isVisible())
            self.assertEqual(ui.work.articles.document["plain"], text)
            self.assertIs(ui.work.details.analysis, result)
            self.assertIs(ui.work.studio.output, cloud)
            self.assertTrue(ui.item("exportCloud").isEnabled())
            self.assertFalse(ui.item("annualTab").isVisible())

    def test_import_analyze_and_read(self):
        with self.window() as ui:
            self.analyze(ui)
            ui.click("readTerm")
            self.assertEqual(ui.item("readingWord").property("text"), "朋友")
            self.assertEqual(
                [row["text"] for row in ui.work.reader["page"]["rows"]],
                [text for _, text in reversed(POSTS[1:])],
            )
            ui.checkpoint("reader")
            ui.click("backFromReader")
            self.assertTrue(ui.item("readTerm").isVisible())

    def test_article_append_and_read(self):
        archive = self.root / "江南手记.zip"
        with ZipFile(archive, "w") as z:
            z.writestr("杭州/三月/夜船.md", "# 夜船\n朋友一起去书店。")
            z.writestr("绍兴/桥边.txt", "路过书店，和朋友逛老街。")
            z.writestr("附件/重复.txt", "朋友在书店买书。朋友又去了书店。")
            z.writestr("附件/损坏.docx", b"broken")
        with self.window() as ui:
            ui.click("pasteArticle")
            ui.item("articleTitle").setProperty("text", "在湖边")
            ui.item("articleBody").setProperty(
                "text", "朋友在书店买书。朋友又去了书店。"
            )
            ui.checkpoint("editor")
            ui.click("saveArticle")
            ui.ready()
            self.assertFalse(ui.item("annualTab").isVisible())
            self.assertFalse(ui.item("analysisYear").isVisible())
            self.assertEqual(ui.item("readTerm").property("text"), "在原文中查看")
            ui.click("readTerm")
            self.assertEqual(ui.item("articlePosition").property("text"), "1 / 2")
            ui.click("nextMatch")
            self.assertEqual(ui.item("articlePosition").property("text"), "2 / 2")
            ui.click("articleDateHelp")
            QTest.keyClick(ui.window, Qt.Key_Escape)
            ui.wait(lambda: not ui.item("importPromptBody").isVisible(), "关闭预览")
            self.assertTrue(ui.item("articlePosition").isVisible())
            self.assertEqual(ui.item("articlePosition").property("text"), "2 / 2")
            ui.click("articleBack")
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
            ui.click("toggleArticles")
            self.assertEqual(ui.work.articles.preview["selected"], 3)
            ui.click("toggleArticles")
            self.assertFalse(ui.item("acceptImport").isEnabled())
            ui.click("importRow0")
            ui.click("importRow1")
            ui.click("acceptImport")
            self.assertFalse(ui.item("exportCloud").isEnabled())
            self.assertFalse(ui.item("generateCloud").isEnabled())
            self.assertEqual(
                ui.item("cloudPreviewTitle").property("text"), "上次成图 · 1 篇"
            )
            self.assertEqual(ui.item("analyzePosts").property("text"), "分析 3 篇")
            self.assertTrue(ui.item("articleDateHelp").isVisible())
            ui.checkpoint("pending")
            ui.click("removeArticle1")
            ui.click("undoRemove")
            ui.click("analyzePosts")
            ui.ready()
            terms = {t.text: t for t in ui.work.details.analysis.terms}
            self.assertEqual(terms["朋友"].occurrences, 4)
            self.assertEqual(terms["朋友"].document_count, 3)
            merged = self.generate(ui, "merged")
            png = ui.file("exportCloud", "cloudSaveFile", "文章词云.png")
            self.assertEqual(png.read_bytes(), merged.png)
            ui.click("readTerm")
            ui.checkpoint("matches")
            ui.click("openArticle1")
            self.assertIn("江南手记.zip", ui.work.articles.document["location"])
            ui.checkpoint("article")
            ui.click("articleBack")
            ui.click("articleBack")
            self.assertTrue(ui.item("readTerm").isVisible())

    def test_article_large_archive_selection(self):
        archive = self.root / "随笔.zip"
        with ZipFile(archive, "w") as z:
            for i in range(2000):
                z.writestr(f"旅行/春天/{i:04d}.txt", f"第 {i} 篇随笔，朋友和我在书店。")
        with self.window() as ui:
            ui.checkpoint("welcome")
            ui.file("importPosts", "postsFile", archive.name)
            files = ui.item("articleFiles")
            self.assertEqual(files.property("count"), 2000)
            files.setProperty(
                "contentY", files.property("contentHeight") - files.height()
            )
            ui.wait(lambda: files.property("atYEnd"), "滚到最后一篇")
            ui.click("importRow1999")
            self.assertEqual(ui.work.articles.preview["selected"], 1999)
            self.assertTrue(files.property("atYEnd"))
            ui.click("toggleArticles")
            ui.click("toggleArticles")
            self.assertTrue(files.property("atYEnd"))
            ui.click("importRow1999")
            ui.click("acceptImport")
            self.assertEqual(ui.work.filename, "1999.txt")
            self.assertEqual(ui.item("analyzePosts").property("text"), "分析全文")
            self.assertEqual(
                ui.work.articles.document["plain"], "第 1999 篇随笔，朋友和我在书店。"
            )
            self.assertFalse(ui.work.articles.batch)

    def test_article_empty_terms_settings_shortcut(self):
        with self.window() as ui:
            ui.window.resize(900, 660)
            shortcut = ui.item("emptyTermsSettings")
            self.assertFalse(shortcut.isVisible())
            ui.click("pasteArticle")
            ui.item("articleBody").setProperty(
                "text", "周末坐火车去海边。午后逛了书店，傍晚在码头看日落。"
            )
            ui.click("saveArticle")
            ui.ready()
            self.assertTrue(shortcut.isVisible())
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
        tasks = ui.work.jobs
        states = []

        def record():
            states.append((id(tasks.job) if tasks.job else None, tasks.error))

        tasks.changed.connect(record)
        try:
            ui.click("analyzePosts")
            ui.ready()
        finally:
            tasks.changed.disconnect(record)
        self.assertEqual(len({job for job, _ in states if job}), 1)
        self.assertFalse(any(error for _, error in states), states)
        self.assertEqual(ui.work.details.analysis.frequencies["朋友"], sentences)
        self.assertTrue(ui.item("generateCloud").isEnabled())

    def test_article_docx_retries_local_model_load_in_background(self):
        from wordkeep_backend.core.hanlp_backend import HanLPAnnotator

        attempts = 0

        def load(config):
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                raise MemoryError("bad allocation")
            return HanLPAnnotator(config)

        with self.window() as ui:
            self.import_docx(ui, 3)
            with (
                patch("wordkeep_backend.core.hanlp_backend.HanLPAnnotator", new=load),
                self.assertLogs("wordkeep_backend.core.inference", "WARNING") as logs,
            ):
                self.analyze_docx_once(ui, 3)
            self.assertEqual(attempts, 2)
            self.assertIn("stage=local_inference sentences=0/3", logs.output[0])
            self.assertIn("Model initialization failed", logs.output[0])

    def test_article_docx_recovers_from_worker_allocation_failure(self):
        with self.window() as ui:
            self.import_docx(ui, 65)
            backend = "wordkeep_backend.core.inference"
            # Fail only pool startup. The fallback uses the full inference model.
            with (
                patch.object(ui.work.backend, "workers", 2),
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
            ui.click("appendPaste")
            ui.item("articleBody").setProperty("text", "我和朋友一起逛书店。")
            ui.click("saveArticle")
            ui.click("analyzePosts")
            ui.ready()
            self.assertEqual(ui.work.termDetail["word"], "朋友")
            self.assertEqual(ui.work.termDetail["docs"], 2)
            self.assertEqual(ui.work.termPage["rows"][0]["count"], "2")
            ui.checkpoint("narrow")
            self.assertTrue(ui.work.dropPosts([QUrl.fromLocalFile(str(self.source))]))
            ui.ready()
            ui.click("articlePromptCancel")
            self.assertEqual(ui.work.termDetail["docs"], 2)
            self.assertTrue(ui.work.dropPosts([QUrl.fromLocalFile(str(self.source))]))
            ui.ready()
            ui.click("articlePromptSave")
            self.assertTrue(ui.item("annualTab").isVisible())
            self.assertTrue(ui.item("dateStart").isVisible())
            self.assertEqual(ui.work.state["totalPosts"], str(len(POSTS)))
            ui.click("annualTab")
            ui.ready()
            self.assertTrue(ui.work.dropPosts([QUrl.fromLocalFile(str(path))]))
            ui.ready()
            ui.click("acceptImport")
            self.assertEqual(ui.work.state["resultIndex"], 0)
            self.assertFalse(ui.item("annualTab").isVisible())
            self.assertTrue(ui.item("articleText").isVisible())

    def test_recolor_scale_and_export(self):
        with self.window() as ui:
            self.analyze(ui)
            before = self.generate(ui)
            ui.choose("cloudPalette", "viridis")
            ui.ready()
            after = ui.work.studio.output
            self.assertEqual(before.layout, after.layout)
            self.assertNotEqual(before.png, after.png)
            ui.checkpoint("recolored")
            ui.click("exportScale")
            ui.key("exportScale", Qt.Key_Up)
            self.assertFalse(ui.item("exportCloud").isEnabled())
            self.assertIn("1.5 倍", ui.item("workStatus").property("text"))
            ui.checkpoint("stale")
            ui.key("exportScale", Qt.Key_Down)
            self.assertTrue(ui.item("exportCloud").isEnabled())
            self.assertEqual(ui.item("workStatus").property("text"), "")
            ui.key("exportScale", Qt.Key_Up)
            generated = self.generate(ui, "scaled")
            png = ui.file("exportCloud", "cloudSaveFile", "词云.png")
            self.assertEqual(png.read_bytes(), generated.png)
            self.assertEqual(QImage(str(png)).size(), QSize(2880, 1620))

    def test_text_mask_and_glyph_zip(self):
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
        original = self.source.read_bytes()
        with self.window() as ui:
            self.analyze(ui)
            self.generate(ui)
            ui.click("stageStopwords")
            self.assertEqual(
                ui.work.preferences.stopwords.read_text(encoding="utf-8"), ""
            )
            ui.click("reviewWordEdits")
            ui.checkpoint("pending")
            ui.click("commitWordEdits")
            ui.ready()
            self.assertEqual(
                ui.work.preferences.stopwords.read_text(encoding="utf-8").strip(),
                "朋友",
            )
            self.assertNotIn("朋友", ui.work.details.analysis.frequencies)
            self.assertTrue(ui.work.details.analysis.terms)
            self.assertIn("朋友", ui.item("workStatus").property("text"))
            self.assertTrue(ui.item("viewPrevious").isVisible())
            self.assertFalse(ui.item("exportCloud").isEnabled())
            self.assertEqual(self.source.read_bytes(), original)
            ui.checkpoint("reanalyzed")

    def test_review_filter_read_and_share(self):
        with self.window() as ui:
            self.load_posts(ui)
            ui.click("annualTab")
            ui.ready()
            self.assertIn("记录", ui.item("sourcesTab").property("text"))
            self.assertNotIn("时段", ui.item("reviewPeriodHint").property("text"))
            ui.click("reviewMonth-3")
            self.assertEqual(ui.item("analyzePosts").property("text"), "分析 4 条")
            self.assertEqual(
                ui.item("activeFilter").property("text"), "2026 年 3 月 · 4 条记录"
            )
            ui.checkpoint("march")
            ui.click("reviewMonth-3")
            self.assertEqual(ui.item("analyzePosts").property("text"), "分析 8 条")
            ui.scroll_to_keywords()
            ui.click("reviewKeyword-朋友")
            self.assertEqual(ui.item("readingWord").property("text"), "朋友")
            self.assertEqual(ui.work.reader["countText"], "8 次 · 8 条记录")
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
        with self.window() as ui:
            ui.click("openSettings")
            ui.click("minimumOccurrences")
            ui.key("minimumOccurrences", Qt.Key_Up)
            ui.click("settingsSection4")
            ui.click("wordPromptCancel")
            self.assertTrue(ui.work.settings.state["dirty"])
            ui.click("settingsSection4")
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
            with patch("wordkeep_qt.settings.QDesktopServices") as desktop:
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
            self.assertTrue(ui.work.in_settings)
            ui.click("backFromSettings")
            self.assertFalse(ui.work.in_settings)

    def test_settings_survive_restart(self):
        with self.window() as ui:
            ui.click("openSettings")
            ui.click("minimumOccurrences")
            ui.key("minimumOccurrences", Qt.Key_Up)
            ui.click("analysisBatch")
            ui.key("analysisBatch", Qt.Key_Down)
            ui.click("saveSettings")
            self.assertFalse(ui.item("saveSettings").isEnabled())
            ui.checkpoint("saved")
            self.assertTrue(ui.window.close())
        subprocess.run(
            [
                sys.executable,
                str(Path(__file__).with_name("verify_restart.py")),
                str(self.root),
            ],
            check=True,
            timeout=120,
        )
