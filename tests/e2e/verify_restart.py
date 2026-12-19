"""在新进程与新窗口中读取上次保存的设置。"""

import sys
from pathlib import Path

from PySide6.QtQuick import QQuickItem
from PySide6.QtTest import QTest

from tests.qt.ui import QML, application
from wordkeep.application import Preferences
from wordkeep.qt.shell import Desktop

if __name__ == "__main__":
    app = application()
    preferences = Preferences(Path(sys.argv[1]) / "profile")
    desktop = Desktop(app, preferences, QML)
    try:
        if not desktop.open_window() or not QTest.qWaitForWindowExposed(desktop.window):
            raise AssertionError("重启后主窗口未显示")
        desktop.controller.openSettings(0)
        words = preferences.inputs().lists.words
        if words.dictionary != {"拾言"} or words.stopwords != {"今天"}:
            raise AssertionError("重启后词表与升级前不一致")
        if preferences.log_level() != "INFO":
            raise AssertionError("保存分析设置影响了日志级别")
        field = desktop.window.findChild(QQuickItem, "minimumOccurrences")
        actual = field.property("value")
        if actual != 5:
            raise AssertionError(f"重启后的最少出现次数为 {actual}，预期为 5")
    finally:
        desktop.close_window()
