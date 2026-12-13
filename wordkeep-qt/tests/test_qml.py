"""Exercise the Qt Quick entry point and its Python bridge without model files."""

import os
import sys
from contextlib import contextmanager
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic, sleep
from unittest import TestCase, skipUnless
from unittest.mock import patch
from zipfile import ZipFile

from PySide6.QtCore import QCoreApplication, QEvent, QObject, Qt, QTimer, QUrl
from PySide6.QtGui import QGuiApplication, QImage, QKeyEvent, QTextDocumentFragment
from PySide6.QtQml import QQmlApplicationEngine, QQmlEngine, QQmlExpression
from PySide6.QtQuick import QQuickItem
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QSignalSpy, QTest
from wordkeep_backend import AnalysisResult, Term, WordCloudResult
from wordkeep_backend.core.workspace import WorkspaceStore

import wordkeep_qt
from wordkeep_qt.controller import Workbench
from wordkeep_qt.desktop import Desktop
from wordkeep_qt.settings import Preferences


class QmlTest(TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        os.environ.setdefault("QT_QUICK_BACKEND", "software")
        cls.app = QGuiApplication.instance() or QGuiApplication([])
        QQuickStyle.setStyle("Fusion")

    @contextmanager
    def open_window(self, preferences: Preferences, *, can_uninstall: bool = False):
        workbench = Workbench(preferences, can_uninstall=can_uninstall)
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

    def finish_job(self, workbench: Workbench) -> None:
        deadline = monotonic() + 5
        while workbench.job and monotonic() < deadline:
            self.app.processEvents()
            sleep(0.01)
        self.assertIsNone(workbench.job)
        self.assertFalse(workbench.error)

    def finish_mask_preview(self, workbench: Workbench) -> str:
        deadline = monotonic() + 5
        while workbench.studio._mask_preview_job and monotonic() < deadline:
            self.app.processEvents()
            sleep(0.01)
        self.assertIsNone(workbench.studio._mask_preview_job)
        return workbench.studio.cloud["maskPreview"]

    def test_annual_tab_requires_successfully_imported_posts(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            with self.open_window(Preferences(root / "profile")) as (work, window):
                tab = window.findChild(QObject, "annualTab")
                self.assertFalse(tab.property("visible"))
                self.assertFalse(tab.property("enabled"))
                work.setResultTab(1)
                self.assertEqual(work.state["resultIndex"], 0)
                path = root / "posts.jsonl"
                path.write_text(
                    '{"id":1,"created_at":"2026-03-04","text":"春天来了"}\n',
                    encoding="utf-8",
                )
                work.openPosts(QUrl.fromLocalFile(str(path)))
                self.finish_job(work)
                self.assertFalse(work.state["analyzed"])
                self.assertTrue(tab.property("visible"))
                self.assertTrue(tab.property("enabled"))
                work.setDates("2025-01-01", "2025-12-31")
                self.assertTrue(tab.property("visible"))

    def test_import_formats_and_prompt_fit_narrow_sidebar(self) -> None:
        with TemporaryDirectory() as directory:
            preferences = Preferences(Path(directory) / "profile")
            preferences.set_split("workspace", 0.3)
            with self.open_window(preferences) as (work, window):
                window.resize(window.minimumSize())
                work.jobs.report_error("请选择本地文件或文件夹。")
                self.click_button(window, "toggleImportFormats")
                split = window.findChild(QQuickItem, "workspaceSplit")
                bounds = split.mapRectToScene(split.boundingRect())
                for name in ("importFormats", "previewImportPrompt"):
                    item = window.findChild(QQuickItem, name)
                    self.assertTrue(item.isVisible())
                    self.assertTrue(
                        bounds.contains(item.mapRectToScene(item.boundingRect()))
                    )
                self.click_button(window, "previewImportPrompt")
                self.assertTrue(
                    window.findChild(QQuickItem, "importPromptBody").isVisible()
                )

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

                finish = Event()

                def analyze(_config, posts, _cancelled, *, on_progress, word_lists):
                    on_progress(32, 80)
                    self.assertTrue(finish.wait(5))
                    return AnalysisResult((), len(posts), 80)

                with patch.object(workbench.backend, "analyze", analyze):
                    progress = window.findChild(QObject, "workProgress")
                    workbench.analyze()
                    try:
                        deadline = monotonic() + 5
                        while (
                            progress.property("indeterminate")
                            and monotonic() < deadline
                        ):
                            self.app.processEvents()
                            sleep(0.01)
                        self.assertAlmostEqual(progress.property("value"), 0.4)
                        self.assertIn("32 / 80 句 · 40%", workbench.state["status"])
                    finally:
                        finish.set()
                    deadline = monotonic() + 5
                    while workbench.job and monotonic() < deadline:
                        self.app.processEvents()
                        sleep(0.01)
                    self.assertIsNone(workbench.job)
                    self.assertFalse(progress.property("visible"))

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

    def click_button(self, window, name: str) -> None:
        QTest.qWait(35)
        button = window.findChild(QQuickItem, name)
        self.assertTrue(button.isVisible() and button.isEnabled(), name)
        position = button.mapToScene(button.boundingRect().center()).toPoint()
        QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, position)
        QTest.qWait(35)

    def test_word_actions_and_prompt_on_entering_settings(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            prefs = Preferences(root / "profile")
            prefs.dictionary.write_text("上海图书馆\n", encoding="utf-8")
            prefs.stopwords.write_text("上海图书馆\n", encoding="utf-8")
            path = root / "posts.jsonl"
            path.write_text(
                '{"created_at":"2026-02-03","text":"上海图书馆"}', encoding="utf-8"
            )
            with self.open_window(prefs) as (work, window):
                work.openPosts(QUrl.fromLocalFile(str(path)))
                self.finish_job(work)
                term = Term("上海图书馆", 1, 1, frozenset(), ())
                with patch.object(
                    work.backend, "analyze", return_value=AnalysisResult((term,), 1, 1)
                ):
                    work.analyze()
                    self.finish_job(work)
                for name, label in (
                    ("stageStopwords", "移至停用词"),
                    ("stageDictionary", "移出个人词典"),
                ):
                    self.assertEqual(
                        window.findChild(QObject, name).property("text"), label
                    )
                self.click_button(window, "stageDictionary")
                self.assertEqual(work.edits.pending, {"上海图书馆": "normal"})
                self.click_button(window, "undoWordEdits")
                self.click_button(window, "stageStopwords")
                work.openSettings(2, "")
                prompt = window.findChild(QObject, "wordPrompt")
                QTest.qWait(50)
                self.assertTrue(prompt.property("visible"))
                QTest.keyClick(window, Qt.Key_Escape)
                QTest.qWait(50)
                self.assertFalse(prompt.property("visible"))
                self.assertFalse(work.in_settings)
                self.assertEqual(work.edits.pending, {"上海图书馆": "stopwords"})
                self.assertTrue(prefs.word_lists.read().duplicates)
                work.openSettings(2, "")
                self.click_button(window, "wordPromptSave")
                self.assertTrue(work.in_settings)
                self.assertFalse(work.edits.pending)
                self.assertFalse(prefs.word_lists.read().duplicates)
                self.assertEqual(prefs.word_lists.read().words, (set(), {"上海图书馆"}))
                self.assertEqual(
                    window.findChild(QObject, "wordEditor").property("text"),
                    "上海图书馆\n",
                )

    def test_editor_conflict_reload_and_confirm_move_before_leaving(self) -> None:
        with TemporaryDirectory() as directory:
            prefs = Preferences(Path(directory) / "profile")
            prefs.dictionary.write_text("书店\n", encoding="utf-8")
            with self.open_window(prefs) as (work, window):
                work.openSettings(2, "海边")
                prefs.stopwords.write_text("散步\n", encoding="utf-8")
                self.click_button(window, "saveSettings")
                self.assertEqual(
                    window.findChild(QObject, "wordPromptSave").property("text"),
                    "覆盖保存",
                )
                self.click_button(window, "wordPromptCancel")
                editor = window.findChild(QObject, "wordEditor")
                self.assertEqual(editor.property("text"), "海边\n")
                self.click_button(window, "saveSettings")
                self.click_button(window, "wordPromptOther")
                self.assertEqual(editor.property("text"), "散步\n")
                work.settings.edit("text", "散步\n书店\n")
                work.settings.navigate(-1)
                self.click_button(window, "wordPromptSave")
                self.assertTrue(work.in_settings)
                self.assertEqual(
                    window.findChild(QObject, "wordPromptSave").property("text"),
                    "确认移动并保存",
                )
                self.click_button(window, "wordPromptSave")
                self.assertFalse(work.in_settings)
                self.assertEqual(
                    prefs.word_lists.read().words, (set(), {"散步", "书店"})
                )

    def test_dropdown_placement_and_multiletter_search(self) -> None:
        with TemporaryDirectory() as directory:
            with self.open_window(Preferences(Path(directory))) as (workbench, window):
                workbench.studio.options.colormaps = {
                    name: []
                    for name in (
                        "ocean",
                        "violet",
                        "viridis",
                        "indigo",
                        "red",
                        "rainbow",
                        "green",
                        "orange",
                        "blue",
                        "pink",
                        "plasma",
                        "magma",
                    )
                }
                workbench.studio.cloudChanged.emit()

                def evaluate(item: QObject, script: str):
                    expression = QQmlExpression(
                        QQmlEngine.contextForObject(item), item, script
                    )
                    result, _ = expression.evaluate()
                    self.assertFalse(expression.hasError())
                    return result

                zoom = window.findChild(QObject, "cloudZoom")
                self.assertFalse(zoom.property("visible"))
                png = Path(wordkeep_qt.__file__).with_name("assets") / "wordkeep.png"
                workbench.studio.set_output(
                    WordCloudResult(png.read_bytes(), 64, 64, ("词",))
                )
                self.app.processEvents()
                self.assertTrue(zoom.property("visible"))
                evaluate(zoom, "forceActiveFocus(); popup.open()")
                self.app.processEvents()
                self.assertTrue(evaluate(zoom, "popup.y > height"))
                evaluate(zoom, "popup.close()")

                picker = window.findChild(QObject, "cloudPalette")
                evaluate(picker, "forceActiveFocus(); popup.open()")
                self.app.processEvents()
                self.assertTrue(evaluate(picker, "popup.y + popup.height < 0"))
                for key, letter in (
                    (Qt.Key.Key_V, "v"),
                    (Qt.Key.Key_I, "i"),
                    (Qt.Key.Key_R, "r"),
                ):
                    QCoreApplication.sendEvent(
                        window,
                        QKeyEvent(
                            QEvent.Type.KeyPress,
                            key,
                            Qt.KeyboardModifier.NoModifier,
                            letter,
                        ),
                    )
                self.assertEqual(
                    evaluate(picker, "textAt(highlightedIndex)"), "viridis"
                )
                self.assertEqual(picker.property("displayText"), "vir")
                self.assertEqual(workbench.studio.options.colormap, "ocean")
                evaluate(picker, "popup.close()")
                self.app.processEvents()
                self.assertEqual(picker.property("searchText"), "")
                self.assertEqual(picker.property("displayText"), "ocean")

    def test_palette_preview_updates_before_generating_a_cloud(self) -> None:
        with TemporaryDirectory() as directory:
            with self.open_window(Preferences(Path(directory))) as (workbench, window):
                with (
                    patch("wordkeep_qt.studio.list_system_fonts", return_value=()),
                    patch(
                        "wordkeep_qt.studio.list_colormaps",
                        return_value=("ocean", "viridis"),
                    ),
                ):
                    workbench.load_resources()
                    deadline = monotonic() + 5
                    while workbench.studio.resources and monotonic() < deadline:
                        self.app.processEvents()
                        sleep(0.01)
                self.assertIsNone(workbench.studio.resources)
                palette = window.findChild(QObject, "cloudPalette")
                strip = window.findChild(QObject, "selectedCloudPalette")

                def strip_colors() -> list[str]:
                    expression = QQmlExpression(
                        QQmlEngine.contextForObject(strip), strip, "colors.join(',')"
                    )
                    value, _ = expression.evaluate()
                    self.assertFalse(expression.hasError())
                    return value.split(",")

                ocean = strip_colors()
                self.assertEqual(len(ocean), 12)
                action = QQmlExpression(
                    QQmlEngine.contextForObject(palette), palette, "activated(1)"
                )
                action.evaluate()
                self.assertFalse(action.hasError())
                self.assertEqual(workbench.studio.options.colormap, "viridis")
                self.assertEqual(
                    strip_colors(), workbench.studio.options.colormaps["viridis"]
                )
                self.assertNotEqual(strip_colors(), ocean)
                self.assertIsNone(workbench.studio.output)

    def test_image_mask_preview_replaces_an_old_cloud_until_generation(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            mask = root / "mask.png"
            image = QImage(40, 30, QImage.Format.Format_RGB32)
            image.fill(Qt.GlobalColor.black)
            self.assertTrue(image.save(str(mask)))
            raw = mask.read_bytes()
            with self.open_window(Preferences(root / "profile")) as (workbench, window):
                matplotlib = find_spec("matplotlib")
                font = (
                    Path(matplotlib.origin).parent
                    / "mpl-data/fonts/ttf/DejaVuSans-Bold.ttf"
                )
                workbench.studio.options.font = str(font)
                workbench.details.analysis = AnalysisResult(
                    (Term("i", 5, 1, frozenset(), ()),), 1, 1
                )
                workbench.setDates("2026-01-01", "2026-12-31")
                workbench.analysis.period = workbench.timeline.period
                workbench.studio.output_spec = (workbench.studio.options.config(), None)
                workbench.studio.set_output(WordCloudResult(raw, 40, 30, ("old",)))

                with patch.object(
                    workbench.studio._mask_preview, "render", return_value=raw
                ) as render:
                    workbench.studio.chooseMask(QUrl.fromLocalFile(str(mask)))
                    first = self.finish_mask_preview(workbench)
                    self.assertFalse((root / "profile/workspace/mask.json").exists())
                    self.assertTrue(image.scaled(80, 60).save(str(mask)))
                    self.assertEqual(
                        workbench.images.frames["mask"].size(), image.size()
                    )
                    self.assertTrue(first.startswith("image://wordkeep/mask-preview/"))
                    workbench.studio.setCloud("colormap", "viridis")
                    changed = self.finish_mask_preview(workbench)
                    self.assertNotEqual(first, changed)
                    self.assertEqual(
                        [call.args[-1] for call in render.call_args_list],
                        ["ocean", "viridis"],
                    )
                    canvas = window.findChild(QObject, "cloudPreview")
                    self.assertEqual(canvas.property("source").toString(), changed)
                    self.assertFalse(workbench.studio.cloud["exportable"])
                    self.assertEqual(workbench.studio.options.mask.data, raw)
                    mask.unlink()
                    workbench.studio.generate()
                    self.assertTrue(canvas.property("source").isEmpty())
                    progress = window.findChild(QObject, "cloudGenerationProgress")
                    self.assertTrue(progress.property("visible"))
                    deadline = monotonic() + 5
                    while workbench.job and monotonic() < deadline:
                        self.app.processEvents()
                        sleep(0.01)
                    self.assertIsNone(workbench.job)
                    self.assertTrue(
                        canvas.property("source")
                        .toString()
                        .startswith("image://wordkeep/cloud/")
                    )
                    self.assertTrue(workbench.studio.cloud["exportable"])
                    self.assertFalse(progress.property("visible"))
                    self.assertEqual(
                        QImage.fromData(workbench.studio.export_png).size(),
                        image.size(),
                    )

    def test_text_mask_requires_manual_preview_after_each_edit(self) -> None:
        from wordcloud.wordcloud import FONT_PATH
        from wordkeep_backend import generate_text_mask

        with TemporaryDirectory() as directory:
            with self.open_window(Preferences(Path(directory))) as (work, window):
                work.studio.options.add_font("Test", Path(FONT_PATH))
                work.studio.cloudChanged.emit()
                button = window.findChild(QObject, "createTextMask")
                QQmlExpression(
                    QQmlEngine.contextForObject(button), button, "clicked()"
                ).evaluate()
                field = window.findChild(QObject, "textMaskText")
                self.assertEqual(field.property("text"), "拾言")
                hint = window.findChild(QObject, "textMaskHint")
                self.assertEqual(hint.property("text"), "在此预览文字轮廓")
                apply_button = window.findChild(QObject, "applyTextMask")
                preview_button = window.findChild(QObject, "renderTextMask")
                started, finish = Event(), Event()

                def preview(text, *args, **kwargs):
                    if text == "A":
                        started.set()
                        self.assertTrue(finish.wait(5))
                    return generate_text_mask(text, *args, **kwargs)

                with patch(
                    "wordkeep_qt.studio.generate_text_mask", side_effect=preview
                ) as render:
                    field.setProperty("text", "A")
                    window.findChild(QObject, "textMaskWidth").setProperty(
                        "text", "480"
                    )
                    window.findChild(QObject, "textMaskHeight").setProperty(
                        "text", "240"
                    )
                    QTest.qWait(400)
                    render.assert_not_called()
                    self.assertFalse(apply_button.property("enabled"))
                    self.assertTrue(preview_button.property("enabled"))
                    preview_button.click()
                    deadline = monotonic() + 5
                    while not started.is_set() and monotonic() < deadline:
                        QTest.qWait(10)
                    self.assertTrue(started.is_set())
                    try:
                        self.assertTrue(field.property("enabled"))
                        field.setProperty("text", "AB")
                        field.setProperty("text", "ABC")
                        self.assertFalse(apply_button.property("enabled"))
                    finally:
                        finish.set()
                    self.finish_job(work)
                    QTest.qWait(400)
                    self.assertEqual(render.call_count, 1)
                    self.assertFalse(apply_button.property("enabled"))
                    self.assertFalse(work.studio.textMask["image"])
                    self.assertIn("请重新预览", hint.property("text"))
                    self.assertEqual(work.state["statusKind"], "idle")
                    preview_button.click()
                    self.finish_job(work)
                    self.assertTrue(apply_button.property("enabled"))
                    self.assertEqual(
                        [call.args[0] for call in render.call_args_list], ["A", "ABC"]
                    )
                    self.assertIn(
                        "已贴合",
                        window.findChild(QObject, "textMaskFit").property("text"),
                    )
                    self.assertFalse(hint.property("visible"))
                    window.findChild(QObject, "textMaskBold").setProperty(
                        "checked", True
                    )
                    self.assertTrue(hint.property("visible"))
                    self.assertIn("请重新预览", hint.property("text"))
                    self.assertFalse(apply_button.property("enabled"))
                    self.assertEqual(work.status, "")
                    preview_button.click()
                    self.finish_job(work)
                    self.assertTrue(work.studio.applyTextMask())
                    self.assertEqual(
                        work.workspace_store.read()["mask"]["settings"]["text"], "ABC"
                    )

    def test_text_mask_preview_applies_png_from_memory(self) -> None:
        with TemporaryDirectory() as directory:
            profile = Path(directory)
            with self.open_window(Preferences(profile)) as (workbench, window):
                matplotlib = find_spec("matplotlib")
                font = (
                    Path(matplotlib.origin).parent
                    / "mpl-data/fonts/ttf/DejaVuSans-Bold.ttf"
                )
                workbench.studio.options.add_font("DejaVu Sans Bold", font)
                workbench.studio.cloudChanged.emit()

                def click(name: str) -> None:
                    button = window.findChild(QObject, name)
                    self.assertTrue(button.property("enabled"))
                    action = QQmlExpression(
                        QQmlEngine.contextForObject(button), button, "clicked()"
                    )
                    action.evaluate()
                    self.assertFalse(action.hasError())
                    self.app.processEvents()

                click("createTextMask")
                window.findChild(QObject, "textMaskText").setProperty(
                    "text", "WORDKEEP"
                )
                window.findChild(QObject, "textMaskWidth").setProperty("text", "420")
                window.findChild(QObject, "textMaskHeight").setProperty("text", "380")
                window.findChild(QObject, "textMaskSize").setProperty("text", "32")
                window.findChild(QObject, "textMaskBold").setProperty("checked", True)
                window.findChild(QObject, "textMaskItalic").setProperty("checked", True)
                click("renderTextMask")
                self.finish_job(workbench)
                self.assertIsNone(workbench.job)
                self.assertFalse(workbench.studio.textMask["error"])
                self.assertEqual(workbench.studio.textMask["fontSize"], 32)
                self.assertGreater(workbench.studio.textMask["maxFontSize"], 32)
                self.assertEqual(workbench.images.frames["text-mask"].width(), 420)
                self.assertEqual(workbench.images.frames["text-mask"].height(), 380)
                item = window.findChild(QObject, "textMaskImage")
                ready = QQmlExpression(
                    QQmlEngine.contextForObject(item), item, "status === Image.Ready"
                )
                self.assertTrue(ready.evaluate()[0])
                self.assertIsNone(workbench.studio.options.mask)
                workbench.studio.options.font = str(font)
                workbench.details.analysis = AnalysisResult(
                    (Term("i", 5, 1, frozenset(), ()),), 1, 1
                )
                workbench.setDates("2026-01-01", "2026-12-31")
                workbench.analysis.period = workbench.timeline.period
                old_png = workbench.studio._text_mask.png
                workbench.studio.output_spec = (workbench.studio.options.config(), None)
                workbench.studio.set_output(
                    WordCloudResult(old_png, 420, 380, ("old",))
                )
                canvas = window.findChild(QObject, "cloudPreview")
                self.assertTrue(
                    canvas.property("source")
                    .toString()
                    .startswith("image://wordkeep/cloud/")
                )
                with patch.object(
                    workbench.studio._mask_preview, "render", return_value=old_png
                ) as preview:
                    click("applyTextMask")
                    self.assertFalse(workbench.studio.cloud["image"])
                    self.finish_mask_preview(workbench)
                    preview.assert_called_once()
                self.assertEqual(workbench.studio.options.canvas(), (420, 380))
                self.assertEqual(
                    window.findChild(QObject, "chooseMaskImage").property("text"),
                    "选择图片…",
                )
                self.assertEqual(
                    window.findChild(QObject, "createTextMask").property("text"),
                    "编辑文字…",
                )
                settings = workbench.workspace_store.read()["mask"]["settings"]
                self.assertTrue(settings["bold"] and settings["italic"])
                png = workbench.studio.options.mask.data
                self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))
                self.assertTrue(
                    canvas.property("source")
                    .toString()
                    .startswith("image://wordkeep/mask-preview/")
                )
                canvas_ready = QQmlExpression(
                    QQmlEngine.contextForObject(canvas),
                    canvas,
                    "status === Image.Ready",
                )
                self.assertTrue(canvas_ready.evaluate()[0])
                self.assertNotIn("text-mask", workbench.images.frames)
                self.assertFalse(tuple(profile.rglob("*.png")))
                zip_button = window.findChild(QObject, "exportGlyphZip")
                self.assertFalse(zip_button.property("enabled"))
                generation_progress = window.findChild(
                    QObject, "cloudGenerationProgress"
                )
                preview_title = window.findChild(QObject, "cloudPreviewTitle")
                self.assertIn("内置样例词", preview_title.property("text"))
                workbench.studio.generate()
                self.assertEqual(preview_title.property("text"), "正在生成词云")
                self.assertTrue(canvas.property("source").isEmpty())
                self.assertTrue(generation_progress.property("visible"))
                self.assertTrue(generation_progress.property("indeterminate"))
                deadline = monotonic() + 5
                while workbench.job and monotonic() < deadline:
                    self.app.processEvents()
                    sleep(0.01)
                self.assertTrue(zip_button.property("enabled"))
                self.assertFalse(generation_progress.property("visible"))
                self.assertEqual(preview_title.property("text"), "词云预览")
                self.assertTrue(
                    canvas.property("source")
                    .toString()
                    .startswith("image://wordkeep/cloud/")
                )
                status = window.findChild(QObject, "workStatus")
                target = window.findChild(QObject, "targetSize")
                export = window.findChild(QObject, "exportCloud")
                self.assertEqual(status.property("text"), "词云已生成")
                self.assertFalse(target.property("visible"))
                with patch.object(
                    workbench.studio._mask_preview, "render", return_value=old_png
                ):
                    workbench.studio.setCloud("scale", 2)
                    self.assertTrue(self.finish_mask_preview(workbench))
                    self.assertIn("内置样例词", preview_title.property("text"))
                    self.assertIn("导出倍率已改为 2 倍", status.property("text"))
                    self.assertEqual(target.property("text"), "输出 840 × 760 px")
                    self.assertTrue(target.property("visible"))
                    self.assertFalse(export.property("enabled"))
                    self.assertFalse(zip_button.property("enabled"))
                    workbench.studio.setCloud("scale", 1)
                    self.assertEqual(status.property("text"), "")
                    self.assertEqual(preview_title.property("text"), "词云预览")
                    self.assertFalse(target.property("visible"))
                    self.assertTrue(export.property("enabled"))
                    self.assertTrue(zip_button.property("enabled"))
                png_path = profile / "原词云.png"
                self.assertTrue(
                    workbench.exportPng(QUrl.fromLocalFile(str(png_path)), False)
                )
                whole = QImage(str(png_path))
                self.assertTrue(whole.hasAlphaChannel())
                self.assertEqual(whole.pixelColor(0, 0).alpha(), 0)
                zip_path = profile / "按字.zip"
                workbench.studio.exportGlyphZip(QUrl.fromLocalFile(str(zip_path)))
                deadline = monotonic() + 5
                while workbench.job and monotonic() < deadline:
                    self.app.processEvents()
                    sleep(0.01)
                with ZipFile(zip_path) as archive:
                    self.assertIsNone(archive.testzip())
                    self.assertEqual(
                        archive.namelist(),
                        [
                            f"{index:02d}-{letter}.png"
                            for index, letter in enumerate("WORDKEEP", 1)
                        ],
                    )
                    for name in archive.namelist():
                        piece = QImage.fromData(archive.read(name), "PNG")
                        self.assertTrue(piece.hasAlphaChannel())
                self.assertEqual(png_path.read_bytes(), workbench.studio.output.png)
                workbench.studio.set_output(None)
                workbench.studio.removeMask()
                self.assertTrue(canvas.property("source").isEmpty())
                self.assertNotIn("mask", workbench.images.frames)

                file = profile / "导入 蒙版.png"
                file.write_bytes(png)
                workbench.studio.chooseMask(QUrl.fromLocalFile(str(file)))
                self.finish_mask_preview(workbench)
                self.app.processEvents()
                self.assertEqual(
                    workbench.studio.options.config().background_color, "white"
                )
                self.assertTrue(
                    canvas.property("source")
                    .toString()
                    .startswith("image://wordkeep/mask/")
                )
                self.assertTrue(canvas_ready.evaluate()[0])
                workbench.studio.output_spec = (
                    workbench.studio.options.config(),
                    workbench.studio.options.mask,
                )
                workbench.studio.set_output(
                    WordCloudResult(png, 420, 380, ("WORDKEEP",))
                )
                self.assertTrue(
                    canvas.property("source")
                    .toString()
                    .startswith("image://wordkeep/cloud/")
                )

    def test_unavailable_saved_mask_falls_back_to_blank_canvas(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            preferences = Preferences(root / "profile")
            settings = dict(
                text="A",
                font_path=str(root / "missing.ttf"),
                width=300,
                height=200,
                font_size=None,
            )
            WorkspaceStore(preferences.profile).save(
                {"mask": {"kind": "text", "settings": settings}}
            )
            with self.open_window(preferences) as (work, window):
                hint = window.findChild(QQuickItem, "cloudPreviewHint")
                canvas = window.findChild(QQuickItem, "emptyCanvas")
                self.assertTrue(hint.isVisible())
                self.assertFalse(canvas.isVisible())
                with (
                    patch("wordkeep_qt.studio.list_system_fonts", return_value=()),
                    patch("wordkeep_qt.studio.list_colormaps", return_value=("ocean",)),
                    self.assertLogs("wordkeep_qt.studio", level="WARNING"),
                ):
                    work.load_resources()
                    deadline = monotonic() + 5
                    while work.studio.resources and monotonic() < deadline:
                        self.app.processEvents()
                        sleep(0.01)
                self.assertIsNone(work.studio.resources)
                self.assertFalse(hint.isVisible())
                self.assertTrue(canvas.isVisible())
                self.assertFalse(work.studio.cloud["maskPreviewPending"])

    def test_reopened_window_restores_layout_and_text_mask_only(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            preferences = Preferences(root / "profile")
            matplotlib = find_spec("matplotlib")
            font = (
                Path(matplotlib.origin).parent
                / "mpl-data/fonts/ttf/DejaVuSans-Bold.ttf"
            )
            posts = root / "posts.jsonl"
            posts.write_text(
                '{"id":"1","created_at":"2020-01-01","text":"第一天"}\n'
                '{"id":"2","created_at":"2020-01-02","text":"第二天"}\n',
                encoding="utf-8",
            )

            def wait_for_workbench(workbench):
                deadline = monotonic() + 5
                while (
                    workbench.job or workbench.studio.resources
                ) and monotonic() < deadline:
                    self.app.processEvents()
                    sleep(0.01)
                self.assertIsNone(workbench.job)
                self.assertIsNone(workbench.studio.resources)

            with self.open_window(preferences) as (workbench, _):
                workbench.studio.chooseFont(QUrl.fromLocalFile(str(font)))
                workbench.studio.setCloud("width", 730)
                workbench.studio.setCloud("height", 460)
                workbench.studio.setCloud("words", 25)
                workbench.studio.setCloud("scale", 1.5)
                workbench.studio.setCloud("colormap", "viridis")
                workbench.studio.setCloudZoom("50")
                workbench.setDates("2020-01-02", "2020-01-02")
                workbench.studio.previewTextMask(
                    "WORDKEEP", str(font), 420, 380, 32, True, False
                )
                wait_for_workbench(workbench)
                self.assertTrue(workbench.studio.applyTextMask())
                workbench.studio.rememberTextMask(
                    "未应用的草稿", str(font), 440, 300, 18, False, True
                )

            with self.open_window(Preferences(root / "profile")) as (restored, window):
                hint = window.findChild(QQuickItem, "cloudPreviewHint")
                self.assertTrue(hint.isVisible())
                self.assertEqual(hint.property("text"), "正在准备配色预览…")
                self.assertTrue(
                    window.findChild(QObject, "cloudPreview")
                    .property("source")
                    .isEmpty()
                )
                self.assertFalse(
                    window.findChild(QQuickItem, "emptyCanvas").isVisible()
                )
                self.assertFalse(window.findChild(QQuickItem, "cloudZoom").isVisible())
                self.assertEqual(
                    restored.studio.options.remembered(),
                    {
                        "font_path": str(font),
                        "width": 730,
                        "height": 460,
                        "max_words": 25,
                        "scale": 1.5,
                        "colormap": "viridis",
                    },
                )
                self.assertEqual(restored.studio.cloud["zoom"], "50")
                self.assertEqual(
                    restored.studio.textMaskDefaults(),
                    {
                        "text": "未应用的草稿",
                        "font_path": str(font),
                        "width": 440,
                        "height": 300,
                        "font_size": 18,
                        "bold": False,
                        "italic": True,
                    },
                )
                with (
                    patch("wordkeep_qt.studio.list_system_fonts", return_value=()),
                    patch(
                        "wordkeep_qt.studio.list_colormaps",
                        return_value=("ocean", "viridis"),
                    ),
                ):
                    restored.load_resources()
                    wait_for_workbench(restored)
                self.assertEqual(restored.studio.options.canvas(), (420, 380))
                self.assertIn("mask", restored.images.frames)
                self.finish_mask_preview(restored)
                self.assertFalse(hint.isVisible())
                self.assertTrue(window.findChild(QQuickItem, "cloudZoom").isVisible())
                restored.openPosts(QUrl.fromLocalFile(str(posts)))
                wait_for_workbench(restored)
                self.assertEqual(restored.timeline.start, "2020-01-01")
                self.assertEqual(restored.timeline.end, "2020-01-02")
                self.assertEqual(
                    [post.post.id for post in restored.timeline.visible], ["2", "1"]
                )
                self.assertFalse(tuple(preferences.profile.rglob("*.png")))

                # Replacing an applied text mask should leave only the text draft.
                image = root / "photo.png"
                self.assertTrue(restored.images.frames["mask"].save(str(image)))
                restored.studio.chooseMask(QUrl.fromLocalFile(str(image)))
                self.assertFalse(restored.studio.cloud["textMaskApplied"])
                saved = restored.workspace_store.read()
                self.assertIsNone(saved["mask"])
                self.assertEqual(saved["text_mask"]["text"], "未应用的草稿")

            with self.open_window(preferences) as (work, window):
                self.assertFalse(work.studio.cloud["maskPreviewPending"])
                self.assertTrue(window.findChild(QQuickItem, "emptyCanvas").isVisible())

    def test_invalid_dates_cannot_reactivate_exports_after_word_list_change(
        self,
    ) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "posts.jsonl"
            path.write_text(
                '{"id":"1","created_at":"2026-03-01","text":"coffee"}\n',
                encoding="utf-8",
            )
            font = Path(find_spec("matplotlib").origin).parent / "mpl-data/fonts/ttf"
            with self.open_window(Preferences(root / "profile")) as (workbench, window):
                workbench.openPosts(QUrl.fromLocalFile(str(path)))
                self.finish_job(workbench)
                workbench.studio.options.font = str(font / "DejaVuSans-Bold.ttf")
                term = Term("coffee", 1, 1, frozenset(), ())
                with patch.object(
                    workbench.backend,
                    "analyze",
                    return_value=AnalysisResult((term,), 1, 1),
                ):
                    workbench.analyze()
                    self.finish_job(workbench)
                workbench.studio.previewTextMask(
                    "W", workbench.studio.options.font, 400, 300, 0
                )
                self.finish_job(workbench)
                self.assertTrue(workbench.studio.applyTextMask())
                workbench.studio.generate()
                self.finish_job(workbench)
                self.assertTrue(workbench.studio.cloud["exportable"])
                self.assertTrue(
                    window.findChild(QObject, "exportGlyphZip").property("enabled")
                )

                workbench.openSettings(2, "coffee")
                workbench.settings.save()
                workbench.settings.navigate(-1)
                self.assertTrue(workbench.termDetail["stopwords"])
                self.assertFalse(workbench.studio.cloud["exportable"])
                workbench.setDates("2026-03-01", "")
                self.assertTrue(workbench.state["invalid"])
                self.assertTrue(workbench.state["stale"])
                for button in ("generateCloud", "exportCloud", "exportGlyphZip"):
                    self.assertFalse(
                        window.findChild(QObject, button).property("enabled")
                    )
                png, archive = root / "old.png", root / "old.zip"
                self.assertFalse(
                    workbench.exportPng(QUrl.fromLocalFile(str(png)), False)
                )
                workbench.studio.exportGlyphZip(QUrl.fromLocalFile(str(archive)))
                self.assertIsNone(workbench.job)
                self.assertFalse(png.exists() or archive.exists())
                workbench.setDates("2026-03-01", "2026-03-01")
                self.assertTrue(workbench.state["stale"])
                self.assertFalse(workbench.studio.cloud["exportable"])

    def test_review_and_card_count_records_across_days_and_hours(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "日记.jsonl"
            path.write_text(
                '{"create_at":"2026-03-01","content":"朋友来访"}\n'
                '{"create_at":"2026-03-01T21:30","content":"朋友的朋友也来了"}\n'
                '{"create_at":"2026-04-02","content":"山里下雨了"}\n',
                encoding="utf-8",
            )
            with self.open_window(Preferences(root / "profile")) as (work, window):
                work.openPosts(QUrl.fromLocalFile(str(path)))
                self.finish_job(work)
                term = Term("朋友", 3, 2, frozenset(), ())
                work.review.set_result(AnalysisResult((term,), 3, 3))
                summary = work.review.summary
                for html, subject in (
                    (work.annual["story"], "你"),
                    (summary.story("我", term, card=True), "我"),
                ):
                    text = QTextDocumentFragment.fromHtml(html).toPlainText()
                    self.assertIn(f"{subject}在 2 天里留下了 3 条记录", text)
                    self.assertIn("3 月最多，有 2 条", text)
                    self.assertIn("晚上 9 点到 10 点", text)
                    self.assertIn("「朋友」出现在 2 条原文中", text)
                hint = window.findChild(QObject, "reviewPeriodHint")
                self.assertIn("时段", hint.property("text"))
                days = work.calendarData["days"]
                march = next(day for day in days if day["day"] == "2026-03-01")
                self.assertEqual(march["label"], "2026-03-01 · 2 条记录")
                self.assertEqual(sum(work.calendarData["hours"]), 1)

    def test_export_annual_card_uses_the_current_preview(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "posts.jsonl"
            path.write_text(
                '{"id":"1","created_at":"2026-03-04T08:15","text":"朋友"}\n',
                encoding="utf-8",
            )
            with self.open_window(Preferences(root / "profile")) as (workbench, _):
                workbench.openPosts(QUrl.fromLocalFile(str(path)))
                self.finish_job(workbench)
                output = QUrl.fromLocalFile(str(root / "annual"))
                self.assertFalse(workbench.exportPng(output, True))
                workbench.openShare()
                self.assertTrue(workbench.exportPng(output, True))
                image = QImage(str(root / "annual.png"))
                self.assertEqual((image.width(), image.height()), (900, 1350))

    def test_analyze_selected_period_and_toggle_back_to_review_year(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "posts.jsonl"
            path.write_text(
                '{"id":"1","created_at":"2023-03-01","text":"往年"}\n'
                '{"id":"2","created_at":"2024-02-29T21:30","text":"闰日"}\n'
                '{"id":"3","created_at":"2024-03-01T21:00","text":"散步"}\n'
                '{"id":"4","created_at":"2024-03-31T08:00","text":"早晨"}\n'
                '{"id":"5","created_at":"2024-04-01","text":"春天"}\n',
                encoding="utf-8",
            )
            with self.open_window(Preferences(root / "profile")) as (workbench, window):
                workbench.openPosts(QUrl.fromLocalFile(str(path)))
                self.finish_job(workbench)
                workbench.setAnalysisYear("2023")
                workbench.studio.options.font = "test.ttf"
                active = window.findChild(QObject, "activeFilter")
                term = Term("散步", 1, 1, frozenset(), ())

                def analyze(_config, posts, _cancelled, *, on_progress, word_lists):
                    return AnalysisResult((term,), len(posts), len(posts))

                with patch.object(
                    workbench.backend, "analyze", side_effect=analyze
                ) as run:
                    workbench.setResultTab(1)
                    self.finish_job(workbench)
                    self.assertEqual(workbench.review.result.post_count, 4)
                    for kind, key, ids in (
                        ("month", "3", ["4", "3"]),
                        ("day", "2024-02-29", ["2"]),
                        ("hour", "21", ["3", "2"]),
                    ):
                        with self.subTest(kind=kind):
                            workbench.selectPeriod(kind, key)
                            self.assertEqual(workbench.postPage["count"], len(ids))
                            self.assertFalse(workbench.studio.cloud["ready"])
                            workbench.analyze()
                            self.finish_job(workbench)
                            self.assertEqual([p.id for p in run.call_args.args[1]], ids)
                            self.assertEqual(workbench.state["detailIndex"], 0)
                            self.assertTrue(active.property("visible"))
                            workbench.setResultTab(0)
                            self.assertTrue(workbench.studio.cloud["ready"])
                            self.assertEqual(workbench.postPage["count"], len(ids))
                            workbench.setResultTab(1)
                            workbench.selectPeriod(kind, key)
                            self.assertEqual(workbench.state["analysisYear"], "2024")
                            self.assertEqual(workbench.postPage["count"], 4)
                            self.assertFalse(active.property("visible"))
                            self.assertTrue(workbench.state["stale"])
                            before = run.call_count
                            workbench.analyze()
                            self.finish_job(workbench)
                            self.assertEqual(run.call_count, before)
                            self.assertIs(
                                workbench.details.analysis, workbench.review.result
                            )
                            self.assertEqual(
                                [p.post.id for p in workbench.details.term_sources],
                                ["5", "4", "3", "2"],
                            )

                    workbench.selectPeriod("month", "3")
                    self.assertEqual(workbench.timeline.start, "2024-03-01")
                    self.assertEqual(workbench.timeline.end, "2024-03-31")
                    workbench.clearSelection()
                    self.assertEqual(workbench.postPage["count"], 4)
                    workbench.selectPeriod("month", "3")
                    workbench.setDates("2024-03-31", "2024-03-31")
                    self.assertEqual(workbench.state["selectionLabel"], "")
                    self.assertEqual(workbench.postPage["count"], 1)

    def test_term_header_alignment_and_pending_divider(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "posts.jsonl"
            path.write_text(
                '{"created_at":"2026-04-01","text":"散步"}\n', encoding="utf-8"
            )
            with self.open_window(Preferences(root / "profile")) as (work, window):
                work.openPosts(QUrl.fromLocalFile(str(path)))
                self.finish_job(work)
                term = Term("散步", 1, 1, frozenset(), ())
                with patch.object(
                    work.backend, "analyze", return_value=AnalysisResult((term,), 1, 1)
                ):
                    work.analyze()
                    self.finish_job(work)

                divider = window.findChild(QQuickItem, "pendingDivider")
                self.assertFalse(divider.isVisible())
                work.edits.stage("散步", "stopwords")
                window.resize(window.minimumSize())
                QTest.qWait(50)
                self.assertTrue(divider.isVisible())
                action = window.findChild(QQuickItem, "reviewWordEdits")
                action_bottom = action.mapRectToScene(action.boundingRect()).bottom()
                line = divider.mapRectToScene(divider.boundingRect())
                self.assertGreater(line.top(), action_bottom)
                headers = window.findChild(QQuickItem, "termHeaders")
                buttons = [
                    item for item in headers.childItems() if item.property("text")
                ]
                self.assertEqual(len(buttons), 3)
                for header in buttons:
                    bounds = header.mapRectToScene(header.boundingRect())
                    self.assertGreater(bounds.top(), line.bottom())
                    row = header.property("contentItem")
                    for item in row.childItems():
                        if item.isVisible():
                            center = item.mapToScene(item.boundingRect().center())
                            self.assertAlmostEqual(
                                center.y(), bounds.center().y(), delta=0.5
                            )
                work.edits.undo()
                self.assertFalse(divider.isVisible())

    def test_drop_and_read_all_matches_without_changing_analysis(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "archive.ndjson"
            path.write_text(
                "".join(
                    f'{{"id":"{i}","created_at":"2026-03-05",'
                    f'"text":"朋友 <x> & {i}"}}\n'
                    for i in range(54)
                ),
                encoding="utf-8",
            )
            with self.open_window(Preferences(root / "profile")) as (workbench, window):
                title = window.findChild(QObject, "cloudPreviewTitle")
                placeholder = window.findChild(QQuickItem, "emptyCanvas")
                self.assertEqual(title.property("text"), "词云预览")
                self.assertTrue(placeholder.isVisible())
                self.assertTrue(
                    window.findChild(QObject, "cloudPreview")
                    .property("source")
                    .isEmpty()
                )
                self.assertFalse(
                    window.findChild(QQuickItem, "cloudPreviewHint").isVisible()
                )
                workbench.studio.setCloud("width", 1080)
                self.assertAlmostEqual(placeholder.width() / placeholder.height(), 1)
                workbench.studio.setCloud("width", 1920)
                self.assertFalse(workbench.timeline.posts)
                self.assertFalse(workbench.studio.cloud["exportable"])
                url = QUrl.fromLocalFile(str(path))
                self.assertFalse(workbench.dropPosts([url, url]))
                self.assertFalse(
                    workbench.dropPosts([QUrl("https://example.org/a.jsonl")])
                )
                self.assertFalse(workbench.dropPosts([QUrl.fromLocalFile("a.csv")]))
                self.assertTrue(workbench.dropPosts([url]))
                self.finish_job(workbench)
                self.assertTrue(workbench.state["fullFile"])
                self.assertEqual(
                    window.findChild(QObject, "analyzePosts").property("text"),
                    "分析 54 条",
                )
                # One other post contains the same characters but wasn't a token match.
                ids = frozenset(str(i) for i in range(53))
                first = Term("朋友", 60, 53, frozenset(), (), post_ids=ids)
                terms = (first,) + tuple(
                    Term(f"词语{i}", 1, 1, frozenset(), (), post_ids=frozenset({"1"}))
                    for i in range(55)
                )
                with patch.object(
                    workbench.backend,
                    "analyze",
                    return_value=AnalysisResult(terms, 54, 54),
                ):
                    workbench.analyze()
                    self.finish_job(workbench)
                    self.assertTrue(placeholder.isVisible())
                    self.assertEqual(title.property("text"), "词云预览")
                    self.assertEqual(workbench.state["numTerms"], "56")
                    self.assertAlmostEqual(
                        placeholder.width() / placeholder.height(), 16 / 9
                    )
                    workbench.studio.setCloud("width", 540)
                    self.assertAlmostEqual(
                        placeholder.width() / placeholder.height(), 0.5
                    )
                    self.assertFalse(workbench.studio.cloud["exportable"])
                    self.click_button(window, "readTerm")
                    self.assertEqual(workbench.reader["word"], "朋友")
                    workbench.closeReader()
                    workbench.searchTerms("词语")
                    workbench.turnPage(True, 1)
                    workbench.selectTerm(workbench.termPage["rows"][0]["word"])
                    page, word = workbench.termPage, workbench.termDetail["word"]
                    workbench.readTerm("朋友")
                    reader = workbench.reader["page"]
                    self.assertEqual(reader["count"], 53)
                    self.assertIn(">朋友</span>", reader["rows"][0]["marked"])
                    self.assertIn("&lt;x&gt; &amp;", reader["rows"][0]["marked"])
                    workbench.turnReader(1)
                    self.assertEqual(len(workbench.reader["page"]["rows"]), 3)
                    workbench.closeReader()
                    self.assertEqual(workbench.termPage, page)
                    self.assertEqual(workbench.termDetail["word"], word)
                    self.assertEqual(workbench.postPage["count"], 54)
                    workbench.setResultTab(1)
                    self.finish_job(workbench)
                    workbench.selectKeyword("朋友")
                    self.assertEqual(workbench.reader["page"]["count"], 53)
                    self.assertTrue(workbench.reader["annual"])
                    workbench.selectKeyword("词语0")
                    self.assertEqual(workbench.reader["page"]["count"], 1)
                    workbench.selectPeriod("month", "3")
                    self.assertFalse(workbench.reader["word"])
                    self.assertFalse(workbench.annual["word"])
                    self.assertTrue(workbench.state["stale"])
                    workbench.showAllYears()
                    self.assertTrue(workbench.state["fullFile"])
                    self.assertFalse(workbench.state["stale"])

    def test_compact_layout_reveals_advanced_fields(self) -> None:
        with TemporaryDirectory() as directory:
            with self.open_window(Preferences(Path(directory))) as (_, window):
                # Visibility changes before the grid has recomputed field bounds.
                frame = QSignalSpy(window.frameSwapped)

                def wait_for_layout() -> None:
                    window.update()
                    self.assertTrue(frame.wait(2000), "等待排版区域完成绘制超时")

                window.resize(window.minimumSize())
                wait_for_layout()
                more = window.findChild(QQuickItem, "moreLayout")
                fields = window.findChild(QQuickItem, "layoutFields")
                self.assertTrue(more.isVisible())
                for expanded in (True, False):
                    center = more.mapToScene(more.boundingRect().center())
                    QTest.mouseClick(
                        window, Qt.LeftButton, Qt.NoModifier, center.toPoint()
                    )
                    wait_for_layout()
                    viewport = fields.mapRectToScene(fields.boundingRect())
                    for name in ("wordLimit", "exportScale"):
                        field = window.findChild(QQuickItem, name)
                        self.assertEqual(field.isVisible(), expanded)
                        if expanded:
                            rect = field.mapRectToScene(field.boundingRect())
                            self.assertTrue(
                                viewport.contains(rect), (name, viewport, rect)
                            )

    def test_analysis_and_review_year_controls_are_independent(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            post_file = root / "posts.jsonl"
            post_file.write_text(
                '{"id":"1","created_at":"2025-01-03","text":"新年"}\n'
                '{"id":"2","created_at":"2023-12-12","text":"往年"}\n',
                encoding="utf-8",
            )
            with self.open_window(Preferences(root / "profile")) as (workbench, window):
                workbench.openPosts(QUrl.fromLocalFile(str(post_file)))
                self.finish_job(workbench)
                self.assertEqual(workbench.annual["year"], 2025)

                def choose(name: str, index: int) -> QObject:
                    picker = window.findChild(QObject, name)
                    action = QQmlExpression(
                        QQmlEngine.contextForObject(picker),
                        picker,
                        f"activated({index})",
                    )
                    action.evaluate()
                    self.assertFalse(action.hasError())
                    self.app.processEvents()
                    return picker

                analysis = choose("analysisYear", 0)
                self.assertEqual(analysis.property("displayText"), "2025 年")
                self.assertEqual(workbench.timeline.start, "2025-01-01")
                self.assertEqual(workbench.timeline.end, "2025-12-31")
                workbench.setDates("2025-01-03", "2025-12-31")
                self.assertEqual(analysis.property("displayText"), "按年筛选")

                with patch.object(
                    workbench.backend, "analyze", return_value=AnalysisResult((), 1, 1)
                ) as analyze:
                    workbench.setResultTab(1)
                    self.finish_job(workbench)
                    review = choose("reviewYear", 1)
                    self.finish_job(workbench)
                    self.assertEqual(
                        [post.id for post in analyze.call_args.args[1]], ["2"]
                    )
                self.assertEqual(review.property("displayText"), "2023 年")
                self.assertEqual(workbench.annual["year"], 2023)
                self.assertEqual(workbench.timeline.start, "2025-01-03")
                self.assertEqual(workbench.timeline.end, "2025-12-31")
                self.assertNotIn("review_year", workbench.workspace_store.read())

    def test_shared_layout_and_legacy_qt_layout(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            preferences = Preferences(root / "shared")
            preferences.set_analysis(1024, 7)
            preferences.set_split("workspace", 0.53)
            with self.open_window(preferences) as (workbench, window):
                split = window.findChild(QObject, "workspaceSplit")
                context = QQmlEngine.contextForObject(split)
                size, _ = QQmlExpression(context, split, "itemAt(0).width").evaluate()
                self.assertAlmostEqual(
                    size / split.property("available"), 0.53, places=2
                )
                legacy, _ = QQmlExpression(context, split, "saveState()").evaluate()

                self.click_button(window, "openSettings")
                self.app.processEvents()
                self.assertEqual(
                    window.findChild(QObject, "minimumOccurrences").property("value"), 7
                )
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

    def test_uninstall_requires_confirmation(self) -> None:
        def click(window, name: str) -> None:
            button = window.findChild(QObject, name)
            expression = QQmlExpression(
                QQmlEngine.contextForObject(button), button, "clicked()"
            )
            expression.evaluate()
            self.assertFalse(expression.hasError())
            self.app.processEvents()

        with TemporaryDirectory() as directory:
            preferences = Preferences(Path(directory))
            with self.open_window(preferences, can_uninstall=True) as (
                workbench,
                window,
            ):
                requested = []
                workbench.settings.uninstallRequested.connect(
                    lambda: requested.append(True)
                )
                workbench.openSettings(3, "")
                click(window, "uninstallApplication")
                dialog = window.findChild(QObject, "confirmUninstall")
                self.assertTrue(dialog.property("visible"))
                click(window, "cancelUninstall")
                self.assertFalse(dialog.property("visible"))
                self.assertEqual(requested, [])
                click(window, "uninstallApplication")
                click(window, "acceptUninstall")
                self.assertEqual(requested, [True])

    def test_zoom_keys_leave_minimum_window_layout_unchanged(self) -> None:
        with TemporaryDirectory() as directory:
            with self.open_window(Preferences(Path(directory))) as (workbench, window):
                window.resize(window.minimumSize())

                def check_controls(*names: str) -> None:
                    QTest.qWait(30)
                    bounds = window.contentItem().boundingRect()
                    rects = {}
                    for name in names:
                        item = window.findChild(QQuickItem, name)
                        rects[item] = item.mapRectToScene(item.boundingRect())
                        self.assertTrue(
                            item.isVisible() and bounds.contains(rects[item]), name
                        )
                    for key in (Qt.Key_Equal, Qt.Key_Plus, Qt.Key_Minus, Qt.Key_0):
                        QTest.keyClick(window, key, Qt.ControlModifier)
                        QTest.qWait(20)
                        for item, rect in rects.items():
                            self.assertEqual(
                                item.mapRectToScene(item.boundingRect()), rect
                            )

                check_controls("openSettings", "exportCloud")
                workbench.openSettings(0, "")
                check_controls("saveSettings")

    @skipUnless(sys.platform == "darwin", "macOS lifecycle")
    def test_mac_title_dock_reopen_and_explicit_quit(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            preferences = Preferences(root / "profile")
            qml = Path(wordkeep_qt.__file__).with_name("qml")
            desktop = Desktop(self.app, preferences, qml)
            failures = []

            def check() -> None:
                try:
                    window, workbench = desktop.window, desktop.controller
                    self.assertEqual(window.title(), "拾言 Wordkeep")
                    post_file = root / "posts.jsonl"
                    post_file.write_text(
                        '{"id":"1","created_at":"2020-01-01","text":"上海图书馆"}\n',
                        encoding="utf-8",
                    )
                    workbench.openPosts(QUrl.fromLocalFile(str(post_file)))
                    deadline = monotonic() + 3
                    while workbench.job and monotonic() < deadline:
                        QTest.qWait(20)
                    self.assertEqual(window.title(), "posts.jsonl — 拾言 Wordkeep")
                    self.assertEqual(window.filePath(), str(post_file))
                    workbench.openSettings(0, "")
                    self.assertEqual(window.title(), "设置 — 拾言 Wordkeep")
                    self.assertEqual(window.filePath(), "")
                    workbench.settings.navigate(-1)
                    self.assertEqual(window.filePath(), str(post_file))

                    workbench.openSettings(3, "")
                    workbench.settings.edit("level", "INFO")
                    self.app.quit()
                    QTest.qWait(20)
                    self.assertTrue(workbench.settings.state["pending"])
                    self.assertTrue(window.isVisible())
                    workbench.settings.keepEditing()
                    self.assertFalse(desktop.quitting)
                    workbench.settings.undo()
                    workbench.settings.navigate(-1)

                    with patch.object(
                        workbench.backend,
                        "analyze",
                        return_value=AnalysisResult((), 1, 1),
                    ):
                        workbench.analyze()
                        self.finish_job(workbench)
                    workbench.edits.stage("朋友", "stopwords")
                    workbench.openSettings(1, "")
                    self.app.quit()
                    QTest.qWait(20)
                    self.assertFalse(desktop.quitting)
                    workbench.resolveWordEdits("cancel")
                    self.app.quit()
                    QTest.qWait(20)
                    self.assertTrue(desktop.quitting)
                    self.assertTrue(window.isVisible())
                    self.assertTrue(workbench.state["editsPrompt"])
                    workbench.resolveWordEdits("cancel")
                    self.assertFalse(desktop.quitting)
                    self.assertFalse(window.close())
                    workbench.resolveWordEdits("save")
                    QTest.qWait(20)
                    self.assertEqual(preferences.stopwords.read_text(), "朋友\n")
                    self.assertIsNone(desktop.window)
                    self.app.applicationStateChanged.emit(
                        Qt.ApplicationState.ApplicationActive
                    )
                    self.assertNotEqual(desktop.window, window)
                    self.assertTrue(desktop.window.isVisible())
                    self.assertEqual(desktop.window.title(), "拾言 Wordkeep")
                except Exception as error:
                    failures.append(error)
                    self.app.exit(1)
                else:
                    self.app.quit()

            timeout = QTimer()
            timeout.setSingleShot(True)
            timeout.timeout.connect(lambda: self.app.exit(2))
            try:
                with patch.object(Workbench, "load_resources", lambda _: None):
                    self.assertTrue(desktop.open_window())
                    QTimer.singleShot(0, check)
                    timeout.start(8000)
                    status = self.app.exec()
                    if failures:
                        raise failures[0]
                    self.assertEqual(status, 0)
                    self.assertTrue(desktop.quitting)
            finally:
                timeout.stop()
                desktop.close_window()
                desktop.deleteLater()
                self.app.sendPostedEvents(desktop, QEvent.Type.DeferredDelete)
                self.app.setQuitOnLastWindowClosed(True)
