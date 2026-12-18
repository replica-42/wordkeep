"""工作区测试共用的空白环境和跨年记录。"""

from datetime import date, time

import pytest

from wordkeep.domain.analysis import AnalysisInputs
from wordkeep.domain.records import Record
from wordkeep.domain.workspace import Workspace
from wordkeep.engines.analysis import AnalysisResult, Post, Term
from wordkeep.infrastructure.analysis_cache import AnalysisCache


@pytest.fixture
def work():
    workspace = Workspace(AnalysisCache())
    workspace.configure(AnalysisInputs())
    return workspace


@pytest.fixture
def records():
    return (
        Record(Post("a", "去书店看书。"), "2024-02-29", date(2024, 2, 29)),
        Record(
            Post("b", "散步。"),
            "2024-02-29T00:15:00+08:00",
            date(2024, 2, 29),
            time(0, 15),
        ),
        Record(
            Post("c", "散步。去书店。"),
            "2024-03-01T23:30",
            date(2024, 3, 1),
            time(23, 30),
        ),
        Record(Post("d", "看书。"), "2023-10-01", date(2023, 10, 1)),
    )


@pytest.fixture
def result():
    return AnalysisResult((Term("walk", 3, 1, frozenset({"pos"}), ()),), 1, 1)
