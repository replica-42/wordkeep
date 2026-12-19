"""为 Qt 集成测试和端到端流程准备独立的桌面工作台。"""

import json
import shutil
from unittest import TestCase

import pytest

from tests.qt.ui import ARTIFACTS, launch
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


class WindowCase(TestCase):
    """每个场景独立创建配置、用户词表和文档，只共用字体扫描结果。"""

    @pytest.fixture(autouse=True)
    def bind_window(self, qtbot, qapp, tmp_path):
        """准备本次测试的应用、临时目录和跨年记录。"""
        self.app = qapp
        self.qtbot = qtbot
        self.root = tmp_path.resolve()
        cache = ARTIFACTS.parent / "e2e-cache"
        cached_system_fonts(cache)
        catalog = font_catalog_path(self.root / "profile")
        catalog.parent.mkdir(parents=True)
        shutil.copyfile(font_catalog_path(cache), catalog)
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
        return launch(self.qtbot, self.root, self._testMethodName)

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

    def generate(self, ui, checkpoint="generated"):
        """点击生成并返回对应成图。"""
        ui.click("generateCloud")
        ui.ready()
        self.assertTrue(ui.item("cloudZoom").isVisible())
        self.assertTrue(ui.item("exportCloud").isEnabled())
        self.assertTrue(ui.work.api.workspace.output.rendered_words)
        ui.checkpoint(checkpoint)
        return ui.work.api.workspace.output

    def import_text(self, ui, text):
        """通过文件选择器读取文章并手动分析。"""
        path = self.root / "春天.txt"
        path.write_text(text, encoding="utf-8")
        ui.file("importPosts", "postsFile", path.name)
        ui.click("analyzePosts")
        ui.ready()

    def prepare_analysis(self, ui):
        """直接构造已分析的工作台，供阅读和批量改词等独立检查使用。"""
        api = ui.work.api
        api.import_files([self.source])
        ui.ready()
        ui.work.setAnalysisYear("2026")
        api.analyze()
        ui.ready()
