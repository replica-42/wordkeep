"""验证根项目桌面入口可以独立启动。"""

import os
import subprocess
import sys

from wordkeep.application import Preferences
from wordkeep.application.cloud import SavedLayout, WorkspaceStore
from wordkeep.domain.cloud import TextMaskSettings


def test_root_entrypoint(tmp_path, font_path):
    """新进程启动时恢复文字蒙版，首屏显示前的试排也应写入用户日志。"""
    Preferences(tmp_path).set_log_level("INFO")
    mask = TextMaskSettings("PrivateMask", font_path, 480, 300)
    WorkspaceStore(tmp_path).save(SavedLayout(mask=mask), "mask")
    script = """
import runpy
import sys
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtQuick import QQuickItem

sys.modules["wordkeep_qt"] = None
sys.modules["wordkeep_backend"] = None
event_loop = QGuiApplication.exec
def check_window():
    windows=[w for w in QGuiApplication.topLevelWindows() if w.isVisible()]
    if not windows or not windows[0].findChild(QQuickItem,"importPosts"):
        QGuiApplication.exit(2)
        return
    QGuiApplication.exit(0)

def run():
    window = next(w for w in QGuiApplication.topLevelWindows() if w.isVisible())
    window.afterFrameEnd.connect(check_window, Qt.QueuedConnection)
    window.update()
    return event_loop()

with (
    patch("wordkeep.infrastructure.system.profile_directory",
          return_value=Path(sys.argv[1])),
    patch.object(QGuiApplication,"exec",new=staticmethod(run)),
):
    runpy.run_module("wordkeep",run_name="__main__")
"""
    subprocess.run(
        [sys.executable, "-c", script, str(tmp_path)],
        env={
            **os.environ,
            "QT_QPA_PLATFORM": "offscreen",
            "QT_QUICK_BACKEND": "software",
        },
        check=True,
        timeout=90,
    )
    log = (tmp_path / "wordkeep.log").read_text(encoding="utf-8")
    assert "文字蒙版 画布=480x300" in log and "字号试排=" in log
    assert mask.text not in log and str(font_path) not in log
