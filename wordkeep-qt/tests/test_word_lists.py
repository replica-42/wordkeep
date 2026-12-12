from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from PySide6.QtCore import QObject

from wordkeep_qt.settings import Preferences, SettingsSession
from wordkeep_qt.storage import atomic_write
from wordkeep_qt.word_lists import STOPWORDS, WordListChanged


class WordListTest(TestCase):
    def setUp(self) -> None:
        root = Path(self.enterContext(TemporaryDirectory()))
        self.prefs = Preferences(root)
        self.store = self.prefs.word_lists
        self.parent = QObject()
        self.session = SettingsSession(self.prefs, self.parent)

    def test_whole_list_save_needs_a_fresh_confirmation_after_each_change(self):
        session = self.session
        session.open(2, "散步")
        self.prefs.stopwords.write_text("电影\n", encoding="utf-8")
        session.save()
        self.assertEqual(session.prompt["accept"], "覆盖保存")
        session.resolvePrompt("cancel")
        self.assertTrue(session.state["dirty"])
        self.assertEqual(session.draft["text"], "散步\n")
        session.save()
        self.prefs.dictionary.write_text("北京\n", encoding="utf-8")
        session.resolvePrompt("save")
        self.assertTrue(session.prompt)
        self.assertEqual(self.store.read().words, ({"北京"}, {"电影"}))
        session.resolvePrompt("save")
        self.assertEqual(self.store.read().words, ({"北京"}, {"散步"}))
        self.assertFalse(session.state["dirty"])

    def test_reload_replaces_draft_only_on_explicit_choice(self):
        self.session.open(1, "散步")
        self.prefs.dictionary.write_text("北京\n", encoding="utf-8")
        self.session.save()
        self.session.resolvePrompt("reload")
        self.assertEqual(self.session.draft, {"text": "北京\n"})
        self.assertFalse(self.session.state["dirty"])

    def test_conflict_check_includes_order_and_formatting(self):
        self.prefs.dictionary.write_bytes(b"abc\r\n")
        before = self.store.read()
        self.prefs.dictionary.write_bytes(b"abc\n")
        with self.assertRaises(WordListChanged):
            self.store.save(before, before.edited({"walk": STOPWORDS}))
        self.assertEqual(self.prefs.stopwords.read_bytes(), b"")

    def test_failed_second_write_restores_first_file_byte_for_byte(self):
        original = b"\xef\xbb\xbfwalk\r\nrun\r\n"
        self.prefs.dictionary.write_bytes(original)
        before = self.store.read()
        after = before.edited({"walk": STOPWORDS})

        def write(path, value):
            if path == self.prefs.stopwords:
                raise OSError("写入失败")
            atomic_write(path, value)

        with (
            patch("wordkeep_qt.word_lists.atomic_write", write),
            self.assertRaises(OSError),
        ):
            self.store.save(before, after)
        self.assertEqual(self.prefs.dictionary.read_bytes(), original)
        self.assertEqual(self.prefs.stopwords.read_bytes(), b"")
        self.store.save(before, after)
        self.assertEqual(self.prefs.dictionary.read_bytes(), b"\xef\xbb\xbfrun\r\n")
        self.assertEqual(self.store.read().words, ({"run"}, {"walk"}))

    def test_staged_edits_preserve_unrelated_lines_and_already_applied_changes(self):
        self.prefs.dictionary.write_bytes(b"\xef\xbb\xbfwalk\r\nrun\nread")
        self.prefs.stopwords.write_bytes(b"  keep  \r\nrest\n")
        before = self.store.read()
        after = before.edited({"walk": STOPWORDS, "keep": STOPWORDS})
        self.store.save(before, after)
        self.assertEqual(self.prefs.dictionary.read_bytes(), b"\xef\xbb\xbfrun\nread")
        self.assertEqual(
            self.prefs.stopwords.read_bytes(), b"  keep  \r\nrest\nwalk\r\n"
        )
        self.assertEqual(after.edited({"walk": STOPWORDS}), after)

    def test_validate_before_changing_either_file(self):
        before = self.store.read()
        invalid = before.edited({"walk": STOPWORDS, "bad\x00word": "dictionary"})
        with self.assertRaises(ValueError):
            self.store.save(before, invalid)
        self.assertEqual(self.store.read(), before)

    def test_historical_duplicates_are_cleaned_only_after_confirmation(self):
        original = "公园\r\n书店\n".encode()
        self.prefs.dictionary.write_bytes(original)
        self.prefs.stopwords.write_text(" 书店 \n附近\n", encoding="utf-8")
        before = self.store.read()
        self.assertEqual(before.words, ({"公园", "书店"}, {"附近"}))
        self.session.open(2)
        self.assertEqual(self.session.draft["text"], "附近\n")
        self.session.save()
        self.assertIn("书店", self.session.prompt["message"])
        self.session.resolvePrompt("cancel")
        self.assertEqual(self.store.read(), before)
        self.session.open(1)
        self.session.save()
        self.session.resolvePrompt("save")
        self.assertFalse(self.store.read().duplicates)
        self.assertEqual(self.store.read().words, before.words)
        self.assertEqual(self.prefs.dictionary.read_bytes(), original)

    def test_editor_moves_words_in_either_direction_with_consent(self):
        self.prefs.dictionary.write_text("书店\n散步\n", encoding="utf-8")
        self.session.open(2, "书店")
        self.session.save()
        self.assertIn("移至停用词", self.session.prompt["message"])
        self.session.resolvePrompt("cancel")
        self.assertEqual(self.store.read().words, ({"书店", "散步"}, set()))
        self.session.save()
        self.session.resolvePrompt("save")
        self.assertEqual(self.store.read().words, ({"散步"}, {"书店"}))
        self.session.open(1, "书店")
        self.session.save()
        self.assertIn("移至个人词典", self.session.prompt["message"])
        self.session.resolvePrompt("save")
        self.assertEqual(self.store.read().words, ({"散步", "书店"}, set()))

    def test_disk_changes_while_confirming_a_move_must_be_reviewed_again(self):
        self.prefs.dictionary.write_text("书店\n", encoding="utf-8")
        self.session.open(2, "书店")
        self.session.save()
        self.prefs.dictionary.write_text("书店\n新的词\n", encoding="utf-8")
        self.session.resolvePrompt("save")
        self.assertEqual(self.session.prompt["accept"], "覆盖保存")
        self.session.resolvePrompt("save")
        self.assertEqual(self.session.prompt["accept"], "确认移动并保存")
        self.session.resolvePrompt("save")
        self.assertEqual(self.store.read().words, ({"新的词"}, {"书店"}))
