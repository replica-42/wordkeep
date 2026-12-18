"""为词云和预览测试提供统一的字体文件及渲染参数。"""

import shutil
from pathlib import Path

import pytest


@pytest.fixture
def font_path(tmp_path):
    from wordcloud.wordcloud import FONT_PATH

    target = tmp_path / "字体 Resources" / "custom.ttf"
    target.parent.mkdir()
    shutil.copyfile(FONT_PATH, target)
    return target


@pytest.fixture
def cloud_options():
    return dict(
        width=1920,
        height=1080,
        max_words=400,
        colormap="ocean",
        scale=1,
        background_color="white",
        prefer_horizontal=1,
    )


@pytest.fixture
def model_home():
    home = Path(__file__).resolve().parents[1] / "resources/hanlp"
    if not (home / "executorch/encode.pte").is_file():
        pytest.skip("Install the local inference model for integration tests")
    return home
