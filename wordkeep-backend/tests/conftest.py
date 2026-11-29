import json
from pathlib import Path

import pytest


@pytest.fixture(scope="session")
def project_root(pytestconfig) -> Path:
    return pytestconfig.rootpath


@pytest.fixture
def analysis_options():
    return {
        "batch_size": 32,
        "min_word_length": 2,
        "min_occurrences": 2,
        "max_examples": 3,
    }


@pytest.fixture
def cloud_options():
    return {
        "width": 1920,
        "height": 1080,
        "max_words": 400,
        "colormap": "ocean",
        "scale": 1,
        "background_color": "white",
        "prefer_horizontal": 1,
    }


@pytest.fixture
def app_config_path(tmp_path, project_root, analysis_options, cloud_options):
    root = tmp_path / "resources"
    (root / "data").mkdir(parents=True)
    for name in ("dict.txt", "stopwords.txt"):
        (root / "data" / name).write_text("", encoding="utf-8")
    payload = {
        "analysis": {
            "hanlp_home": str(project_root / "data/hanlp"),
            "dictionary_path": "data/dict.txt",
            "stopwords_path": "data/stopwords.txt",
            **analysis_options,
        },
        "wordcloud": cloud_options,
    }
    path = root / "config.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path
