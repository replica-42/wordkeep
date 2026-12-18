"""在新进程与新窗口中读取上次保存的设置。"""

import sys
from pathlib import Path

from tests.e2e.ui import application, launch

if __name__ == "__main__":
    app = application()
    with launch(app, Path(sys.argv[1]), "test_settings_survive_restart") as ui:
        ui.click("openSettings")
        ui.checkpoint("reopened")
        preferences = ui.work.api.preferences
        words = preferences.inputs().lists.words
        if words.dictionary != {"拾言"} or words.stopwords != {"今天"}:
            raise AssertionError("重启后词表与升级前不一致")
        if preferences.log_level() != "INFO":
            raise AssertionError("保存分析设置影响了日志级别")
        for name, expected in (("minimumOccurrences", 5), ("analysisBatch", 15)):
            actual = ui.item(name).property("value")
            if actual != expected:
                raise AssertionError(f"{name}: {actual} != {expected}")
