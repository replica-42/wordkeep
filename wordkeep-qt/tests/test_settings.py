import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from wordkeep_qt.settings import Preferences


class SettingsTest(TestCase):
    def test_uses_managed_word_lists_and_ignores_old_paths(self) -> None:
        with TemporaryDirectory() as directory:
            base = Path(directory).resolve()
            profile = base / "Wordkeep"
            words = profile / "wordlists"
            words.mkdir(parents=True)
            dictionary = words / "dict.txt"
            dictionary.write_text("上海图书馆\n", encoding="utf-8")
            external = base / "其他停用词.txt"
            external.write_text("测试\n", encoding="utf-8")
            config_path = profile / "config.json"
            config = {
                "analysis": {
                    "hanlp_home": str(base / "external-model"),
                    "batch_size": 64,
                    "dictionary_path": str(base / "missing.txt"),
                    "stopwords_path": str(external),
                },
                "runtime": {"log_level": "INFO"},
            }
            config_path.write_text(json.dumps(config), encoding="utf-8")

            exe = base / "wordkeep-app/wordkeep-app.exe"
            with (
                patch.object(sys, "frozen", True, create=True),
                patch.object(sys, "executable", str(exe)),
            ):
                preferences = Preferences(profile)
            analysis = preferences.analysis()
            self.assertEqual(preferences.analysis_values(), {"batch": 64, "minimum": 2})
            self.assertEqual(analysis.batch_size, 64)
            self.assertEqual(analysis.dictionary_path, dictionary)
            self.assertEqual(analysis.stopwords_path, words / "stopwords.txt")
            self.assertEqual(analysis.stopwords_path.read_text(encoding="utf-8"), "")
            self.assertEqual(preferences.log_level(), "INFO")
            self.assertEqual(
                analysis.hanlp_home,
                exe.parent / "resources/wordkeep-backend/data/hanlp",
            )
            self.assertEqual(dictionary.read_text(encoding="utf-8"), "上海图书馆\n")

            preferences.set_analysis(80, 3)
            preferences.set_log_level("DEBUG")
            saved = json.loads(config_path.read_text(encoding="utf-8"))
            self.assertEqual(
                saved["analysis"]["hanlp_home"], config["analysis"]["hanlp_home"]
            )
            self.assertEqual(saved["analysis"]["batch_size"], 80)
            self.assertNotIn("dictionary_path", saved["analysis"])
            self.assertNotIn("stopwords_path", saved["analysis"])
            self.assertEqual(external.read_text(encoding="utf-8"), "测试\n")
            self.assertEqual(saved["runtime"]["log_level"], "DEBUG")
            self.assertEqual(Preferences(profile).analysis().min_occurrences, 3)

    def test_new_profile_stores_only_analysis_parameters(self) -> None:
        with TemporaryDirectory() as directory:
            preferences = Preferences(Path(directory))
            self.assertEqual(preferences.analysis().batch_size, 32)
            preferences.set_analysis(32, 2)
            saved = json.loads(preferences.config_path.read_text(encoding="utf-8"))
            self.assertEqual(
                saved["analysis"], {"batch_size": 32, "min_occurrences": 2}
            )
