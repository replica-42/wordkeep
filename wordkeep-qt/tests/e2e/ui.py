"""Drive the production Qt Quick window with a disposable user profile."""

import os
import sys
import traceback
from contextlib import contextmanager
from pathlib import Path
from time import monotonic, sleep

from PySide6.QtCore import (
    QCoreApplication,
    QEvent,
    QObject,
    QPoint,
    QStandardPaths,
    Qt,
    QUrl,
)
from PySide6.QtGui import QGuiApplication, QKeyEvent
from PySide6.QtQuick import QQuickItem
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest

import wordkeep_qt
from wordkeep_qt.desktop import Desktop
from wordkeep_qt.settings import Preferences

QML = Path(wordkeep_qt.__file__).with_name("qml")
ARTIFACTS = Path(os.environ.get("WORDKEEP_E2E_ARTIFACTS", "build/e2e")).resolve()


def application():
    visible = os.environ.get("WORDKEEP_E2E_VISIBLE") == "1"
    if not visible:
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
    elif os.environ.get("QT_QPA_PLATFORM") == "offscreen":
        del os.environ["QT_QPA_PLATFORM"]
    os.environ.setdefault("QT_QUICK_BACKEND", "software")
    os.environ.setdefault("MPLCONFIGDIR", str(ARTIFACTS.parent / "e2e-matplotlib"))
    QCoreApplication.setAttribute(Qt.AA_DontUseNativeDialogs)
    QStandardPaths.setTestModeEnabled(True)
    app = QGuiApplication([])
    app.setQuitOnLastWindowClosed(False)
    QQuickStyle.setStyle("Fusion")
    return app


@contextmanager
def launch(app, root: Path, name: str):
    desktop = Desktop(app, Preferences(root / "profile"), QML)
    ui = Window(desktop, root, name)
    try:
        ui.step("打开工作台")
        if not desktop.open_window():
            raise AssertionError("Main.qml 加载失败")
        ui.wait(lambda: ui.window.isExposed(), "等待主窗口显示")
        ui.wait(
            lambda: ui.item("cloudPalette").property("count") > 1,
            "加载字体和配色",
            timeout=60,
        )
        yield ui
    except Exception:
        ui.failure(traceback.format_exc())
        raise
    finally:
        desktop.close_window()
        desktop.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)


