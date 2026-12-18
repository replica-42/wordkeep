"""为集成测试定位本地模型资源。"""

from pathlib import Path

import pytest


@pytest.fixture
def model_home():
    home = Path(__file__).resolve().parents[3] / "resources/hanlp"
    if not (home / "executorch/encode.pte").is_file():
        pytest.skip("Install the local inference model for integration tests")
    return home
