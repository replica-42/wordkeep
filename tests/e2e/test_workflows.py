"""通过主窗口验证导入、分析、成图、分享和重启的完整流程。"""

import subprocess
import sys
from functools import partial
from multiprocessing import Pipe, active_children
from os import getpid
from unittest.mock import patch
from zipfile import ZipFile

import pytest
from PySide6.QtCore import QMimeData, QPointF, QSize, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QImage
from PySide6.QtTest import QTest

from tests.qt.scenario import WindowCase
from wordkeep.application import Reason, Status


def _hold_render(channel, *args, **kwargs):
    """报告进入排版的进程号，阻塞到取消终止进程或测试关闭管道。"""
    with channel:
        channel.send(getpid())
        channel.recv()


class Workflows(WindowCase):
    """通过主窗口验证导入、分析、成图、分享和重启的完整流程。"""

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
        self.assertFalse(ui.item("cloudPreviewHint").isVisible())
        ui.frame()
        canvas = ui.item("emptyCanvas")
        generate = ui.item("generateCloud")
        self.assertTrue(generate.isVisible() and generate.isEnabled())
        self.assertIs(generate.parentItem(), canvas)
        center = generate.mapToItem(canvas, generate.boundingRect().center())
        self.assertLess(
            (center - canvas.boundingRect().center()).manhattanLength(), 1.1
        )
        self.assertEqual(ui.work.termDetail["word"], "朋友")
        self.assertEqual(ui.item("readTerm").property("text"), "查看 8 篇原文")
        ui.checkpoint("analysis")

    def test_find_originals_and_navigate_matches(self):
        """从文件页查找正文，打开长文跳转，再回到原有查询和日期范围。"""
        note = self.root / "2026-03-05 远行.md"
        note.write_text(
            "途中经过一座小镇。\n" * 60 + "📚 <路标> A+B 在河边。\n再往前是 a+b。",
            encoding="utf-8",
        )
        with self.window() as ui:
            ui.resize(900, 660)
            ui.work.api.import_files([self.source, note], confirmed=True)
            ui.ready()
            ui.choose("analysisYear", "2026")
            revision = ui.work.api.revision
            ui.click("filesTab")
            QTest.keyClick(ui.window, Qt.Key_F, Qt.ControlModifier)
            field = ui.item("searchArticles")
            self.assertTrue(field.hasActiveFocus())
            ui.key("searchArticles", Qt.Key_A, "a+b")
            (row,) = ui.work.documents.page["rows"]
            self.assertIn("&lt;路标&gt;", row["excerpt"])
            self.assertIn(">A+B</span>", row["excerpt"])
            ui.checkpoint("matches")
            ui.click("openArticle0")
            body = ui.item("articleText")
            ui.wait(lambda: body.property("selectedText") == "A+B", "定位第一处")
            self.assertEqual(ui.item("articlePosition").property("text"), "1 / 2")
            ui.click("nextMatch")
            self.assertEqual(body.property("selectedText"), "a+b")
            ui.checkpoint("reader")
            ui.click("backFromReader")
            self.assertEqual(field.property("text"), "a+b")
            QTest.keyClick(ui.window, Qt.Key_F, Qt.ControlModifier)
            self.assertEqual(field.property("selectedText"), "a+b")
            ui.key("searchArticles", Qt.Key_unknown, "书店")
            self.assertEqual(len(ui.work.documents.page["rows"]), 2)
            self.assertEqual(ui.work.api.revision, revision)

    @pytest.mark.integration
    @pytest.mark.usefixtures("model_home")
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

            def start_render():
                parent, child = Pipe()
                self.enterContext(parent)
                with (
                    child,
                    patch(
                        "wordkeep.application.cloud.runner.generate_wordcloud",
                        partial(_hold_render, child),
                    ),
                ):
                    operation = api.generate_cloud(force=True)
                    ui.wait(parent.poll, "等待子进程开始排版")
                    pid = parent.recv()
                (worker,) = (p for p in active_children() if p.pid == pid)
                return operation, worker

            task, worker = start_render()
            ui.click("cancelJob")
            ui.ready()
            ui.wait(lambda: not worker.is_alive(), "取消后回收进程")
            self.assertNotEqual(worker.exitcode, 0)
            self.assertEqual(task.status, Status.CANCELLED)
            self.assertEqual(api.revision, revision)
            self.assertIs(api.workspace.output, previous)
            self.assertTrue(ui.item("exportCloud").isEnabled())
            self.assertIsNot(self.generate(ui), previous)

            escaping, worker = start_render()
            QTest.keyClick(ui.window, Qt.Key_Escape)
            ui.wait(lambda: escaping.done, "Esc 取消工作台发起的生成")
            ui.wait(lambda: not worker.is_alive(), "Esc 取消后回收进程")
            self.assertEqual(escaping.status, Status.CANCELLED)

            closing_task, closing_worker = start_render()
            ui.window.close()
            ui.wait(lambda: closing_task.done, "关闭窗口时取消生成")
            ui.wait(lambda: not closing_worker.is_alive(), "关窗后回收进程")
            self.assertNotEqual(closing_worker.exitcode, 0)
            self.assertEqual(closing_task.status, Status.CANCELLED)

    @pytest.mark.integration
    @pytest.mark.usefixtures("model_home")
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
            ui.wait(
                lambda: ui.item("articleDateExplanation").isVisible(), "打开日期说明"
            )
            ui.key("closeDateHelp", Qt.Key_Escape)
            ui.wait(
                lambda: not ui.item("articleDateExplanation").isVisible(),
                "关闭日期说明",
            )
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
            self.assertEqual(ui.item("analyzePosts").property("text"), "补充分析 2 篇")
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

    @pytest.mark.integration
    @pytest.mark.usefixtures("model_home")
    def test_recolor_scale_and_export(self):
        """换色保留位置，修改倍率后生成新图再导出。"""
        with self.window() as ui:
            self.analyze(ui)
            before = self.generate(ui)
            self.assertEqual(ui.item("generateCloud").property("text"), "换个布局")
            self.assertTrue(ui.item("exportCloud").property("primary"))
            self.assertTrue(ui.item("generateCloud").isVisible())
            self.assertIsNot(
                ui.item("generateCloud").parentItem(), ui.item("emptyCanvas")
            )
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
            self.assertEqual(ui.item("exportScale").property("to"), 4)
            ui.click("exportScale")
            ui.key("exportScale", Qt.Key_Up)
            self.assertFalse(ui.item("exportCloud").isEnabled())
            self.assertEqual(ui.work.api.snapshot().layout.scale, 1.5)
            self.assertFalse(ui.work.studio.cloud["image"])
            self.assertIs(ui.item("generateCloud").parentItem(), ui.item("emptyCanvas"))
            ui.checkpoint("stale")
            ui.key("exportScale", Qt.Key_Down)
            self.assertFalse(ui.item("exportCloud").isEnabled())
            ui.key("exportScale", Qt.Key_Up)
            generated = self.generate(ui, "scaled")
            png = ui.file("exportCloud", "cloudSaveFile", "词云.png")
            self.assertEqual(png.read_bytes(), generated.png)
            self.assertEqual(QImage(str(png)).size(), QSize(2880, 1620))

    @pytest.mark.integration
    @pytest.mark.usefixtures("model_home")
    def test_generate_button_follows_available_canvas(self):
        """画布放不下按钮时，保留排版区的生成入口。调整尺寸只移动同一按钮。"""
        with self.window() as ui:
            ui.resize(900, 660)
            self.analyze(ui)
            button = ui.item("generateCloud")
            canvas = ui.item("emptyCanvas")
            ui.work.studio.setCloud("width", 100)
            ui.frame()
            self.assertTrue(button.isVisible() and button.isEnabled())
            self.assertIsNot(button.parentItem(), canvas)
            self.assertLess(canvas.width(), button.width())
            ui.work.studio.setCloud("width", 1920)
            ui.frame()
            self.assertIs(button.parentItem(), canvas)
            self.assertIsNone(ui.work.api.workspace.output)

    @pytest.mark.integration
    @pytest.mark.usefixtures("model_home")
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
            self.assertIsNot(
                ui.item("generateCloud").parentItem(), ui.item("emptyCanvas")
            )
            self.assertIn("用我的", ui.item("generateCloud").property("text"))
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

    @pytest.mark.integration
    @pytest.mark.usefixtures("model_home")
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

    @pytest.mark.integration
    @pytest.mark.usefixtures("model_home")
    def test_review_filter_read_and_share(self):
        """在回顾中切换月份、查看原文并核对分享卡。"""
        with self.window() as ui:
            self.load_posts(ui)
            ui.click("annualTab")
            ui.ready()
            self.assertIn("原文", ui.item("sourcesTab").property("text"))
            story = ui.item("annualStory")
            title = ui.item("annualTitle")
            split = ui.item("workspaceSplit")
            ui.resize(1440, 1000)
            # 固定窗口尺寸，只改变右栏的可用行宽。
            for left, heading, body, line in [
                (split.width(), 32, 18, 28),
                (0, 40, 22, 34),
            ]:
                split.resizeFirst(left)
                ui.frame()
                self.assertEqual(title.property("font").pixelSize(), heading)
                self.assertEqual(story.property("font").pixelSize(), body)
                self.assertEqual(story.property("lineHeight"), line)
                self.assertEqual(story.property("font").family(), ui.work.readingFamily)
            split.reset()
            ui.frame()
            self.assertNotIn("时段", ui.item("reviewPeriodHint").property("text"))
            ui.click("reviewDay-2026-03-02")
            ui.ready()
            self.assertEqual(ui.work.state["selectionKey"], "2026-03-02")
            self.assertEqual(ui.work.api.snapshot().scope_count, 1)
            ui.click("reviewDay-2026-03-02")
            ui.ready()
            self.assertEqual(ui.work.api.snapshot().scope_count, 8)
            ui.click("filesTab")
            ui.click("reviewMonth-3")
            ui.ready()
            self.assertEqual(ui.work.state["detailIndex"], 1)
            self.assertEqual(ui.item("analyzePosts").property("text"), "已分析")
            self.assertEqual(ui.work.api.terms("朋友")[0].document_count, 4)
            self.assertEqual(
                ui.item("activeFilter").property("text"), "2026 年 3 月 · 4 篇原文"
            )
            ui.checkpoint("march")
            ui.click("reviewMonth-3")
            ui.ready()
            self.assertFalse(ui.item("analyzePosts").isEnabled())
            self.assertEqual(ui.work.api.terms("朋友")[0].document_count, 8)
            ui.scroll_to_keywords()
            ui.click("reviewKeyword-朋友")
            self.assertEqual(ui.item("readingWord").property("text"), "朋友")
            self.assertEqual(ui.work.documents.state["countText"], "8 次 · 8 条记录")
            self.assertEqual(ui.item("backFromReader").property("text"), "返回年度回顾")
            ui.checkpoint("keyword")
            ui.click("openShareCard")
            default = ui.work.images.frames["share"]
            ui.click("includeShareTerm")
            before_quote = ui.work.images.frames["share"]
            ui.click("includeShareQuote")
            self.assertIn("朋友", ui.item("shareOriginal").property("text"))
            self.assertTrue(ui.item("includeShareDate").property("checked"))
            self.assertEqual(
                ui.item("includeShareDate").property("text"), "显示原文日期"
            )
            with_quote = ui.work.images.frames["share"]
            self.assertNotEqual(with_quote, before_quote)
            self.assertTrue(ui.item("shareTheme-window").property("checked"))
            ui.resize(900, 660)
            ui.click("shareSubject")
            ui.key("shareSubject", Qt.Key_unknown, "小岚")
            original = ui.work.images.frames["share"]
            self.assertNotEqual(original, with_quote)
            ui.checkpoint("card")
            ui.key("shareSubject", Qt.Key_unknown, "很长的称呼" * 4)
            self.assertIn("称呼太长", ui.work.card.share["error"])
            self.assertFalse(ui.item("saveShareCard").isEnabled())
            ui.item("shareSubject").selectAll()
            ui.key("shareSubject", Qt.Key_unknown, "小岚")
            self.assertEqual(ui.work.images.frames["share"], original)
            ui.click("zoomShare")
            ui.click("shareTheme-city")
            self.assertTrue(ui.item("zoomShare").property("checked"))
            self.assertTrue(ui.item("shareTheme-city").property("checked"))
            self.assertFalse(ui.item("shareTheme-window").property("checked"))
            ui.click("zoomShare")
            ui.checkpoint("city-compact")
            ui.click("shareTheme-window")
            self.assertEqual(ui.work.images.frames["share"], original)
            ui.click("shareTheme-cafe")
            expected = ui.work.images.frames["share"]
            self.assertNotEqual(expected, original)
            png = ui.file("saveShareCard", "shareSaveFile", "回顾.png")
            image = QImage(str(png))
            self.assertEqual(image.size(), QSize(900, 1350))
            self.assertEqual(image.convertToFormat(expected.format()), expected)
            ui.click("openShareCard")
            self.assertEqual(ui.item("shareSubject").property("text"), "")
            self.assertEqual(ui.work.images.frames["share"], default)
            self.assertTrue(ui.item("shareTheme-window").property("checked"))
            self.assertFalse(ui.item("includeShareQuote").property("checked"))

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
