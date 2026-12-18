"""按字体实际尺寸排布年度关键词并绘制分享卡。"""

import math
from collections.abc import Sequence
from html import escape
from pathlib import Path
from random import Random
from typing import Any

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontDatabase,
    QFontMetricsF,
    QImage,
    QPainter,
    QTextBlockFormat,
    QTextCursor,
    QTextDocument,
)

from wordkeep.domain.sources import AnnualSummary
from wordkeep.engines.analysis import Term

ASSETS = Path(__file__).resolve().parents[1] / "assets"
HEAT_COLORS = ("#e7eeeb", "#d2ddc8", "#aec6a8", "#72957a", "#386348")
GREEN = "#28573f"
READING_FAMILIES = ("Songti SC", "Noto Serif CJK SC", "SimSun", "Georgia")


def reading_font(size: int, *, bold: bool = False) -> QFont:
    """按像素大小和字重创建阅读字体。"""
    font = QFont()
    font.setFamilies([*READING_FAMILIES, "serif"])
    font.setPixelSize(size)
    font.setBold(bold)
    return font


def reading_family() -> str:
    """从系统可用字体中选取阅读字体。"""
    families = set(QFontDatabase.families())
    return next((name for name in READING_FAMILIES if name in families), "serif")


def narrative(
    summary: AnnualSummary,
    subject: str,
    term: Term | None = None,
    *,
    card: bool = False,
) -> str:
    """以指定人称组织年度统计，分享卡使用适合导出的字号。"""

    def emphasize(text: str, tone: str = "") -> str:
        """转义动态文本，用对应的字号和颜色突出回顾正文或分享卡中的数据。"""
        if card:
            color = "#804426" if tone == "warm" else "#203a2c"
            size = 53 if tone == "total" else 44
            style = f"color:{color};font-size:{size}px"
        else:
            style = f"color:{GREEN}"
            if tone == "total":
                style += ";font-size:132%"
        label = escape(text).replace(" ", "&nbsp;")
        return f'<strong style="{style}">{label}</strong>'

    days = emphasize(f"{summary.active_days:,} 天")
    total = emphasize(f"{len(summary.records):,} 条", "total")
    story = f"这一年，{subject}在 {days}里留下了 {total}记录。"
    month = summary.peak_month
    hour = summary.peak_hour
    if month is not None:
        label_month = emphasize(f"{month} 月")
        peak = emphasize(f"{summary.months[month - 1]:,} 条")
        story += f"{label_month}最多，有 {peak}。"
    if hour is not None:
        if hour == 23:
            period = "晚上 11 点到午夜"
        elif hour >= 18:
            period = f"晚上 {hour - 12} 点到 {hour - 11} 点"
        elif hour == 0:
            period = "午夜到凌晨 1 点"
        else:
            period = f"{hour} 点到 {hour + 1} 点"
        story += f"记录最集中的时段是 {emphasize(period, 'warm')}。"
    if term:
        word = emphasize(f"「{term.text}」", "warm")
        docs = emphasize(f"{term.document_count:,} 条")
        story += f"{word}出现在 {docs}原文中。"
    return story


def calendar(summary: AnnualSummary) -> dict[str, Any]:
    """将领域层的日历坐标和热度等级映射为图表数据。"""
    days = []
    months = []
    for cell in summary.days:
        day, column, row, count = cell.day, cell.column, cell.row, cell.count
        days.append(
            dict(
                day=day.isoformat(),
                month=day.month,
                column=column,
                row=row,
                count=count,
                color=HEAT_COLORS[cell.level],
                label=f"{day} · {count:,} 条记录",
            )
        )
        if day.day == 1:
            months.append(
                dict(
                    month=day.month,
                    column=column,
                    count=summary.months[day.month - 1],
                )
            )
    return dict(
        colors=list(HEAT_COLORS),
        weeks=summary.weeks,
        days=days,
        months=months,
        hours=list(summary.hours),
        peak=summary.peak_hour,
    )


