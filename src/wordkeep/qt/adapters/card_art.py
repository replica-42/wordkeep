"""为年度分享卡提供套色版画和对应的文字配色。"""

from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage, qBlue, qGreen, qRed

_ASSETS = Path(__file__).resolve().parents[1] / "assets" / "cards"
PAPER = "#faf9f6"


@dataclass(frozen=True, slots=True)
class CardTheme:
    """插画保留原有套色，文字和摘句分隔线使用主色与强调色。"""

    key: str
    name: str
    primary: str
    accent: str

    def background(self, width: int = 900) -> QImage:
        """统一索引色 PNG 的纸色，缩略图与成图共用同一幅插画。"""
        plate = QImage(str(_ASSETS / f"{self.key}.png"))
        if plate.isNull():
            raise ValueError(f"无法读取「{self.name}」分享卡背景。")
        # 只合并原稿中接近白色的纸面色阶，保留油墨的色相和浓淡。
        paper = QColor(PAPER).rgb()
        for index, color in enumerate(plate.colorTable()):
            if min(qRed(color), qGreen(color), qBlue(color)) >= 236:
                plate.setColor(index, paper)
        return plate.scaledToWidth(width, Qt.TransformationMode.SmoothTransformation)


# 顺序即分享窗口中的展示顺序，首款为每次打开时的默认值。
CARD_THEMES = (
    CardTheme("window", "窗前", "#234b38", "#984629"),
    CardTheme("city", "都市", "#155360", "#a34624"),
    CardTheme("cafe", "街角", "#823b32", "#226158"),
    CardTheme("coast", "海岸", "#1d486b", "#9a4825"),
    CardTheme("ginkgo", "秋日", "#65432b", "#396344"),
    CardTheme("snow", "初雪", "#593955", "#925027"),
)
