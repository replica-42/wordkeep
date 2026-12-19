"""在临时用户目录下驱动实际 Qt Quick 窗口。"""

import os
import socket
import sys
import traceback
from contextlib import contextmanager
from pathlib import Path
from time import monotonic

from PySide6.QtCore import (
    QCoreApplication,
    QEvent,
    QObject,
    QPoint,
    QSize,
    QStandardPaths,
    Qt,
    QUrl,
)
from PySide6.QtGui import QGuiApplication, QKeyEvent
from PySide6.QtQuick import QQuickItem
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QSignalSpy, QTest
from pytestqt.exceptions import TimeoutError as QtTimeout

import wordkeep.qt
from wordkeep.agent.access import AgentSettings
from wordkeep.application import Preferences
from wordkeep.qt.shell import Desktop

QML = Path(wordkeep.qt.__file__).with_name("qml")
ARTIFACTS = Path(os.environ.get("WORDKEEP_E2E_ARTIFACTS", "build/e2e")).resolve()


def application():
    """创建使用非原生对话框的测试应用。"""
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


def available_port():
    """为测试窗口选一个系统分配的本机端口，避开开发中应用的默认地址。"""
    with socket.create_server(("127.0.0.1", 0)) as listener:
        return listener.getsockname()[1]


@contextmanager
def launch(qtbot, root: Path, name: str):
    """在隔离目录中打开窗口，失败时保存操作步骤和截图。"""
    app = QGuiApplication.instance()
    profile = root / "profile"
    if not (profile / "agent.json").exists():
        AgentSettings(port=available_port()).save(profile)
    desktop = Desktop(app, Preferences(profile), QML)
    ui = Window(qtbot, desktop, root, name)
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
    """为 Qt Quick 主窗口提供可见控件定位和用户输入。"""

    def __init__(self, qtbot, desktop, root, name):
        """绑定桌面宿主并设置本次测试的现场目录。"""
        self.qtbot = qtbot
        self.desktop = desktop
        self.root = root
        self.artifacts = ARTIFACTS / name
        self.steps = []
        self.start = monotonic()

    @property
    def window(self):
        """当前主窗口。"""
        return self.desktop.window

    @property
    def work(self):
        """主窗口使用的工作台视图。"""
        return self.desktop.controller

    def step(self, text):
        """记录操作与相对启动时间。"""
        self.steps.append(f"{monotonic() - self.start:6.2f}s  {text}")

    def capture(self, name):
        """保存当前窗口图像。"""
        self.artifacts.mkdir(parents=True, exist_ok=True)
        if not self.window.grabWindow().save(str(self.artifacts / f"{name}.png")):
            raise OSError(f"无法保存截图 {name}")

    def checkpoint(self, name):
        """记录流程节点，按环境设置选择是否保存截图。"""
        self.step(name)
        if os.environ.get("WORDKEEP_E2E_SCREENSHOTS") == "1":
            self.capture(name)

    def failure(self, trace):
        """保存失败时的状态和异常。"""
        self.artifacts.mkdir(parents=True, exist_ok=True)
        if self.window and self.work:
            self.step(
                f"状态 {self.work.state['status']}  错误 {self.work.state['error']}"
            )
            try:
                self.capture("failure")
            except Exception:
                trace += traceback.format_exc()
        log = self.artifacts / "failure.log"
        log.write_text("\n".join(self.steps) + "\n" + trace, encoding="utf-8")
        print(f"\n失败现场 {log}", file=sys.stderr)

    def wait(self, condition, description, timeout=10):
        """交给 pytest-qt 等待跨对象的状态条件，业务错误立即中止。"""
        self.step(description)

        def finished():
            return bool((self.work and self.work.state["error"]) or condition())

        try:
            self.qtbot.waitUntil(finished, timeout=timeout * 1000)
        except QtTimeout as error:
            raise AssertionError(f"{description}超时") from error
        if self.work and self.work.state["error"]:
            raise AssertionError(self.work.state["error"])

    def frame(self):
        """在读取布局坐标前确认 Qt 已提交这一帧。"""
        window = self.window
        with self.qtbot.waitSignal(window.afterFrameEnd):
            window.update()

    def resize(self, width, height):
        """确认内容区域已采用目标尺寸，并完成该尺寸下的布局。"""
        size = QSize(width, height)
        self.window.resize(size)
        self.wait(
            lambda: self.window.contentItem().size().toSize() == size,
            f"窗口调整至 {width} × {height}",
        )
        self.frame()

    def ready(self):
        """等待前台任务与所有预览交付完成。"""
        self.wait(
            lambda: not self.work.state["busy"] and self.work.studio.idle,
            "等待后台任务完成",
            timeout=90,
        )

    def item(self, name):
        """在对象树和可视树中按名称查找控件。"""
        item = self.window.findChild(QQuickItem, name)
        if item is None:
            # 通过可视树查找 Repeater 创建的控件。
            stack = [self.window.contentItem()]
            while stack:
                candidate = stack.pop()
                if candidate.objectName() == name:
                    return candidate
                stack.extend(candidate.childItems())
            raise AssertionError(f"找不到控件 {name}")
        return item

    def click(self, name):
        """等待控件可用后点击其中心。"""
        self.step(f"点击 {name}")
        self.frame()
        item = self.item(name)
        self.wait(lambda: item.isVisible() and item.isEnabled(), f"等待 {name} 可用")
        pos = item.mapToScene(item.boundingRect().center()).toPoint()
        if not self.window.contentItem().boundingRect().contains(pos):
            raise AssertionError(f"{name} 位于窗口之外 {pos}")
        # 点击仍经过窗口命中测试。输入框等没有 clicked 信号的控件由用例核对结果。
        clicked = QSignalSpy(item.clicked) if hasattr(item, "clicked") else None
        self.step(f"{name} 窗口坐标 ({pos.x()}, {pos.y()})")
        QTest.mouseClick(self.window, Qt.LeftButton, Qt.NoModifier, pos)
        if clicked is not None and clicked.count() != 1:
            raise AssertionError(f"{name} 收到 {clicked.count()} 次点击，预期 1 次")

    def key(self, name, key, text=""):
        """向目标控件投递一次完整按键。"""
        # 文件选择器关闭后可能仍持有系统焦点，将按键直接交给目标控件。
        item = self.item(name)
        self.step(f"{name} 按键 {key.name}")
        for event in (QEvent.KeyPress, QEvent.KeyRelease):
            QCoreApplication.sendEvent(item, QKeyEvent(event, key, Qt.NoModifier, text))

    def choose(self, name, prefix):
        """按名称选择下拉选项。"""
        self.click(name)
        for letter in prefix:
            self.key(name, Qt.Key(ord(letter.upper())), letter)
        self.key(name, Qt.Key_Return)
        self.wait(
            lambda: self.item(name).property("currentText") == prefix, f"选择 {prefix}"
        )

    def file(self, button, dialog_name, filename):
        """使用实际文件对话框，将选定文件重定向至临时目录。"""
        path = self.root / filename
        url = QUrl.fromLocalFile(str(path))
        dialog = self.window.findChild(QObject, dialog_name)
        if dialog is None:
            raise AssertionError(f"找不到文件对话框 {dialog_name}")

        # 保存按钮打开对话框前会填写默认路径，在显示前切到测试目录。
        def select():
            if dialog.property("selectedFile") != url:
                dialog.setProperty("selectedFile", url)

        if button in ("importPosts", "appendFile", "replaceFiles"):
            select()
        else:
            dialog.selectedFileChanged.connect(select)
        try:
            self.click(button)
            self.wait(lambda: dialog.property("visible"), f"打开 {dialog_name}")
        finally:
            if button not in ("importPosts", "appendFile", "replaceFiles"):
                dialog.selectedFileChanged.disconnect(select)
        self.step(f"确认文件 {filename}")
        if dialog.property("selectedFile") != url:
            raise AssertionError(f"文件选择错误 {dialog.property('selectedFile')}")
        dialog.accept()
        self.wait(lambda: not dialog.property("visible"), f"关闭 {dialog_name}")
        self.ready()
        if not path.is_file():
            raise AssertionError(f"未找到文件 {filename}")
        return path

    def scroll_to_keywords(self):
        """滚动年度回顾至关键词区域。"""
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
