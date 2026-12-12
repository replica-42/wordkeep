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

    def test_validate_before_changing_either_file(self):
        before = self.store.read()
        invalid = before.edited({"walk": STOPWORDS, "bad\x00word": "dictionary"})
        with self.assertRaises(ValueError):
            self.store.save(before, invalid)
        self.assertEqual(self.store.read(), before)
