"""在 Qt 应用内注册阅读字体，供界面、关键词测量和分享卡共用。"""

import logging
from functools import cache
from pathlib import Path

from PySide6.QtGui import QFont, QFontDatabase

_FONT = Path(__file__).resolve().parents[1] / "assets/fonts/SourceHanSerifCN-VF.ttf"
_FALLBACKS = ("Songti SC", "Noto Serif CJK SC", "SimSun", "Georgia")


@cache
def reading_family() -> str:
    """在创建 Qt 应用后注册一次字体，采用当前平台返回的本地化族名。"""
    font_id = QFontDatabase.addApplicationFont(str(_FONT))
    if font_id >= 0:
        families = QFontDatabase.applicationFontFamilies(font_id)
        if families:
            return families[0]

    available = set(QFontDatabase.families())
    family = next((name for name in _FALLBACKS if name in available), "serif")
    logging.warning("无法加载阅读字体 %s，改用 %s", _FONT, family)
    return family


def reading_font(size: int, *, bold: bool = False) -> QFont:
    """按像素大小和字重创建与 QML 阅读区同族的绘制字体。"""
    font = QFont(reading_family())
    font.setPixelSize(size)
    font.setBold(bold)
    return font
