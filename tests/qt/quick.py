"""在独立进程中为 Qt Quick Test 提供真实工作台和临时用户目录。"""

import re
import sys
from pathlib import Path

from PySide6.QtCore import QObject, Slot
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlEngine
from PySide6.QtQuickTest import QUICK_TEST_MAIN_WITH_SETUP
from PySide6.QtTest import QTest

from wordkeep.application import Preferences
from wordkeep.qt.viewmodels import Workbench


class Setup(QObject):
    """每个 QML 文件使用独立的工作台，不启动推理和本机服务。"""

    @Slot(QQmlEngine)
    def qmlEngineAvailable(self, engine):
        """在加载组件前注入与正式窗口相同的视图模型。"""
        self.work = Workbench(Preferences(profile))
        engine.rootContext().setContextProperty("workbench", self.work)
        engine.rootContext().setContextProperty("testHost", self)

    @Slot()
    def resetSettings(self):
        """每个场景独立加载设置，清空前一场景的确认框和草稿。"""
        self.work.settings.open(0)

    @Slot()
    def captureFailure(self):
        """按函数和数据行保留截图，避免不同尺寸的现场相互覆盖。"""
        if not QTest.currentTestFailed():
            return
        case = QTest.currentTestFunction()
        tag = QTest.currentDataTag()
        name = re.sub(r"[^\w-]+", "-", f"{case}-{tag}" if tag else case)
        for window in QGuiApplication.topLevelWindows():
            if window.isVisible() and hasattr(window, "grabWindow"):
                window.grabWindow().save(str(output / f"failure-{name}.png"))
                break

    @Slot()
    def cleanupTestCase(self):
        """测试结束时释放工作台资源。"""
        self.work.shutdown()


if __name__ == "__main__":
    profile, output, source = map(Path, sys.argv[1:])
    # Windows 离屏运行时标准输出可能为空，让 Qt Test 直接写入报告文件。
    args = [sys.argv[0], "-input", str(source), "-o", str(output / "run.log"), "-v1"]
    sys.exit(QUICK_TEST_MAIN_WITH_SETUP("wordkeep", Setup, args))
