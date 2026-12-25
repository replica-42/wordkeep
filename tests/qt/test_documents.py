"""检查文档导入、原文阅读和年度回顾的界面联动。"""

from itertools import pairwise
from unittest.mock import patch
from zipfile import ZipFile

import pytest
from PySide6.QtCore import QPointF, Qt, QUrl
from PySide6.QtGui import QTextCursor, QTextDocumentFragment
from PySide6.QtTest import QTest

from tests.qt.scenario import POSTS, WindowCase


class DocumentTests(WindowCase):
    """检查文档导入、原文阅读和年度回顾的界面联动。"""

    def test_search_document_fields_and_pages(self):
        """正文、标题、日期及来源共用一份有序结果，翻页和返回全文保留查询。"""
        archive = self.root / "行记.zip"
        with ZipFile(archive, "w") as z:
            z.writestr("旧城/街角.txt", "路过一家二手书店。")
            z.writestr("旧城/书店.txt", "店主送了一张明信片。")
            for index in range(51):
                z.writestr(f"海滨/{index:02}.txt", f"在灯塔下等第 {index} 班船。")
        with self.window() as ui:
            ui.work.api.import_files([self.source, archive], confirmed=True)
            ui.ready()
            docs = ui.work.documents
            docs.search(" 书店 ")
            rows = docs.page["rows"]
            self.assertEqual(len(rows), 4)
            self.assertEqual(sum(row["marked"] for row in rows), 3)
            title_hit = next(row for row in rows if row["title"] == "书店.txt")
            docs.read(title_hit["key"])
            self.assertEqual(docs.document["plain"], "店主送了一张明信片。")
            self.assertFalse(ui.item("articlePosition").isVisible())
            docs.back()
            for query, count in (("旧城", 2), ("行记.zip", 53), ("2026-03", 4)):
                docs.search(query)
                self.assertEqual(len(docs.page["rows"]), min(50, count))
                self.assertEqual(docs.page["label"], f"找到 {count} 篇原文")
            docs.search("灯塔")
            docs.turn(1)
            (last,) = docs.page["rows"]
            docs.read(last["key"])
            self.assertEqual(docs.document["positions"], [1])
            docs.back()
            self.assertEqual(docs.page["page"], 1)
            self.assertEqual(docs.page["query"], "灯塔")
            docs.search(".*")
            self.assertEqual(docs.page["rows"], [])
            docs.search("")
            self.assertEqual(docs.page["page"], 0)
            ui.work.setAnalysisYear("2026")
            docs.search("灯塔")
            self.assertEqual(docs.page["rows"], [])
            docs.search("朋友")
            self.assertEqual(len(docs.page["rows"]), 8)

    def test_find_in_single_article(self):
        """单篇全文直接查找，按原文位置跳转，清空后恢复原始文本。"""
        path = self.root / "航行.txt"
        text = "  一封信 & <海>。\n📚灯塔下的书店。\n第二座灯塔。"
        path.write_text(text, encoding="utf-8")
        with self.window() as ui:
            ui.resize(900, 660)
            ui.work.api.import_files([path], confirmed=True)
            ui.ready()
            QTest.keyClick(ui.window, Qt.Key_F, Qt.ControlModifier)
            self.assertTrue(ui.item("searchArticles").hasActiveFocus())
            ui.key("searchArticles", Qt.Key_unknown, "灯塔")
            body = ui.item("articleText")
            ui.wait(lambda: body.property("selectedText") == "灯塔", "全文选中灯塔")
            self.assertEqual(ui.item("articlePosition").property("text"), "1 / 2")
            ui.click("previousMatch")
            self.assertEqual(ui.item("articlePosition").property("text"), "2 / 2")
            self.assertEqual(body.property("selectedText"), "灯塔")
            ui.checkpoint("single")
            ui.work.documents.search("没有这个词")
            self.assertEqual(ui.item("articlePosition").property("text"), "未找到")
            self.assertEqual(body.property("text"), text)
            ui.work.documents.search("")
            self.assertFalse(ui.item("articlePosition").isVisible())
            self.assertEqual(body.property("text"), text)

    def test_reader_search_preserves_layout_and_clears_color(self):
        """直接操作查找框，核对软换行、空行、命中样式和清除后的整篇正文。"""
        path = self.root / "海边.txt"
        text = "  清晨，海边的书店开门了。" * 6 + "\n\n📚灯塔 & <海>。\n灯塔亮了。"
        path.write_text(text, encoding="utf-8")
        with self.window() as ui:
            ui.resize(900, 660)
            ui.work.api.import_files([path], confirmed=True)
            ui.ready()
            ui.frame()
            body = ui.item("articleText")
            quick_document = body.property("textDocument")
            document = quick_document.textDocument()

            def layout():
                """记录实际排版位置，覆盖首段软换行和段落间距。"""
                self.assertEqual(body.property("text"), text)
                return [
                    body.positionToRectangle(i).y()
                    for i in range(document.characterCount())
                ]

            original = layout()
            lines = sorted(set(original))
            self.assertGreater(len(lines), 4)
            for top, bottom in pairwise(lines):
                self.assertAlmostEqual(bottom - top, 25, delta=0.1)

            ui.click("searchArticles")
            ui.key("searchArticles", Qt.Key_unknown, "灯塔")
            ui.wait(lambda: body.property("selectedText") == "灯塔", "选中首处")
            self.assertEqual(layout(), original)
            cursor = QTextCursor(document)
            cursor.setPosition(body.property("selectionEnd"))
            self.assertEqual(cursor.charFormat().background().color().name(), "#dcebdd")
            ui.click("searchArticlesClear")
            ui.frame()
            self.assertEqual(layout(), original)
            self.assertEqual(document.availableUndoSteps(), 0)
            self.assertFalse(body.property("selectedText"))
            self.assertFalse(ui.item("articlePosition").isVisible())
            for i in range(1, document.characterCount()):
                cursor.setPosition(i)
                self.assertEqual(cursor.charFormat().background().style(), Qt.NoBrush)
                self.assertEqual(cursor.charFormat().foreground().style(), Qt.NoBrush)

    def test_reader_column_follows_split(self):
        """宽栏居中并限制为约四十个汉字，窄栏随分栏缩小，查找框始终铺满。"""
        path = self.root / "窗外.txt"
        path.write_text("看见远处的灯塔。" * 20, encoding="utf-8")
        with self.window() as ui:
            ui.work.api.import_files([path], confirmed=True)
            ui.ready()
            ui.resize(1440, 1000)
            split = ui.item("workspaceSplit")
            title = ui.item("articleTitle")
            source = ui.item("articleSource")
            body = ui.item("articleText")
            search = ui.item("searchArticles")
            for width in (970, 350):
                split.resizeFirst(width)
                ui.frame()
                left = body.property("leftPadding")
                measure = body.width() - left - body.property("rightPadding")
                self.assertEqual(measure, min(640, search.width() - 32))
                self.assertAlmostEqual(
                    body.mapToItem(search, QPointF(left, 0)).x(),
                    (search.width() - measure) / 2,
                    delta=1,
                )
                for label in (title, source):
                    self.assertEqual(label.mapToItem(body, QPointF()).x(), left)
                self.assertEqual(
                    body.mapToItem(source, QPointF()).y() - source.height(), 16
                )
                self.assertEqual(title.property("font").pixelSize(), 20)
                self.assertEqual(body.property("font").pixelSize(), 16)

    def test_agent_actions_and_import_help(self):
        """从首页复制安装指令、导出技能，窄窗口导入后仍可打开安装选项。"""
        with self.window() as ui:
            ui.resize(1180, 780)
            ui.wait(
                lambda: ui.item("workspaceSplit").width() <= ui.window.width(),
                "等待首页适应窗口宽度",
            )
            self.assertTrue(ui.item("importPosts").isEnabled())
            self.assertFalse(ui.item("importFormats").isVisible())
            ui.checkpoint("home")
            with patch("wordkeep.qt.viewmodels.agent.QGuiApplication") as gui:
                ui.click("home.copyInstallPrompt")
                prompt = gui.clipboard.return_value.setText.call_args.args[0]
                self.assertIn("wordkeep/SKILL.md", prompt)
                self.assertIn("get_state", prompt)
                self.assertIn("已复制安装指令", ui.item("workStatus").property("text"))
            ui.resize(900, 660)
            ui.click("toggleImportFormats")
            formats = ui.item("importFormats")
            self.assertTrue(formats.isVisible())
            for suffix in ("TXT", "MD", "DOC", "DOCX", "JSONL", "NDJSON"):
                self.assertIn(suffix, formats.property("text"))
            ui.checkpoint("formats")
            ui.click("toggleImportFormats")
            self.assertFalse(formats.isVisible())
            ui.click("home.exportAgentPackage")
            ui.checkpoint("compact-menu")
            path = ui.file(
                "home.exportStandaloneSkill", "home.agentPackageFile", "技能.zip"
            )
            with ZipFile(path) as package:
                self.assertEqual(package.namelist(), ["wordkeep/SKILL.md"])
            self.assertIn(path.name, ui.item("workStatus").property("text"))
            self.load_posts(ui)
            self.assertFalse(ui.item("home.copyInstallPrompt").isVisible())
            self.assertFalse(ui.item("articleDateHelp").isVisible())
            ui.click("openAgentSettings")
            self.assertTrue(ui.item("exportAgentPackage").isVisible())
            self.assertTrue(ui.item("copyInstallPrompt").isVisible())
            ui.click("backFromSettings")
            self.assertTrue(ui.item("annualTab").isVisible())

    @pytest.mark.integration
    @pytest.mark.usefixtures("model_home")
    def test_article_date_help_preserves_original_and_result(self):
        """查看日期说明后保持原文与成图。"""
        with self.window() as ui:
            ui.resize(900, 660)
            text = "2026-03-02 朋友约我去书店。\n2026-04-07 和朋友在书店喝咖啡。"
            self.import_text(ui, text)
            cloud = self.generate(ui)
            result = ui.work.api.workspace.current_analysis
            ui.click("sourcesTab")
            ui.checkpoint("source")
            ui.click("articleDateHelp")
            self.assertTrue(ui.item("articleDateExplanation").isVisible())
            ui.checkpoint("dates")
            ui.click("closeDateHelp")
            self.assertTrue(ui.item("articleText").isVisible())
            self.assertEqual(ui.work.documents.document["plain"], text)
            self.assertIs(ui.work.api.workspace.current_analysis, result)
            self.assertIs(ui.work.api.workspace.output, cloud)
            self.assertTrue(ui.item("exportCloud").isEnabled())
            self.assertFalse(ui.item("annualTab").isVisible())

    @pytest.mark.integration
    @pytest.mark.usefixtures("model_home")
    def test_read_term_excerpts(self):
        """检查命中原文的摘录内容、顺序和返回入口。"""
        with self.window() as ui:
            self.prepare_analysis(ui)
            ui.work.documents.search("书店")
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
            QTest.keyClick(ui.window, Qt.Key_F, Qt.ControlModifier)
            self.assertEqual(ui.item("searchArticles").property("text"), "书店")
            self.assertEqual(len(ui.work.documents.page["rows"]), 2)

    def test_article_large_archive_selection(self):
        """在超过两千篇的清单中滚动选择最后一篇。"""
        archive = self.root / "随笔.zip"
        with ZipFile(archive, "w") as z:
            for i in range(2001):
                z.writestr(f"旅行/春天/{i:04d}.txt", f"第 {i} 篇随笔，朋友和我在书店。")
        with self.window() as ui:
            ui.work.api.import_files([archive])
            ui.ready()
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

    @pytest.mark.integration
    @pytest.mark.usefixtures("model_home")
    def test_article_empty_terms_settings_shortcut(self):
        """使用空结果提示进入设置并主动重算。"""
        with self.window() as ui:
            ui.resize(900, 660)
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
            ui.ready()
            self.assertFalse(ui.work.state["stale"])
            self.assertFalse(ui.item("emptyTerms").isVisible())
            self.assertFalse(shortcut.isVisible())
            self.assertFalse(ui.item("analyzePosts").isEnabled())
            self.assertTrue(ui.item("generateCloud").isEnabled())
            ui.work.searchTerms("不存在的词语")
            self.assertEqual(ui.work.termPage["rows"], [])
            self.assertFalse(ui.item("emptyTerms").isVisible())
            self.assertFalse(shortcut.isVisible())

    @pytest.mark.integration
    @pytest.mark.usefixtures("model_home")
    def test_replace_articles_and_dated_records(self):
        """在文章和带日期的记录之间确认切换来源。"""
        path = self.root / "春天.txt"
        path.write_text("周末和朋友出去散步。", encoding="utf-8")
        with self.window() as ui:
            ui.resize(900, 660)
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

    @pytest.mark.integration
    @pytest.mark.usefixtures("model_home")
    def test_review_keeps_tab_until_last_dated_document_is_removed(self):
        """年度内移除会重置关键词，追加无日期文章保留结果，最后一个日期消失才退出。"""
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
            ui.ready()
            self.assertTrue(ui.work.annual["attempted"])
            self.assertEqual(len(ui.work.api.workspace.timeline.review.records), 1)
            self.assertEqual(ui.work.api.workspace.review_result.post_count, 1)
            self.assertFalse(ui.work.api.workspace.keywords)
            review = ui.work.api.workspace.review_result
            self.assertIsNotNone(review)
            self.assertTrue(ui.work.dropPosts([QUrl.fromLocalFile(str(note))]))
            ui.ready()
            self.assertIs(ui.work.api.workspace.review_result, review)
            self.assertTrue(ui.work.annual["attempted"])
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
