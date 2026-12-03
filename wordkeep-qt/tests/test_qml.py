"""Exercise the Qt Quick entry point and its Python bridge without model files."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from unittest import TestCase

from PySide6.QtCore import QCoreApplication, QEvent, QObject, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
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

    def test_workbench_and_settings(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            workbench = Workbench(Preferences(root / "profile"))
            engine = QQmlApplicationEngine()
            engine.addImageProvider("wordkeep", workbench.images)
            engine.setInitialProperties({"controller": workbench})
            qml = Path(wordkeep_qt.__file__).with_name("qml")
            engine.load(QUrl.fromLocalFile(str(qml / "Main.qml")))
            self.assertTrue(engine.rootObjects())
            window = engine.rootObjects()[0]
            try:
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
            finally:
                window.close()
                workbench.shutdown()
                engine.deleteLater()
                QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