class Window:
    def __init__(self, desktop, root, name):
        self.desktop = desktop
        self.root = root
        self.artifacts = ARTIFACTS / name
        self.steps = []
        self.start = monotonic()
        default = "350" if os.environ.get("WORDKEEP_E2E_VISIBLE") == "1" else "0"
        self.delay = int(os.environ.get("WORDKEEP_E2E_DELAY_MS", default))

    @property
    def window(self):
        return self.desktop.window

    @property
    def work(self):
        return self.desktop.controller

    def step(self, text):
        self.steps.append(f"{monotonic() - self.start:6.2f}s  {text}")

    def capture(self, name):
        self.artifacts.mkdir(parents=True, exist_ok=True)
        if not self.window.grabWindow().save(str(self.artifacts / f"{name}.png")):
            raise OSError(f"无法保存截图 {name}")

    def checkpoint(self, name):
        self.step(name)
        if os.environ.get("WORDKEEP_E2E_SCREENSHOTS") == "1":
            self.capture(name)

    def failure(self, trace):
        self.artifacts.mkdir(parents=True, exist_ok=True)
        if self.window:
            self.step(f"状态 {self.work.status}  错误 {self.work.error}")
            try:
                self.capture("failure")
            except Exception:
                trace += traceback.format_exc()
        log = self.artifacts / "failure.log"
        log.write_text("\n".join(self.steps) + "\n" + trace, encoding="utf-8")
        print(f"\n失败现场 {log}", file=sys.stderr)

    def wait(self, condition, description, timeout=10):
        deadline = monotonic() + timeout
        while True:
            if self.work.error:
                raise AssertionError(self.work.error)
            if condition():
                return
            if monotonic() >= deadline:
                raise AssertionError(f"{description}超时 · {self.work.status}")
            QCoreApplication.processEvents()
            sleep(0.01)

    def ready(self):
        self.wait(
            lambda: not self.work.job and self.work.studio.idle,
            "等待后台任务完成",
            timeout=90,
        )

    def item(self, name):
        item = self.window.findChild(QQuickItem, name)
        if item is None:
            # Repeater delegates belong to the visual tree, not the QObject tree.
            stack = [self.window.contentItem()]
            while stack:
                candidate = stack.pop()
                if candidate.objectName() == name:
                    return candidate
                stack.extend(candidate.childItems())
            raise AssertionError(f"找不到控件 {name}")
        return item

    def click(self, name):
        self.step(f"点击 {name}")
        item = self.item(name)
        self.wait(lambda: item.isVisible() and item.isEnabled(), f"等待 {name} 可用")
        QTest.qWait(max(20, self.delay))
        pos = item.mapToScene(item.boundingRect().center()).toPoint()
        if not self.window.contentItem().boundingRect().contains(pos):
            raise AssertionError(f"{name} 位于窗口之外 {pos}")
        QTest.mouseClick(self.window, Qt.LeftButton, Qt.NoModifier, pos)
        QTest.qWait(20)

    def key(self, name, key, text=""):
        # A closed file picker can still own platform focus. Send both events to
        # the control we clicked, even when another app is in the foreground.
        item = self.item(name)
        self.step(f"{name} 按键 {key.name}")
        for event in (QEvent.KeyPress, QEvent.KeyRelease):
            QCoreApplication.sendEvent(item, QKeyEvent(event, key, Qt.NoModifier, text))
        QTest.qWait(20)

    def choose(self, name, prefix):
        self.click(name)
        for letter in prefix:
            self.key(name, Qt.Key(ord(letter.upper())), letter)
        self.key(name, Qt.Key_Return)
        self.wait(
            lambda: self.item(name).property("currentText") == prefix, f"选择 {prefix}"
        )

    def file(self, button, dialog_name, filename):
        """Use the real FileDialog and its onAccepted handler, with an isolated path."""
        path = self.root / filename
        url = QUrl.fromLocalFile(str(path))
        dialog = self.window.findChild(QObject, dialog_name)
        if dialog is None:
            raise AssertionError(f"找不到文件对话框 {dialog_name}")

        # Save buttons supply a default name just before open(). Redirect it
        # before the platform dialog can browse the user's Documents folder.
        def select():
            if dialog.property("selectedFile") != url:
                dialog.setProperty("selectedFile", url)

        if button == "importPosts":
            select()
        else:
            dialog.selectedFileChanged.connect(select)
        try:
            self.click(button)
            self.wait(lambda: dialog.property("visible"), f"打开 {dialog_name}")
        finally:
            if button != "importPosts":
                dialog.selectedFileChanged.disconnect(select)
        self.step(f"确认文件 {filename}")
        QTest.qWait(self.delay)
        if dialog.property("selectedFile") != url:
            raise AssertionError(f"文件选择错误 {dialog.property('selectedFile')}")
        dialog.accept()
        self.wait(lambda: not dialog.property("visible"), f"关闭 {dialog_name}")
        self.ready()
        if not path.is_file():
            raise AssertionError(f"未找到文件 {filename}")
        return path

    def scroll_to_keywords(self):
        self.step("滚动到年度关键词")
        panel = self.item("annualScroll")
        pos = panel.mapToScene(panel.boundingRect().center())
        QTest.wheelEvent(
            self.window,
            pos,
            QPoint(0, -120),
            QPoint(0, -int(panel.property("contentHeight"))),
        )
        self.wait(
            lambda: panel.property("atYEnd") and not panel.property("moving"),
            "滚动到年度关键词",
        )
