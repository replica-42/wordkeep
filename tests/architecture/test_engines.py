"""在独立的 Python 进程中检查两个引擎的导入边界。"""

import subprocess
import sys

import pytest


@pytest.mark.parametrize(
    ("engine", "other"),
    [("analysis", "cloud"), ("cloud", "analysis")],
)
def test_engines_import_independently(tmp_path, engine, other):
    script = """
import importlib
import pkgutil
import sys

engine = importlib.import_module("wordkeep.engines." + sys.argv[1])
for module in pkgutil.walk_packages(engine.__path__, engine.__name__ + "."):
    importlib.import_module(module.name)

forbidden = {
    "wordkeep.engines." + sys.argv[2],
    "wordkeep.application", "wordkeep.domain",
    "wordkeep.qt", "wordkeep_backend", "wordkeep_qt", "PySide6", "executorch",
    "hanlp", "torch", "transformers",
}
if sys.argv[1] == "cloud":
    forbidden.add("wordkeep.infrastructure")
assert forbidden.isdisjoint(sys.modules), forbidden.intersection(sys.modules)
"""
    subprocess.run(
        [sys.executable, "-I", "-B", "-c", script, engine, other],
        cwd=tmp_path,
        check=True,
    )
