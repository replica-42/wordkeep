"""Local model integration with a relocated, read-only application resource bundle."""

import json
import os
import shutil
import subprocess
import sys

import pytest

from wordkeep_backend import AnalysisConfig, load_config
from wordkeep_backend.core.hanlp_backend import (
    MODEL_DIRECTORY,
    REQUIRED_RESOURCES,
    HanLPAnnotator,
)


@pytest.fixture
def model_config(tmp_path, analysis_options):
    return AnalysisConfig(
        tmp_path / "hanlp",
        tmp_path / "stopwords.txt",
        tmp_path / "dict.txt",
        **analysis_options,
    )


def test_missing_model_fails_without_changing_environment(model_config, monkeypatch):
    config = model_config
    monkeypatch.setenv("HANLP_HOME", "unchanged")
    with pytest.raises(FileNotFoundError, match="encode.pte"):
        HanLPAnnotator(config)
    assert os.environ["HANLP_HOME"] == "unchanged"


@pytest.mark.integration
def test_relocated_readonly_resources_use_installed_package_offline(
    tmp_path, app_config_path
):
    source_config = load_config(app_config_path)
    if not (source_config.hanlp_home / MODEL_DIRECTORY / "encode.pte").is_file():
        pytest.skip("application model resources are not installed")
    bundle = tmp_path / "应用 Resources"
    bundle.mkdir()
    shutil.copy2(app_config_path, bundle / "config.json")
    shutil.copytree(app_config_path.parent / "data", bundle / "data")
    shutil.copytree(
        source_config.hanlp_home / MODEL_DIRECTORY,
        bundle / "data/hanlp" / MODEL_DIRECTORY,
    )
    payload = json.loads((bundle / "config.json").read_text(encoding="utf-8"))
    payload["analysis"]["hanlp_home"] = "data/hanlp"
    (bundle / "config.json").write_text(json.dumps(payload), encoding="utf-8")
    config = load_config(bundle / "config.json")
    config.dictionary_path.write_text(
        "再见菈菈\n伶\n不喜欢\n不舒服\n猫\n累\n爱\n", encoding="utf-8"
    )
    config.stopwords_path.write_text("网页链接\n真的\n看完\n", encoding="utf-8")
    entries = list(bundle.rglob("*")) + [bundle]
    for path in entries:
        path.chmod(0o555 if path.is_dir() else 0o444)
    before = {
        str(p.relative_to(bundle)): (p.stat().st_size, p.stat().st_mtime_ns)
        for p in bundle.rglob("*")
        if p.is_file()
    }
    environment = os.environ.copy()
    environment.pop("PYTHONPATH", None)
    environment.update(
        HANLP_HOME=str(tmp_path / "unrelated-home"),
        HF_HUB_OFFLINE="1",
        TRANSFORMERS_OFFLINE="1",
        PYTHONDONTWRITEBYTECODE="1",
        PYTHONIOENCODING="utf-8",
    )
    script = """
import json
import os
import socket
import sys
from pathlib import Path

def deny_network(*args, **kwargs):
    raise AssertionError("resource loading must not access the network")
socket.socket.connect = deny_network
socket.socket.connect_ex = deny_network
socket.create_connection = deny_network

from wordkeep_backend import AnalysisConfig, Post, TextAnalyzer, load_config
assert "executorch.runtime" not in sys.modules
config_path = Path(sys.argv[1])
config = load_config(config_path)
received = json.loads(config_path.read_text(encoding="utf-8"))["analysis"]
assert AnalysisConfig.from_mapping(received, base_dir=config_path.parent) == config
analyzer = TextAnalyzer(config)
texts = [
    "我不喜欢这家餐厅，吃完后不舒服。",
    "望远镜观测星云，露营归来很惬意，烘焙和潜水让我满足。",
    "网页链接，真的喜欢咖啡和编程，猫在窗边，我很累。",
    "很可爱，我爱编程。",
]
posts = [Post(str(i), text) for i, text in enumerate(texts * 2)]
posts.append(Post("rare", "今天读了再见菈菈，喜欢伶。"))
result = analyzer.analyze(posts)
assert os.environ["HANLP_HOME"] != str(config.hanlp_home)
assert {"hanlp", "torch", "transformers"}.isdisjoint(sys.modules)
annotation = analyzer._annotator.annotate(["我不太喜欢这个剧情。"], frozenset())[0]
assert "这个" in [t.text for t in annotation.tokens]
assert all(annotation.text[t.start:t.end] == t.text for t in annotation.tokens)
mixed = analyzer._annotator.annotate(
    ["在", "马化腾在深圳。", "OpenAI 在 New York 开会。"], frozenset({"New York"})
)
assert [t.text for t in mixed[0].tokens] == ["在"]
assert [(e.text, e.label) for e in mixed[1].entities] == [
    ("马化腾", "PERSON"), ("深圳", "GPE")
]
assert any(t.text == "New York" for t in mixed[2].tokens)
long_text = ("行路晓月独自" * 180)[:1024]
long = analyzer._annotator.annotate([long_text], frozenset())[0]
assert "".join(t.text for t in long.tokens) == long_text
# Exercise the tagging limit with a group of sentences and a single long sentence.
lengths = (400, 396, 392, 388, 384, 380, 376, 372, 2500)
tagging_inputs = [("行路晓月独自" * 420)[:length] for length in lengths]
tagged = analyzer._annotator.annotate(tagging_inputs, frozenset())
assert [
    "".join(token.text for token in annotation.tokens) for annotation in tagged
] == tagging_inputs

annotator = analyzer._annotator
tag_batch = annotator._tag_batch
chunk_sizes = []

def observe_tagging(chunks):
    chunk_sizes.extend(len(chunk) for chunk in chunks)
    return tag_batch(chunks)

annotator._tag_batch = observe_tagging
limit = annotator._tag_window_size
pattern = "马化腾在深圳参加会议，李明今天从上海坐高铁到北京，下午去清华大学看展览，"
for size in (5000, 8000):
    text = (pattern * 230)[:size]
    chunk_sizes.clear()
    annotation, = annotator.annotate([text], frozenset())
    assert "".join(token.text for token in annotation.tokens) == text
    words = len(annotation.tokens)
    assert words > 512
    assert (words > 4096) == (size == 8000)
    assert chunk_sizes == [min(limit, words - i) for i in range(0, words, limit)]
from importlib.metadata import distribution
editable = json.loads(distribution("wordkeep-backend").read_text("direct_url.json"))
assert editable["dir_info"]["editable"] is True
print(json.dumps(result.frequencies, ensure_ascii=False))
"""
    try:
        completed = subprocess.run(
            [sys.executable, "-c", script, str(bundle / "config.json")],
            cwd=tmp_path,
            env=environment,
            capture_output=True,
            encoding="utf-8",
            check=True,
            timeout=120,
        )
        after = {
            str(p.relative_to(bundle)): (p.stat().st_size, p.stat().st_mtime_ns)
            for p in bundle.rglob("*")
            if p.is_file()
        }
        assert after == before
    finally:
        for path in entries:
            path.chmod(0o755 if path.is_dir() else 0o644)
    frequencies = json.loads(completed.stdout.splitlines()[-1])
    assert {
        "望远镜",
        "星云",
        "露营",
        "惬意",
        "烘焙",
        "潜水",
        "满足",
        "咖啡",
        "编程",
        "不喜欢",
        "不舒服",
        "猫",
        "累",
        "再见菈菈",
        "伶",
        "爱",
        "可爱",
    } <= frequencies.keys()
    assert not {"网页链接", "网页", "链接", "真的", "舒服"} & frequencies.keys()
    assert frequencies["喜欢"] == 3
    assert frequencies["再见菈菈"] == 1
    assert frequencies["可爱"] == 2
    assert frequencies["爱"] == 2


@pytest.mark.parametrize(
    "missing",
    [
        "tokenizer.json",
        "characters.json",
    ],
)
def test_missing_support_resource_fails_before_runtime_load(
    model_config, monkeypatch, missing
):
    config = model_config
    for name in REQUIRED_RESOURCES:
        if name != missing:
            path = config.hanlp_home / MODEL_DIRECTORY / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()

    monkeypatch.setitem(sys.modules, "executorch.runtime", None)
    with pytest.raises(FileNotFoundError, match="resource is missing"):
        HanLPAnnotator(config)
