"""工作区测试共用的空白环境和跨年记录。"""

from datetime import date, time
from pathlib import Path

import pytest

from wordkeep.domain.analysis import AnalysisInputs
from wordkeep.domain.sources import Document, DocumentOrigin, DocumentTime
from wordkeep.domain.workspace import Workspace
from wordkeep.engines.analysis import AnalysisResult, Post, Term


@pytest.fixture
def work():
    workspace = Workspace()
    workspace.configure(AnalysisInputs())
    return workspace


@pytest.fixture
def records():
    def note(line, key, text, day, clock=None):
        origin = DocumentOrigin(Path("记录.jsonl"), line=line)
        return Document(Post(key, text), origin, timestamp=DocumentTime(day, clock))

    return (
        note(1, "a", "去书店看书。", date(2024, 2, 29)),
        note(2, "b", "散步。", date(2024, 2, 29), time(0, 15)),
        note(3, "c", "散步。去书店。", date(2024, 3, 1), time(23, 30)),
        note(4, "d", "看书。", date(2023, 10, 1)),
    )


@pytest.fixture
def result():
    return AnalysisResult((Term("walk", 3, 1, frozenset({"pos"}), ()),), 1, 1)
