"""Exercise the Qt Quick entry point and its Python bridge without model files."""

import os
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from unittest import TestCase

from PySide6.QtCore import QCoreApplication, QEvent, QObject, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine, QQmlEngine, QQmlExpression
from PySide6.QtQuickControls2 import QQuickStyle

import wordkeep_qt
from wordkeep_qt.controller import Workbench
from wordkeep_qt.settings import Preferences


class QmlTest(TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        os.environ.setdefault("QT_QUICK_BACKEND", "software")
        cls.app = QGuiApplication.instance() or QGuiApplication([])
        QQuickStyle.setStyle("Fusion")

    @contextmanager
    def open_window(self, preferences: Preferences):
        workbench = Workbench(preferences)
        engine = QQmlApplicationEngine()
        engine.addImageProvider("wordkeep", workbench.images)
        engine.setInitialProperties({"controller": workbench})
        qml = Path(wordkeep_qt.__file__).with_name("qml")
        engine.load(QUrl.fromLocalFile(str(qml / "Main.qml")))
        self.assertTrue(engine.rootObjects())
        window = engine.rootObjects()[0]
        try:
            self.app.processEvents()
            yield workbench, window
        finally:
            window.close()
            workbench.shutdown()
            engine.deleteLater()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def test_workbench_and_settings(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            with self.open_window(Preferences(root / "profile")) as (workbench, window):
                self.assertIsNotNone(window.findChild(QObject, "importPosts"))
                post_file = root / "posts.jsonl"
                post_file.write_text(
                    '{"id":"1","created_at":"2020-01-01","text":"上海图书馆"}\n',
                    encoding="utf-8",
                )
                workbench.openPosts(QUrl.fromLocalFile(str(post_file)))
                deadline = monotonic() + 5
                while workbench.job and monotonic() < deadline:
                    self.app.processEvents()
                    sleep(0.01)
                self.assertIsNone(workbench.job)
                self.assertEqual(workbench.postPage["rows"][0]["text"], "上海图书馆")

                workbench.openSettings(1, "上海图书馆")
                self.assertEqual(workbench.settings.state["count"], 1)
                self.assertTrue(workbench.settings.state["dirty"])
                self.assertFalse(workbench.requestClose())
                self.assertTrue(workbench.settings.state["pending"])
                workbench.settings.keepEditing()
                workbench.settings.save()
                self.assertEqual(
                    workbench.preferences.dictionary.read_text(
                        encoding="utf-8"
                    ).strip(),
                    "上海图书馆",
                )

    def test_shared_layout_and_legacy_qt_layout(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            preferences = Preferences(root / "shared")
            preferences.set_analysis(1024, 7, dictionary="", stopwords="")
            preferences.set_split("workspace", 0.53)
            with self.open_window(preferences) as (workbench, window):
                split = window.findChild(QObject, "workspaceSplit")
                context = QQmlEngine.contextForObject(split)
                size, _ = QQmlExpression(context, split, "itemAt(0).width").evaluate()
                self.assertAlmostEqual(
                    size / split.property("available"), 0.53, places=2
                )
                legacy, _ = QQmlExpression(context, split, "saveState()").evaluate()

                workbench.openSettings(0, "")
                self.app.processEvents()
                self.assertEqual(
                    window.findChild(QObject, "analysisBatch").property("value"), 1024
                )
                workbench.settings.resetLayout()
                self.assertEqual(preferences.split_layout("workspace"), {})

            preview_profile = Preferences(root / "Wordkeep Qt")
            preview_profile.settings.setValue("quick/splits/workspace", legacy)
            preview_profile.settings.sync()
            preferences = Preferences(root / "Wordkeep", preview_profile.profile)
            with self.open_window(preferences):
                self.assertAlmostEqual(
                    preferences.split_layout("workspace")["ratio"], 0.53, places=2
                )
