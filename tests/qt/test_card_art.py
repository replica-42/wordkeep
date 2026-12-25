"""检查年度回顾与分享卡的实际断行，以及插画给动态文字预留的区域。"""

from dataclasses import replace
from datetime import date, time

import pytest
from PySide6.QtCore import QSize
from PySide6.QtGui import QColor, QImage, QTextDocument

from wordkeep.domain.sources import AnnualSummary, DocumentTime
from wordkeep.engines.analysis import Term
from wordkeep.qt.adapters import narrative, reading_font
from wordkeep.qt.adapters.card_art import CARD_THEMES, PAPER


def _story_lines(summary, term, width, size):
    """按回顾栏或成品的实际字号排版，读出 Qt 选取的断行位置。"""
    card = CARD_THEMES[0] if size == 39 else None
    document = QTextDocument()
    document.setDefaultFont(reading_font(size))
    document.setDocumentMargin(0)
    document.setTextWidth(width)
    document.setHtml(narrative(summary, "我" if card else "你", term, card=card))
    document.size()  # 触发 Qt 排版。
    layout = document.begin().layout()
    plain = document.toPlainText()
    lines = []
    for index in range(layout.lineCount()):
        line = layout.lineAt(index)
        start = line.textStart()
        text = plain[start : start + line.textLength()]
        lines.append(text.replace("\u2060", "").strip())
    return lines


@pytest.mark.parametrize(
    "width,size", [(302, 18), (420, 18), (684, 22), (780, 22), (756, 39)]
)
def test_narrative_wraps_phrases(qapp, make_article, width, size):
    """保护短语和统计量，窄栏也给较长的关键词句留下断行位置。"""
    note = make_article("朋友")
    records = tuple(
        replace(note, timestamp=DocumentTime(date(2026, month, day)))
        for month in (3, 4)
        for day in range(1, 5)
    )
    term = Term("朋友", 8, 8, frozenset(), ())
    summary = AnnualSummary.for_year(2026, records)
    lines = _story_lines(summary, term, width, size)
    assert any("8 条记录。" in line for line in lines)
    assert any("3 月最多，" in line for line in lines)
    assert any("「朋友」出现在" in line for line in lines)
    assert lines[-1].endswith("8 条原文中。")

    stamp = DocumentTime(date(2026, 5, 9), time(23, 30))
    timed = AnnualSummary.for_year(2026, (replace(note, timestamp=stamp),))
    lines = _story_lines(
        timed, Term("夏天的图书馆", 1, 1, frozenset(), ()), width, size
    )
    for phrase in (
        "记录最集中的时段是",
        "晚上 11 点到午夜。",
        "「夏天的图书馆」出现在",
    ):
        assert any(phrase in line for line in lines)
    assert lines[-1].endswith("1 条原文中。")


@pytest.mark.parametrize("theme", CARD_THEMES, ids=lambda theme: theme.key)
def test_share_card_text_areas(theme):
    """年度统计、最长摘句和日期所在区域均应保留统一纸色。"""
    background = theme.background()
    assert background.size() == QSize(900, 1350)
    blank = QImage(background.size(), background.format())
    blank.fill(QColor(PAPER))
    assert background != blank
    for area in ((0, 0, 900, 600), (72, 600, 444, 256), (72, 856, 166, 54)):
        assert background.copy(*area) == blank.copy(*area)
