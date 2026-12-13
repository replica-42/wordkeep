import json
import sys
import tomllib
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from PySide6.QtCore import QObject

from wordkeep_qt.about import app_version, import_prompt, license_files
from wordkeep_qt.settings import Preferences, SettingsSession, resource_root


class SettingsTest(TestCase):
    def test_bundled_import_prompt_keeps_source_text_and_escapes_preview(self) -> None:
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            guide = folder / "LLM_USAGE.md"
            text = '正文里的 <标签> 和 &\n\n格式\n{"content":"第一行\\n第二行"}'
            with patch("wordkeep_qt.about.__file__", str(folder / "about.py")):
                guide.write_text(f"前言\n```text\n{text}\n```\n说明", encoding="utf-8")
                prompt = import_prompt()
                self.assertEqual(prompt["text"], text)
                self.assertIn("&lt;标签&gt; 和 &amp;", prompt["preview"])
                self.assertIn("<b>格式</b>", prompt["preview"])
                for invalid in ("说明", "```text\n\n```", "```text\n正文"):
                    guide.write_text(invalid, encoding="utf-8")
                    with self.assertRaises(ValueError):
                        import_prompt()

    def test_about_reads_local_notices_without_opening_word_lists(self) -> None:
        with TemporaryDirectory() as directory:
            preferences = Preferences(Path(directory))
            parent = QObject()
            session = SettingsSession(preferences, parent)
            with patch.object(preferences.word_lists, "read") as read:
                session.open(4)
                read.assert_not_called()
            self.assertEqual(session.state["draft"], {})
            info = session.aboutInfo()
            project = Path(__file__).resolve().parents[1] / "pyproject.toml"
            with project.open("rb") as stream:
                self.assertEqual(
                    info["version"], tomllib.load(stream)["project"]["version"]
                )
            files = license_files(preferences.resources)
            for name in info["licenses"]:
                self.assertEqual(
                    session.licenseText(name),
                    files[name].read_text(encoding="utf-8").strip(),
                )
            self.assertFalse(session.openSupport("unknown"))

    def test_about_uses_the_packaged_version_and_notices(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            (root / "version.txt").write_text("1.2.3-rc.1", encoding="utf-8")
            with patch("wordkeep_qt.about.__file__", str(root / "about.py")):
                self.assertEqual(app_version(), "1.2.3-rc.1")
            for platform, executable, folder in (
                (
                    "darwin",
                    "Contents/MacOS/wordkeep-app",
                    "Contents/Resources/licenses",
                ),
                ("win32", "wordkeep-app.exe", "licenses"),
            ):
                with (
                    self.subTest(platform=platform),
                    patch.object(sys, "frozen", True, create=True),
                    patch.object(sys, "platform", platform),
                    patch.object(sys, "executable", str(root / executable)),
                ):
                    files = license_files(resource_root())
                    self.assertTrue(
                        all(
                            path.is_relative_to(root / folder)
                            for path in files.values()
                        )
                    )
                    self.assertIn(
                        root / folder / "Wordkeep-LICENSE.txt", files.values()
                    )
                    self.assertIn(root / folder / "qt/NOTICE.md", files.values())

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