def keyword_layout(terms: Sequence[Term]) -> dict[str, Any]:
    """按字体实际边界排列年度关键词。"""
    if not terms:
        return dict(width=460, height=132, words=[])
    # 使用实际字形边界排版，按固定坐标系放置最多 24 个词。
    width, padding = 520, 5
    row_limit = max(28, 4 * len(terms))
    positions = sorted(
        (
            (4 * x, 4 * y)
            for y in range(-row_limit, row_limit + 1)
            for x in range(-width // 8, width // 8 + 1)
        ),
        key=lambda point: point[0] ** 2 + (2 * point[1]) ** 2,
    )
    peak = max(1, max(term.occurrences for term in terms))
    random = Random(0)
    taken: list[QRectF] = []
    placed = []
    bounds = QRectF()
    for index, term in enumerate(terms):
        size = round(15 + 28 * math.sqrt(term.occurrences / peak))
        ink = QFontMetricsF(reading_font(size)).tightBoundingRect(term.text)
        while size > 1 and ink.width() > width - 2 * padding:
            size -= 1
            ink = QFontMetricsF(reading_font(size)).tightBoundingRect(term.text)
        slot = QRectF(0, 0, ink.width() + 2 * padding, ink.height() + 2 * padding)
        sx, sy = (random.randint(-72, 72), random.randint(-40, 40)) if index else (0, 0)
        for dx, dy in positions:
            x = sx + dx
            if abs(x) + slot.width() / 2 > width / 2:
                continue
            slot.moveCenter(QPointF(x, sy + dy))
            if not any(slot.intersects(other) for other in taken):
                break
        else:
            slot.moveTopLeft(QPointF(-slot.width() / 2, bounds.bottom()))
        taken.append(slot)
        bounds = bounds.united(slot)
        placed.append((term, size, slot.center()))
    view = QRectF(0, 0, max(460, bounds.width() + 16), max(132, bounds.height() + 16))
    view.moveCenter(bounds.center())
    return dict(
        width=view.width(),
        height=view.height(),
        words=[
            dict(
                word=t.text,
                docs=t.document_count,
                size=size,
                x=center.x() - view.x(),
                y=center.y() - view.y(),
                warm=i % 4 == 3,
            )
            for i, (t, size, center) in enumerate(placed)
        ],
    )


def render_card(
    summary: AnnualSummary, term: Term | None, quote: str = "", day: str = ""
) -> QImage:
    """使用年度摘要、可选关键词和摘句绘制分享卡。"""
    art = QImage(str(ASSETS / "annual-card-background.png"))
    if art.isNull():
        raise ValueError("无法读取分享卡背景。")
    image = art.scaled(
        900,
        1350,
        Qt.AspectRatioMode.IgnoreAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    ).convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    painter.setPen(QColor("#2c4837"))
    font = QFont()
    font.setPixelSize(27)
    painter.setFont(font)
    painter.drawText(72, 91, "拾言 Wordkeep")
    painter.drawText(
        QRectF(70, 54, 758, 50), Qt.AlignmentFlag.AlignRight, str(summary.year)
    )
    painter.setFont(reading_font(64, bold=True))
    painter.setPen(QColor("#203a2c"))
    painter.drawText(72, 200, "我的年度回顾")
    painter.translate(72, 252)
    story = QTextDocument()
    story.setDocumentMargin(0)
    story.setDefaultFont(reading_font(39))
    story.setTextWidth(756)
    body = narrative(summary, "我", term, card=True)
    story.setHtml(f'<p style="color:#39443b">{body}</p>')
    cursor = QTextCursor(story)
    block = cursor.blockFormat()
    block.setLineHeight(64, QTextBlockFormat.LineHeightTypes.FixedHeight.value)
    cursor.setBlockFormat(block)
    painter.save()
    scale = min(1.0, 330 / max(1.0, story.size().height()))
    painter.scale(scale, scale)
    story.drawContents(painter)
    painter.restore()
    if quote:
        painter.translate(0, story.size().height() * scale + 36)
        painter.setPen(QColor("#985736"))
        painter.drawLine(0, 0, 48, 0)
        painter.translate(0, 18)
        excerpt = QTextDocument()
        excerpt.setDocumentMargin(0)
        excerpt.setDefaultFont(reading_font(31))
        excerpt.setTextWidth(444)
        excerpt.setHtml(
            '<p style="color:#203a2c">' + escape(" ".join(quote.split())) + "</p>"
        )
        ratio = min(1.0, 220 / max(1.0, excerpt.size().height()))
        painter.save()
        painter.scale(ratio, ratio)
        excerpt.drawContents(painter)
        painter.restore()
        if day:
            painter.setFont(reading_font(25))
            painter.setPen(QColor("#804426"))
            painter.drawText(0, round(excerpt.size().height() * ratio) + 40, day)
    painter.end()
    return image
