"""验证模型资源的定位、完整性和加载时机。"""

import os
import sys
from pathlib import Path

import pytest

from wordkeep.infrastructure.models import (
    MODEL_DIRECTORY,
    REQUIRED_RESOURCES,
    load_model,
    model_home,
)


def test_default_model_path_is_independent_of_working_directory(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert model_home() == Path(__file__).resolve().parents[3] / "resources/hanlp"


def test_hanlp_requires_an_absolute_model_directory():
    with pytest.raises(ValueError, match="absolute Path"):
        load_model(Path("resources/hanlp"))


@pytest.mark.parametrize("missing", REQUIRED_RESOURCES)
def test_missing_support_resource_fails_before_runtime_load(
    tmp_path, monkeypatch, missing
):
    for name in REQUIRED_RESOURCES:
        if name != missing:
            path = tmp_path / MODEL_DIRECTORY / name
            path.parent.mkdir(exist_ok=True)
            path.touch()
    monkeypatch.setenv("HANLP_HOME", "unchanged")
    monkeypatch.setitem(sys.modules, "executorch.runtime", None)
    with pytest.raises(FileNotFoundError, match=missing):
        load_model(tmp_path)
    assert os.environ["HANLP_HOME"] == "unchanged"
