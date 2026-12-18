"""用指定的本地资源验证完整模型的加载和推理结果。"""

import os
import shutil
import subprocess
import sys
from dataclasses import replace
from unittest.mock import Mock

import pytest

from wordkeep.engines.analysis import (
    AnalysisConfig,
    AnalysisResult,
    Post,
    Term,
    WordLists,
    analyze,
)
from wordkeep.infrastructure.runtime import AnalysisRunner, load_model
from wordkeep.infrastructure.runtime.model import MODEL_DIRECTORY, REQUIRED_RESOURCES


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


@pytest.mark.integration
def test_reference_terms_sources_and_examples(model_home):
    posts = (
        Post("a", "昨天和朋友去上海图书馆借书，晚上喝咖啡。"),
        Post("b", "今天又和朋友去上海图书馆，买了两杯咖啡。"),
        Post("c", "晚上和朋友在公园散步。"),
    )
    ids = tuple(post.id for post in posts)
    texts = tuple(post.text for post in posts)
    expected = AnalysisResult(
        (
            Term("朋友", 3, 3, frozenset({"pos"}), texts, ids, frozenset(ids)),
            Term(
                "上海图书馆",
                2,
                2,
                frozenset({"dictionary"}),
                texts[:2],
                ids[:2],
                frozenset(ids[:2]),
            ),
            Term(
                "咖啡", 2, 2, frozenset({"pos"}), texts[:2], ids[:2], frozenset(ids[:2])
            ),
        ),
        3,
        3,
    )
    runner = AnalysisRunner(model_home, workers=1)
    lists = WordLists(frozenset({"上海图书馆"}), frozenset({"晚上"}))
    assert runner.analyze(posts, config=AnalysisConfig(), word_lists=lists) == expected


@pytest.mark.integration
def test_whole_words_entities_and_rare_personal_entries(model_home):
    annotator = load_model(model_home)
    texts = [
        "我不喜欢这家餐厅，吃完后不舒服。",
        "望远镜观测星云，露营归来很惬意，烘焙和潜水让我满足。",
        "网页链接，真的喜欢咖啡和编程，猫在窗边，我很累。",
        "很可爱，我爱编程。",
    ]
    posts = [Post(str(i), text) for i, text in enumerate(texts * 2)]
    posts.append(Post("rare", "今天读了再见菈菈，喜欢伶。"))
    lists = WordLists(
        frozenset(("再见菈菈", "伶", "不喜欢", "不舒服", "猫", "累", "爱")),
        frozenset(("网页链接", "真的")),
    )
    result = analyze(posts, AnalysisConfig(), word_lists=lists, annotator=annotator)
    freq = result.frequencies
    assert (
        set(
            (
                "望远镜 星云 露营 惬意 烘焙 潜水 满足 咖啡 编程 "
                "不喜欢 不舒服 猫 累 再见菈菈 伶 爱 可爱"
            ).split()
        )
        <= freq.keys()
    )
    assert not {"网页链接", "网页", "链接", "真的", "舒服"} & freq.keys()
    assert (freq["喜欢"], freq["再见菈菈"], freq["可爱"], freq["爱"]) == (3, 1, 2, 2)
    short, place, mixed = annotator.annotate(
        ["在", "马化腾在深圳。", "OpenAI 在 New York 开会。"], frozenset({"New York"})
    )
    assert [t.text for t in short.tokens] == ["在"]
    assert [(e.text, e.label) for e in place.entities] == [
        ("马化腾", "PERSON"),
        ("深圳", "GPE"),
    ]
    assert any(t.text == "New York" for t in mixed.tokens)
    assert all(mixed.text[t.start : t.end] == t.text for t in mixed.tokens)


@pytest.mark.integration
def test_long_sentences_keep_offsets_across_encoder_and_tagger_windows(model_home):
    model = load_model(model_home)
    lengths = (400, 396, 392, 388, 384, 380, 376, 372, 1024, 2500)
    texts = [("行路晓月独自" * 420)[:length] for length in lengths]
    tagged = model.annotate(texts, frozenset())
    assert ["".join(t.text for t in row.tokens) for row in tagged] == texts
    pattern = "马化腾在深圳参加会议，李明今天从上海坐高铁到北京，下午去清华大学看展览，"
    assert model.tag_window_size == 4096
    for size in (5000, 8000):
        text = (pattern * 230)[:size]
        tagger = Mock(wraps=model.tagger)
        (row,) = replace(model, tagger=tagger).annotate([text], frozenset())
        assert "".join(t.text for t in row.tokens) == text
        words = len(row.tokens)
        assert words > 512
        assert (words > 4096) == (size == 8000)
        sizes = [
            int(n)
            for call in tagger.execute.call_args_list
            for n in call.args[0][1].sum(axis=1)
        ]
        assert sizes == [min(4096, words - i) for i in range(0, words, 4096)]


@pytest.mark.integration
def test_relocated_readonly_resources_use_installed_package_offline(
    tmp_path, model_home
):
    home = tmp_path / "应用 Resources"
    model = home / MODEL_DIRECTORY
    model.mkdir(parents=True)
    for name in REQUIRED_RESOURCES:
        shutil.copyfile(model_home / MODEL_DIRECTORY / name, model / name)
    entries = [home, model, *model.iterdir()]
    before = {path: path.stat().st_mtime_ns for path in entries}
    script = """
import sys, socket
from pathlib import Path
from wordkeep.infrastructure.runtime import load_model
assert 'executorch.runtime' not in sys.modules
def deny(*args, **kwargs):
    raise AssertionError('unexpected network access')
socket.socket.connect = socket.socket.connect_ex = socket.create_connection = deny
model = load_model(Path(sys.argv[1]))
row, = model.annotate(["我不太喜欢这个剧情。"], frozenset())
assert "这个" in [t.text for t in row.tokens]
assert all(row.text[t.start:t.end] == t.text for t in row.tokens)
assert {"hanlp","torch","transformers","PySide6","wordcloud"}.isdisjoint(sys.modules)
"""
    try:
        for path in reversed(entries):
            path.chmod(0o555 if path.is_dir() else 0o444)
        subprocess.run(
            [sys.executable, "-I", "-B", "-c", script, str(home)],
            cwd=tmp_path,
            check=True,
        )
        assert {path: path.stat().st_mtime_ns for path in entries} == before
    finally:
        for path in entries:
            path.chmod(0o755 if path.is_dir() else 0o644)
