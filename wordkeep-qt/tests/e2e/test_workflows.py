"""Whole-window journeys using the real inference runtime and the actual exporters."""

import json
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from zipfile import ZipFile

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QImage
from ui import ARTIFACTS, application, launch
from wordkeep_backend.core.font_catalog import cached_system_fonts, font_catalog_path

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
        ui.file("importPosts", "postsFile", self.source.name)
        self.assertEqual(ui.work.state["totalPosts"], str(len(POSTS)))
        self.assertTrue(ui.item("annualTab").isVisible())
        self.assertEqual(ui.item("reviewYear").property("currentText"), "2026")
        ui.checkpoint("import")

    def analyze(self, ui):
        self.load_posts(ui)
        ui.choose("analysisYear", "2026")
        self.assertEqual(ui.item("analyzePosts").property("text"), "分析 8 篇")
        ui.click("analyzePosts")
        ui.ready()
        self.assertTrue(ui.item("emptyCanvas").isVisible())
        self.assertEqual(ui.work.termDetail["word"], "朋友")
        self.assertEqual(ui.item("readTerm").property("text"), "查看 8 篇原文")
        ui.checkpoint("analysis")

    def generate(self, ui, checkpoint="generated"):
        ui.click("generateCloud")
        ui.ready()
        self.assertTrue(ui.item("exportCloud").isEnabled())
        self.assertTrue(ui.work.studio.output.rendered_words)
        ui.checkpoint(checkpoint)
        return ui.work.studio.output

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
            ui.click("reviewMonth-3")
            self.assertEqual(ui.item("analyzePosts").property("text"), "分析 4 篇")
            self.assertIn("3 月", ui.item("activeFilter").property("text"))
            ui.checkpoint("march")
            ui.click("reviewMonth-3")
            self.assertEqual(ui.item("analyzePosts").property("text"), "分析 8 篇")
            ui.scroll_to_keywords()
            ui.click("reviewKeyword-朋友")
            self.assertEqual(ui.item("readingWord").property("text"), "朋友")
            self.assertEqual(ui.item("backFromReader").property("text"), "返回年度回顾")
            ui.checkpoint("keyword")
            ui.click("openShareCard")
            ui.click("includeShareTerm")
            before_quote = ui.work.images.frames["share"]
            ui.click("includeShareQuote")
            self.assertIn("朋友", ui.item("shareOriginal").property("text"))
            self.assertTrue(ui.item("includeShareDate").property("checked"))
            ui.checkpoint("card")
            expected = ui.work.images.frames["share"]
            self.assertNotEqual(expected, before_quote)
            png = ui.file("saveShareCard", "shareSaveFile", "回顾.png")
            image = QImage(str(png))
            self.assertEqual(image.size(), QSize(900, 1350))
            self.assertEqual(image.convertToFormat(expected.format()), expected)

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
