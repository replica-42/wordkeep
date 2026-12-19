"""原文的正文、导入来源和可选的当地时间。"""

from dataclasses import dataclass
from datetime import date, time
from pathlib import Path

from wordkeep.engines.analysis import Post


@dataclass(frozen=True, slots=True)
class DocumentOrigin:
    """文件按实际路径与 ZIP 成员定位，逐行记录另存行号和可用的外部标识。"""

    path: Path
    member: str = ""
    line: int | None = None
    external_id: str | None = None

    @property
    def file_key(self) -> tuple[Path, str]:
        """按实际路径和 ZIP 成员定位普通文件，供扫描和提交时统一判重。"""
        return self.path, self.member


@dataclass(frozen=True, slots=True)
class DocumentTime:
    """原文当地的日期和可选时刻。raw 保留文件中的时间格式和时区偏移。"""

    day: date
    clock: time | None = None
    raw: str = ""

    @property
    def display(self) -> str:
        """优先展示导入时的原文时间，手动构造时按已有精度输出。"""
        if self.raw:
            return self.raw
        return f"{self.day} {self.clock}" if self.clock is not None else str(self.day)


@dataclass(frozen=True, slots=True)
class Document:
    """一篇原文只持有一个 Post。来源、标题和日期独立，分词只读取 post。

    >>> origin = DocumentOrigin(Path("随笔.md"))
    >>> note = Document(Post("1", "读书"), origin, title="随笔")
    >>> note.label, note.timestamp is None
    ('随笔', True)
    >>> stamp = DocumentTime(date(2026, 3, 1), time(0))
    >>> stamp.display
    '2026-03-01 00:00:00'
    """

    post: Post
    origin: DocumentOrigin
    title: str | None = None
    timestamp: DocumentTime | None = None
    location: str = ""

    @property
    def label(self) -> str:
        """原文片段优先显示标题，其次显示日期或来源文件名。"""
        if self.title:
            return self.title
        return str(self.timestamp.day) if self.timestamp else self.origin.path.name

    def require_time(self) -> DocumentTime:
        """时间线等仅接收有日期原文的入口使用此方法取得时间。"""
        if self.timestamp is None:
            raise ValueError("原文缺少日期")
        return self.timestamp
