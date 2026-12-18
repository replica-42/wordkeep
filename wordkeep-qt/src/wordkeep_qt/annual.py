"""Annual statistics, keyword placement and PNG share-card rendering."""

import math
import re
from calendar import monthrange
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from html import escape
from pathlib import Path
from random import Random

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
from wordkeep_backend import Term

from .posts import AnalysisRange, BlogPost

ASSETS = Path(__file__).with_name("assets")
HEAT_COLORS = ("#e7eeeb", "#d2ddc8", "#aec6a8", "#72957a", "#386348")
GREEN = "#28573f"
READING_FAMILIES = ("Songti SC", "Noto Serif CJK SC", "SimSun", "Georgia")


def reading_font(size: int, *, bold: bool = False) -> QFont:
    font = QFont()
    font.setFamilies([*READING_FAMILIES, "serif"])
    font.setPixelSize(size)
    font.setBold(bold)
    return font


def reading_family() -> str:
    families = set(QFontDatabase.families())
    return next((name for name in READING_FAMILIES if name in families), "serif")


@dataclass(frozen=True, slots=True)
class Selection:
    key: str
    label: str
    posts: tuple[BlogPost, ...]
    period: AnalysisRange


class Summary:
    def __init__(self, posts: tuple[BlogPost, ...]) -> None:
        self.total = len(posts)
        self.days: dict[date, list[BlogPost]] = defaultdict(list)
        self.months: list[list[BlogPost]] = [[] for _ in range(12)]
        self.hours: list[list[BlogPost]] = [[] for _ in range(24)]
        for entry in posts:
            self.days[entry.day].append(entry)
            self.months[entry.day.month - 1].append(entry)
            if entry.local_time is not None:
                self.hours[entry.local_time.hour].append(entry)

    def select_period(self, year: int, kind: str, key: str) -> Selection | None:
        index = int(key) if key.isdecimal() else -1
        if kind == "day":
            day = date.fromisoformat(key)
            key = str(day)
            posts = self.days.get(day)
            period = AnalysisRange(day, day)
            label = key
        elif kind == "month" and 1 <= index <= 12:
            key = str(index)
            posts = self.months[index - 1]
            last = monthrange(year, index)[1]
            period = AnalysisRange(date(year, index, 1), date(year, index, last))
            label = f"{year} 年 {index} 月"
        elif kind == "hour" and 0 <= index < 24:
            key = f"hour:{index}"
            posts = self.hours[index]
            period = AnalysisRange(date(year, 1, 1), date(year, 12, 31), index)
            label = f"{year} 年 {index:02d}:00–{index + 1:02d}:00"
        else:
            return None
        if not posts:
            return None
        return Selection(key, label, tuple(posts), period)

    @staticmethod
    def busiest(groups: Sequence[Sequence[BlogPost]]) -> int | None:
        index = max(range(len(groups)), key=lambda i: len(groups[i]))
        return index if groups[index] else None

    def story(
        self, subject: str, term: Term | None = None, *, card: bool = False
    ) -> str:
        def emphasize(text: str, tone: str = "") -> str:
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

        days = emphasize(f"{len(self.days):,} 天")
        total = emphasize(f"{self.total:,} 条", "total")
        story = f"这一年，{subject}在 {days}里留下了 {total}记录。"
        month = self.busiest(self.months)
        hour = self.busiest(self.hours)
        if month is not None and sum(bool(group) for group in self.months) > 1:
            label_month = emphasize(f"{month + 1} 月")
            peak = emphasize(f"{len(self.months[month]):,} 条")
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


def calendar(year: int, summary: Summary) -> dict:
    start, end = date(year, 1, 1), date(year + 1, 1, 1)
    offset = start.weekday()
    days, months = [], []
    peak = max(1, max(map(len, summary.days.values()), default=0))
    for index in range((end - start).days):
        day = start + timedelta(days=index)
        column, row = divmod(index + offset, 7)
        count = len(summary.days.get(day, ()))
        days.append(
            dict(
                day=day.isoformat(),
                month=day.month,
                column=column,
                row=row,
                count=count,
                color=HEAT_COLORS[math.ceil(4 * count / peak)],
                label=f"{day} · {count:,} 条记录",
            )
        )
        if day.day == 1:
            months.append(
                dict(
                    month=day.month,
                    column=column,
                    count=len(summary.months[day.month - 1]),
                )
            )
    return dict(
        colors=list(HEAT_COLORS),
        weeks=math.ceil((len(days) + offset) / 7),
        days=days,
        months=months,
        hours=[len(group) for group in summary.hours],
        peak=summary.busiest(summary.hours),
    )


def keyword_layout(terms: Sequence[Term]) -> dict:
    if not terms:
        return dict(width=460, height=132, words=[])
    # Place at most 24 words using measured ink bounds in a fixed coordinate system.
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


def excerpt_choices(posts: tuple[BlogPost, ...], term: Term | None) -> list[dict]:
    choices = []
    for entry in posts:
        if term and entry.post.id not in term.post_ids:
            continue
        text = entry.post.text
        sentences = re.split(r"(?<=[。！？!?])|[\r\n]+", text)
        word = term.text if term else ""
        sentence = next(
            (s.strip() for s in sentences if s.strip() and word in s), text.strip()
        )
        start = max(0, min(sentence.find(word) - 20, len(sentence) - 72))
        quote = sentence[start : start + 72]
        choices.append(
            dict(
                day=str(entry.day),
                text=text,
                quote=quote,
                label=f"{entry.day}　{quote[:30]}",
            )
        )
    return choices


def render_card(
    year: int, summary: Summary, term: Term | None, quote: str = "", day: str = ""
) -> QImage:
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
    painter.drawText(QRectF(70, 54, 758, 50), Qt.AlignmentFlag.AlignRight, str(year))
    painter.setFont(reading_font(64, bold=True))
    painter.setPen(QColor("#203a2c"))
    painter.drawText(72, 200, "我的年度回顾")
    painter.translate(72, 252)
    story = QTextDocument()
    story.setDocumentMargin(0)
    story.setDefaultFont(reading_font(39))
    story.setTextWidth(756)
    body = summary.story("我", term, card=True)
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
