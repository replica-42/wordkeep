"""Read the saved values through a new Python process and a new Qt application."""

import sys
from pathlib import Path

from ui import application, launch

if __name__ == "__main__":
    app = application()
    with launch(app, Path(sys.argv[1]), "test_settings_survive_restart") as ui:
        ui.click("openSettings")
        ui.checkpoint("reopened")
        for name, expected in (("minimumOccurrences", 3), ("analysisBatch", 31)):
            actual = ui.item(name).property("value")
            if actual != expected:
                raise AssertionError(f"{name}: {actual} != {expected}")
