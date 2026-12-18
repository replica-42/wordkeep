"""在独立解释器内确认基础设施可单独导入和读取资源。"""

import subprocess
import sys


def test_infrastructure_imports_and_reads_without_upper_layers(tmp_path):
    script = """
import importlib
import pkgutil
import sys
from pathlib import Path

import wordkeep.infrastructure as infra
for module in pkgutil.walk_packages(infra.__path__, infra.__name__ + "."):
    importlib.import_module(module.name)

from wordkeep.infrastructure.imports import iter_records
from wordkeep.infrastructure.models import model_home
from wordkeep.infrastructure.storage import WordListFiles
from wordkeep.infrastructure.system import profile_directory

source = Path("notes.jsonl")
source.write_text('{"created_at":"2025-01-01","text":"读书"}', encoding="utf-8")
record, = iter_records(source)
assert record.text == "读书" and record.identifier is None
assert WordListFiles(Path("lists")).read() == ("", "")
assert model_home().is_absolute()
assert profile_directory().name == "Wordkeep"
foreign = {name for name in sys.modules if name.startswith("wordkeep.")
           and name != infra.__name__ and not name.startswith(infra.__name__ + ".")}
assert not foreign, foreign
assert {"PySide6", "executorch", "torch", "hanlp"}.isdisjoint(sys.modules)
"""
    subprocess.run([sys.executable, "-I", "-B", "-c", script], cwd=tmp_path, check=True)
