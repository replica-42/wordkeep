"""校验并排列工作区的全部原文，按当前选择派生只读列表。"""

from dataclasses import dataclass, replace
from functools import cached_property
from pathlib import Path

from wordkeep.domain.sources.document import Document
from wordkeep.domain.sources.records import ordered_records
from wordkeep.domain.sources.timeline import (
    AnalysisRange,
    AnalysisScope,
    EmptyPeriodError,
    Scope,
    Selection,
    Timeline,
)


@dataclass(frozen=True)
class DocumentCollection:
    """按本地时间倒序排列有日期的原文，无日期的原文按导入顺序排在其后。

    用 build 校验一批原文。切换筛选时共享完整集合和时间索引，保留图表选择
    的来源，便于区分点击图表与手动输入同一段日期。
    """

    documents: tuple[Document, ...] = ()
    timeline: Timeline | None = None
    article_count: int = 0
    records_path: Path | None = None
    focus: AnalysisScope | Selection = Scope.ALL

    @classmethod
    def build(
        cls, items: tuple[Document, ...], *, previous: DocumentCollection | None = None
    ) -> DocumentCollection:
        """替换时选中全部和最新年份，增删时保留现有范围和仍可用的回顾年份。"""
        identifiers: set[str] = set()
        files: set[tuple[Path, str]] = set()
        texts: set[str] = set()
        paths: set[Path] = set()
        dated, undated = [], []
        for item in items:
            if item.post.id in identifiers:
                raise ValueError("原文标识重复。")
            identifiers.add(item.post.id)
            origin = item.origin
            if origin.line is None:
                key = origin.file_key
                if key in files:
                    raise ValueError("文件已导入，请先移除再添加。")
                if item.post.text in texts:
                    raise ValueError("文章正文重复。")
                files.add(key)
                texts.add(item.post.text)
            else:
                paths.add(origin.path)
            if item.timestamp is None:
                undated.append(item)
            else:
                dated.append(item)

        records = ordered_records(tuple(dated))
        timeline = None
        if records:
            timeline = Timeline(records, records[0].require_time().day.year)
            if (
                previous
                and previous.timeline
                and previous.timeline.year in timeline.years
            ):
                timeline = timeline.for_year(previous.timeline.year)
        return cls(
            documents=records + tuple(undated),
            timeline=timeline,
            article_count=len(files),
            records_path=next(iter(paths)) if not files and len(paths) == 1 else None,
            focus=previous.focus if previous else Scope.ALL,
        )

    @property
    def dated_count(self) -> int:
        """按时间索引取得有日期原文的篇数。"""
        return len(self.timeline.records) if self.timeline else 0

    @property
    def scope(self) -> AnalysisScope | None:
        """空工作区没有分析范围。图表选择与同一日期范围共用分析结果。"""
        if not self.documents:
            return None
        return self.focus.period if isinstance(self.focus, Selection) else self.focus

    @cached_property
    def visible(self) -> tuple[Document, ...]:
        """进度通知、原文查询和分析请求共用一次筛选得到的有序原文。"""
        scope = self.scope
        if scope is Scope.UNDATED:
            return self.documents[self.dated_count :]
        if isinstance(scope, AnalysisRange):
            if not self.timeline:
                return ()
            return tuple(doc for doc in self.timeline.records if scope.includes(doc))
        return self.documents

    def select(self, focus: AnalysisScope | Selection) -> DocumentCollection:
        """手动日期允许空范围，按图表或无日期筛选时要求有可用原文。"""
        if focus == self.focus:
            return self
        updated = replace(self, focus=focus)
        if (
            isinstance(focus, Selection) or focus is Scope.UNDATED
        ) and not updated.visible:
            raise EmptyPeriodError("该范围没有原文")
        return updated

    def remove(self, key: str) -> DocumentCollection:
        """移除指定原文，当前范围变空时回到全部。最后一篇由确认流程清空。"""
        remaining = tuple(doc for doc in self.documents if doc.post.id != key)
        if self.documents and not remaining:
            raise ValueError("移除最后一篇原文需要确认")
        return self._retain(remaining)

    def remove_file(self, path: Path) -> DocumentCollection:
        """按实际路径一次移除整个文件，包括记录文件的所有行或 ZIP 中的全部文章。"""
        return self._retain(tuple(d for d in self.documents if d.origin.path != path))

    def _retain(self, remaining: tuple[Document, ...]) -> DocumentCollection:
        """只重建一次集合，尽量保留当前筛选和回顾年份。"""
        if len(remaining) == len(self.documents):
            return self
        if not remaining:
            return DocumentCollection()
        updated = self.build(remaining, previous=self)
        return updated if updated.visible else updated.select(Scope.ALL)
