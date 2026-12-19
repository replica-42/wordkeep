"""验证导入的文档边界、格式差异、容量限制和取消行为。"""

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

from wordkeep.application.sources import read_batch
from wordkeep.domain.sources import Document, DocumentOrigin, ImportKind
from wordkeep.domain.workspace import Workspace
from wordkeep.infrastructure.imports import extract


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
    """用临时目录和内存压缩包模拟用户选择的多种文件。"""

    def setUp(self):
        """隔离每次导入的源文件和取消信号。"""
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.progress = []
        self.cancel = Event()

    def load(self, paths, current=()):
        """扫描候选项并记录进度。"""
        return read_batch(
            paths, current, self.cancel, lambda i, n: self.progress.append((i, n))
        )

    def test_mixed_folder_and_archive_preserve_document_boundaries(self):
        """目录和 ZIP 中的同名文档独立导入，跳过隐藏项和链接。"""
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
        items = batch.pick({0, 1, 2})
        self.assertEqual(items[0].post.text, "第一段\n第二段")
        self.assertEqual(items[1].post.text, "同名新内容")
        self.assertEqual(items[0].location, "日记/三月/下旬")
        self.assertEqual(items[1].location, "书信.zip/三月/下旬")
        self.assertEqual(items[2].post.text, "西湖\n表格\n第二格\n末尾\n下一行")
        self.assertEqual(len({a.post.id for a in items}), 3)
        self.assertEqual(self.progress[-1], (3, 3))
        self.assertEqual(set(self.root.iterdir()), {folder, other})

    def test_filename_dates_only_apply_to_the_individual_document(self):
        """按单篇文件名识别日期，忽略目录、压缩包、正文、修改时间及不完整日期。"""
        folder = self.root / "2025-08-08"
        folder.mkdir()
        for name in (
            "2024-02-29.txt",
            "2024-02.md",
            "2024-02-291.txt",
            "春2025-02-23.txt",
        ):
            (folder / name).write_text("2023-03-01 记录 " + name, encoding="utf-8")
        archive = self.root / "2025-06-01.zip"
        with ZipFile(archive, "w") as z:
            z.writestr("2025-06-02/无日期.txt", "2025-06-04 出发")
            z.writestr("日记/2026-05-03_夜游.DOCX", docx())
            z.writestr("2026-05-02随笔.MD", "# 清晨")
        batch = self.load([folder, archive])
        items = {doc.title: doc for doc in batch.pick(batch.selected)}
        self.assertEqual(len(items), 7)
        self.assertEqual(
            {name: doc.timestamp.raw for name, doc in items.items() if doc.timestamp},
            {
                "2024-02-29.txt": "2024-02-29",
                "2026-05-03_夜游.DOCX": "2026-05-03",
                "2026-05-02随笔.MD": "2026-05-02",
            },
        )
        self.assertTrue(
            all(not d.timestamp or d.timestamp.clock is None for d in items.values())
        )

    def test_legacy_markdown_header_without_date_keeps_filename_date(self):
        """旧文档的自由文本头部没有日期时，保留正文并读取文件名日期。"""
        path = self.root / "2026-03-01 札记.md"
        path.write_text("---\ntitle: 札记: 第一章\n---\n正文", encoding="utf-8")
        (item,) = self.load([path]).pick({0})
        self.assertEqual(item.post.text, "正文")
        self.assertEqual(item.require_time().raw, "2026-03-01")

    def test_markdown_header_date_wins_and_stays_out_of_body(self):
        """顶层日期优先，时区按原样保留，嵌套字段和正文中的日期不参与推断。"""
        archive = self.root / "笔记.zip"
        stamp = "2024-02-29T00:15:02+08:00"
        with ZipFile(archive, "w") as z:
            z.writestr(
                "2025-01-01 日记.md",
                f'\ufeff---\r\ntitle: 原标题\r\ndate: "{stamp}" # 当地时间\r\n'
                "...\r\n# 游记\r\n\r\n去书店",
            )
            z.writestr(
                "2026-03-01 日记.md",
                "---\ninfo:\n  date: 2026-12-12\n---\n正文日期 2026-04-04",
            )
            z.writestr("回忆.md", "---\ndate: 2024-02-29\n---\n夜读")
            z.writestr("新书.md", "# 读书\n\ndate: 2026-01-01")
        batch = self.load([archive])
        dated, nested, date_only, plain = batch.pick(batch.selected)
        self.assertEqual(dated.post.text, "游记\n去书店")
        self.assertEqual(dated.require_time().raw, stamp)
        self.assertEqual(dated.require_time().clock.isoformat(), "00:15:02")
        self.assertEqual(nested.require_time().raw, "2026-03-01")
        self.assertEqual(date_only.require_time().raw, "2024-02-29")
        self.assertIsNone(date_only.require_time().clock)
        self.assertIsNone(plain.timestamp)
        self.assertIn("date: 2026-01-01", plain.post.text)

    def test_invalid_dates_are_isolated_to_their_files(self):
        """无效元数据提示错误，保留清单中的其他可用项。"""
        paths = []
        for i, header in enumerate(
            (
                "date: 2025-02-29",
                "date: 2025-05",
                "date:",
                "date: null",
                "date: [2025-03-20]",
                "date: 2025-03-20\ndate: 2025-03-21",
                "date: 2025-03-20T13:15-27:00",
            )
        ):
            path = self.root / f"2026-01-01-{i}.md"
            path.write_text(f"---\n{header}\n---\n正文", encoding="utf-8")
            paths.append(path)
        invalid = self.root / "2025-02-29 散步.txt"
        invalid.write_text("散步", encoding="utf-8")
        valid = self.root / "普通文章.txt"
        valid.write_text("有效", encoding="utf-8")
        batch = self.load([*paths, invalid, valid])
        self.assertEqual(batch.selected, {len(paths) + 1})
        for row in batch.rows[:-2]:
            self.assertEqual(row.kind, ImportKind.ERROR)
            self.assertIn("date", row.detail)
        self.assertIn("2025-02-29", batch.rows[-2].detail)

    def test_markdown_visible_text(self):
        """只保留 Markdown 正文、表格和链接文字。"""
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

    @skipUnless(
        shutil.which("textutil"), "使用 macOS 的 textutil 生成二进制 Word 测试文档"
    )
    def test_binary_word_from_nested_zip(self):
        """读取 ZIP 子目录中的二进制 DOC 正文。"""
        source = self.root / "文档.txt"
        source.write_text("拾言与春天\n周末，我和朋友读书。", encoding="utf-8")
        raw = subprocess.check_output(
            ["textutil", "-convert", "doc", "-stdout", str(source)]
        )
        path = self.root / "文章.zip"
        with ZipFile(path, "w") as z:
            z.writestr("摘录/图书馆/2026-01-01 旅行.doc", raw)
        batch = self.load([path])
        article = batch.rows[0].documents[0]
        self.assertIn("周末，我和朋友读书。", article.post.text)
        self.assertEqual(article.require_time().display, "2026-01-01")

    def test_partial_errors_and_repeated_content(self):
        """相同正文只保留第一篇，单文件损坏时保留其他文章。"""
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
        self.assertEqual(batch.selected, {0})
        self.assertEqual(batch.rows[1].kind, ImportKind.DUPLICATE)
        self.assertIn("1.txt", batch.rows[1].detail)
        self.assertTrue(all(row.detail and not row.documents for row in batch.rows[1:]))
        self.assertIn("UTF-8", batch.rows[5].detail)
        self.assertIn("加密", batch.rows[6].detail)
        self.assertEqual(len(batch.pick(set(range(7)))), 1)
        self.assertEqual(len(self.load([path, path]).pick(set(range(14)))), 1)

    def test_existing_files_are_skipped_even_if_the_content_changed(self):
        """已在列表中的文件沿用导入时的正文，新增文件可以正常追加。"""
        paths = [self.root / "a.txt", self.root / "b.txt", self.root / "c.txt"]
        for path in paths:
            path.write_text(path.name, encoding="utf-8")
        current = self.load(paths[:2]).pick({0, 1})
        paths[0].write_text("新内容", encoding="utf-8")
        batch = self.load(paths, current)
        self.assertEqual(batch.selected, {2})
        for row in batch.rows[:2]:
            self.assertEqual(row.kind, ImportKind.EXISTING)
            self.assertFalse(row.documents)
        work = Workspace()
        work.replace_documents(current)
        work.append_documents(batch.pick({0, 1, 2}))
        merged = work.documents
        self.assertEqual([a.post.text for a in merged], ["a.txt", "b.txt", "c.txt"])

    def test_archive_members_have_independent_sources(self):
        """重新追加压缩包时只读新增成员，按完整成员路径区分同名文件。"""
        path = self.root / "日记.zip"
        with ZipFile(path, "w") as z:
            z.writestr("三月/日记.txt", "初春")
        current = self.load([path]).pick({0})
        with ZipFile(path, "w") as z:
            z.writestr("三月/日记.txt", b"\xff")
            z.writestr("四月/日记.txt", "春雨")
        batch = self.load([path], current)
        self.assertEqual(batch.rows[0].kind, ImportKind.EXISTING)
        self.assertEqual(batch.selected, {1})
        self.assertEqual(batch.pick(batch.selected)[0].post.text, "春雨")

    def test_relative_and_absolute_paths_share_one_source(self):
        """同一个文件换用绝对路径追加时仍视为已有文件。"""
        from contextlib import chdir

        path = self.root / "记录.txt"
        path.write_text("原文", encoding="utf-8")
        with chdir(self.root):
            current = self.load([Path(path.name)]).pick({0})
        path.write_text("外部修改", encoding="utf-8")
        (row,) = self.load([path], current).rows
        self.assertEqual(row.kind, ImportKind.EXISTING)
        self.assertFalse(row.documents)
        self.assertEqual(current[0].post.text, "原文")

    def test_large_document_and_many_files_share_one_collection(self):
        """一批超过两千篇且总字数超过八百万的文件仍可导入并追加。"""
        archive = self.root / "合集.zip"
        with ZipFile(archive, "w") as bundle:
            bundle.writestr("长文.txt", "a" * 8_000_001)
            for i in range(2000):
                bundle.writestr(f"笔记/{i}.txt", f"第 {i} 条")
        batch = self.load([archive])
        self.assertEqual(len(batch.selected), 2001)
        work = Workspace()
        work.replace_documents(batch.pick(batch.selected))
        items = work.documents
        longest = max(items, key=lambda item: len(item.post.text))
        self.assertIsInstance(longest, Document)
        self.assertIsNone(longest.timestamp)
        self.assertEqual(longest.origin, DocumentOrigin(archive.resolve(), "长文.txt"))
        self.assertEqual(len(longest.post.text), 8_000_001)
        extra = self.root / "补充.txt"
        extra.write_text("补充", encoding="utf-8")
        added = self.load([extra], items)
        work.append_documents(added.pick(added.selected))
        combined = work.documents
        self.assertEqual(len(combined), 2002)
        self.assertEqual(combined[-1].title, extra.name)

    def test_limits_and_cancellation_leave_input_intact(self):
        """超过容量限制或取消扫描时保留原文件。"""
        path = self.root / "a.txt"
        path.write_bytes(b"12345")
        with patch("wordkeep.infrastructure.imports.articles.MAX_BYTES", 4):
            self.assertIn("超过", self.load([path]).rows[0].detail)
        with patch("wordkeep.application.sources.imports.MAX_BATCH", 4):
            with self.assertRaisesRegex(ValueError, "分批"):
                self.load([path])
        self.cancel.set()
        with self.assertRaises(CancelledError):
            self.load([path])
        self.assertEqual(path.read_bytes(), b"12345")


def test_cancel_during_last_progress_callback(tmp_path):
    import pytest

    article = tmp_path / "hello.txt"
    article.write_bytes(b"test")
    cancel = Event()
    with pytest.raises(CancelledError):
        read_batch([article], (), cancel, lambda *_: cancel.set())
