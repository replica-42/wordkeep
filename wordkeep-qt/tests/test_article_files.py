"""Article extraction and import boundaries, without Qt or a model."""

import shutil
import stat
import subprocess
from concurrent.futures import CancelledError
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest import TestCase, skipUnless
from unittest.mock import patch
from zipfile import ZipFile, ZipInfo

from wordkeep_qt.article_files import extract, pasted, read_articles


def docx():
    data = BytesIO()
    with ZipFile(data, "w") as archive:
        archive.writestr("word/header1.xml", "页眉")
        archive.writestr(
            "word/document.xml",
            """
        <w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
          <w:body>
            <w:p><w:r><w:t>西</w:t></w:r><w:r><w:t>湖</w:t></w:r></w:p>
            <w:tbl><w:tr>
              <w:tc><w:p><w:r><w:t>表格</w:t></w:r></w:p></w:tc>
              <w:tc><w:p><w:r><w:t>第二格</w:t></w:r></w:p></w:tc>
            </w:tr></w:tbl>
            <w:p>
              <w:r><w:drawing><w:t>忽略</w:t></w:drawing></w:r>
              <w:hyperlink><w:r><w:t>末尾</w:t><w:br/><w:t>下一行</w:t></w:r></w:hyperlink>
            </w:p>
          </w:body>
        </w:document>""",
        )
    return data.getvalue()


class ArticleFilesTest(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.progress = []
        self.cancel = Event()

    def load(self, paths, current=()):
        return read_articles(
            paths, current, self.cancel, lambda i, n: self.progress.append((i, n))
        )

    def test_mixed_folder_and_archive_preserve_document_boundaries(self):
        folder = self.root / "日记"
        sub = folder / "三月" / "下旬"
        sub.mkdir(parents=True)
        (sub / "记录.TXT").write_bytes("\ufeff第一段\r\n第二段".encode())
        (sub / "~$草稿.docx").write_bytes(b"")
        (sub / ".临时.md").write_bytes(b"")
        (sub / "随笔.zip").write_bytes(b"")
        (folder / ".old").mkdir()
        (folder / ".old" / "旧.txt").write_bytes(b"")
        other = self.root / "书信.zip"
        with ZipFile(other, "w") as z:
            z.writestr("三月/下旬/记录.TXT", "同名新内容")
            z.writestr("五月/旅行.docx", docx())
            z.writestr("内嵌.zip", b"")
            z.writestr("博文.jsonl", '{"content":"标题"}')
            z.writestr("__MACOSX/资源.txt", "额外内容")
            link = ZipInfo("链接.txt")
            link.external_attr = (stat.S_IFLNK | 0o777) << 16
            z.writestr(link, "路径")
        batch = self.load([folder, other])
        self.assertEqual(len(batch.rows), 3)
        self.assertEqual(sum(batch.skipped.values()), 8)
        items = batch.merge((), {0, 1, 2})
        self.assertEqual(items[0].post.text, "第一段\n第二段")
        self.assertEqual(items[1].post.text, "同名新内容")
        self.assertEqual(items[0].location, "日记/三月/下旬")
        self.assertEqual(items[1].location, "书信.zip/三月/下旬")
        self.assertEqual(items[2].post.text, "西湖\n表格\n第二格\n末尾\n下一行")
        self.assertEqual(len({a.post.id for a in items}), 3)
        self.assertEqual(self.progress[-1], (3, 3))
        self.assertEqual(set(self.root.iterdir()), {folder, other})

    def test_markdown_visible_text(self):
        source = """---
title: 元数据
---
# 日记

> **朋友**和[同学](https://example.com)去散步。

- 看书
- 翻阅 \x60示例代码\x60 ![旧图](abc.jpg)

|地点|季节|
|---|---|
|西湖|夏天|

~~~python
print('旧稿')
~~~
"""
        text = extract(".md", source.encode())
        for visible in ("日记", "朋友和同学去散步。", "看书", "翻阅", "地点", "夏天"):
            self.assertIn(visible, text)
        for hidden in (
            "元数据",
            "https",
            "旧图",
            "jpg",
            "示例代码",
            "###",
            "旧稿",
            "**",
        ):
            self.assertNotIn(hidden, text)

    @skipUnless(shutil.which("textutil"), "macOS textutil creates a Word fixture")
    def test_binary_word_from_nested_zip(self):
        source = self.root / "文档.txt"
        source.write_text("拾言与春天\n周末，我和朋友读书。", encoding="utf-8")
        raw = subprocess.check_output(
            ["textutil", "-convert", "doc", "-stdout", str(source)]
        )
        path = self.root / "文章.zip"
        with ZipFile(path, "w") as z:
            z.writestr("摘录/图书馆/旅行.doc", raw)
        batch = self.load([path])
        self.assertIn("周末，我和朋友读书。", batch.rows[0].article.post.text)

    def test_partial_errors_and_repeated_content(self):
        path = self.root / "文章.zip"
        with ZipFile(path, "w") as z:
            z.writestr("1.txt", "正文\r\n")
            z.writestr("2.txt", "正文\n")
            z.writestr("3.md", "  ")
            z.writestr("4.doc", b"broken")
            z.writestr("5.docx", b"broken")
            z.writestr("6.txt", b"\xff")
            z.writestr(
                "7.docx", b"\xd0\xcf\x11\xe0" + "EncryptedPackage".encode("utf-16-le")
            )
        batch = self.load([path])
        self.assertFalse(batch.rows[0].note)
        self.assertIn("重复", batch.rows[1].note)
        self.assertTrue(all(row.note and not row.article for row in batch.rows[2:]))
        self.assertIn("UTF-8", batch.rows[5].note)
        self.assertIn("加密", batch.rows[6].note)
        self.assertEqual(len(batch.merge((), set(range(7)))), 2)
        self.assertEqual(len(self.load([path, path]).merge((), set(range(14)))), 2)

    def test_update_is_opt_in_stable_and_keeps_order(self):
        paths = [self.root / "a.txt", self.root / "b.txt"]
        for path in paths:
            path.write_text(path.name, encoding="utf-8")
        current = self.load(paths).merge((), {0, 1})
        paths[0].write_text("新内容", encoding="utf-8")
        batch = self.load(paths, current)
        self.assertTrue(batch.rows[0].update)
        self.assertIsNone(batch.rows[1].article)
        self.assertEqual(batch.merge(current, set()), current)
        updated = batch.merge(current, {0, 1})
        self.assertEqual(updated[0].post.id, current[0].post.id)
        self.assertEqual(updated[0].post.text, "新内容")
        self.assertIs(updated[1], current[1])

    def test_limits_and_cancellation_leave_input_intact(self):
        path = self.root / "a.txt"
        path.write_bytes(b"12345")
        with patch("wordkeep_qt.article_files.MAX_BYTES", 4):
            self.assertIn("超过", self.load([path]).rows[0].note)
        with patch("wordkeep_qt.article_files.MAX_FILES", 1):
            with self.assertRaisesRegex(ValueError, "文件"):
                self.load([path, path])
        with patch("wordkeep_qt.article_files.MAX_BATCH", 4):
            with self.assertRaisesRegex(ValueError, "分批"):
                self.load([path])
        with patch("wordkeep_qt.article_files.MAX_TEXT", 6):
            with self.assertRaisesRegex(ValueError, "工作区"):
                self.load([path]).merge((pasted("", "文章"),), {0})
        self.cancel.set()
        with self.assertRaises(CancelledError):
            self.load([path])
        self.assertEqual(path.read_bytes(), b"12345")
