"""为工作区和渲染测试提供文章、字体及模型资源。"""

import shutil
from pathlib import Path

import pytest


@pytest.fixture(scope="session")
def qapp():
    """让 pytest-qt 和 Qt Quick 共用一个配置好的 QGuiApplication。"""
    from tests.qt.ui import application

    return application()


@pytest.fixture
def make_article(tmp_path):
    """按文件名构造文章快照，文件解析由导入测试单独验证。"""
    from wordkeep.domain.sources import Document, DocumentOrigin
    from wordkeep.engines.analysis import Post

    def create(text, name="随笔.txt"):
        return Document(Post(name, text), DocumentOrigin(tmp_path / name), title=name)

    return create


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
