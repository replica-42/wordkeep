"""按分享卡成品坐标检查每款插画给动态文字预留的区域。"""

import pytest
from PySide6.QtCore import QSize
from PySide6.QtGui import QColor, QImage

from wordkeep.qt.adapters.card_art import CARD_THEMES, PAPER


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
