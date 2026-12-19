"""在全新 Python 进程中验证工作区不依赖桌面界面或旧工程。"""

import subprocess
import sys


def test_workspace_boundaries_in_isolated_process(tmp_path):
    script = """
import importlib
import pkgutil
import sys
from pathlib import Path

for name in ("PySide6", "wordkeep_qt", "wordkeep_backend"):
    sys.modules[name] = None

import wordkeep.domain
from wordkeep.domain.workspace import Workspace

for module in pkgutil.walk_packages(wordkeep.domain.__path__, "wordkeep.domain."):
    importlib.import_module(module.name)
forbidden = {
    "wordkeep.infrastructure", "wordkeep.application", "wordkeep.qt",
    "executorch", "torch", "hanlp", "wordcloud", "PIL", "matplotlib",
}
assert forbidden.isdisjoint(sys.modules), forbidden.intersection(sys.modules)

from threading import Event
from wordkeep.application.sources import read_articles
from wordkeep.application.workbench import open_workspace
from wordkeep.application.settings import Preferences

workspace = open_workspace(Preferences(Path.cwd()))
assert isinstance(workspace, Workspace)
path = Path("标题.txt")
path.write_text("正文", encoding="utf-8")
batch = read_articles([path], (), Event(), lambda *_: None)
workspace.append_documents(batch.pick(batch.selected))
assert workspace.request().posts[0].text == "正文"
assert not any(name.startswith("PySide6.") for name in sys.modules)
assert "executorch" not in sys.modules
"""
    subprocess.run([sys.executable, "-I", "-B", "-c", script], cwd=tmp_path, check=True)
