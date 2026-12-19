"""将工作台时段、状态和进度转换为界面文案。"""

from collections.abc import Sequence
from typing import Any

from wordkeep.application import Snapshot, Status
from wordkeep.domain.analysis import StaleReason
from wordkeep.domain.sources import Candidate, Scope, Selection
from wordkeep.domain.workspace import SourceKind, Workspace

STALE = {
    StaleReason.WORD_LISTS: "词表已更新",
    StaleReason.PERIOD: "分析范围已更改",
    StaleReason.SETTINGS: "分析设置已更改",
    StaleReason.UNREADABLE: "无法读取分析设置或词表",
}
TASKS = {
    "analyze": "正在准备分词…",
    "annual": "正在整理年度关键词…",
    "import": "正在读取文件…",
    "append": "正在追加文件…",
    "recolor": "正在保持布局换色…",
    "generate": "正在生成词云…",
    "export": "正在按字导出…",
}


def task_state(snapshot: Snapshot, notice: str, error: str) -> dict[str, Any]:
    """为运行、取消、失败及空闲状态生成状态栏内容。"""
    task = snapshot.task
    running = task if task and task.status != Status.WAITING else None
    kind = running.kind if running else ""
    error = error or snapshot.error
    mode, text = "idle", ""
    if snapshot.closing or (running and running.status == Status.CANCELLING):
        mode, text = "cancelling", "正在取消…"
    elif running:
        mode, text = "running", TASKS.get(kind, "正在处理…")
        if running.total:
            title = "正在读取文件" if kind in ("import", "append") else "正在分词"
            text = f"{title} {running.completed:,} / {running.total:,}…"
    elif error:
        mode = "error"
    elif notice:
        mode, text = "notice", notice
    elif snapshot.stale_reason:
        mode, text = "stale", "请重新分析"
    return dict(
        busy=bool(running or snapshot.closing),
        job=kind,
        analysisProgress=running.progress
        if running and running.progress is not None
        else -1.0,
        status=text,
        statusKind=mode,
        error=error,
        cancellable=bool(running and running.cancellable),
    )


def selection_label(selection: Selection) -> tuple[str, str]:
    """返回图表高亮键和时段标题。

    >>> from wordkeep.domain.sources import select_period
    >>> selection_label(select_period(2026, "hour", "0"))
    ('hour:0', '2026 年 00:00–01:00')
    """
    period = selection.period
    day = period.start
    if selection.kind == "month":
        return str(day.month), f"{day.year} 年 {day.month} 月"
    if period.hour is not None:
        hour = period.hour
        return f"hour:{hour}", f"{day.year} 年 {hour:02d}:00–{hour + 1:02d}:00"
    return str(day), str(day)


def document_unit(source: SourceKind, selected: Sequence[Candidate] = ()) -> str:
    """按导入后的来源计数。替换时传入空来源，追加时保留原有来源。

    每个可选文件只需查看首篇原文的来源，记录文件内的各行使用相同单位。

    >>> [document_unit(kind) for kind in ("records", "articles", "mixed")]
    ['条', '篇', '篇']
    """
    if source in ("articles", "mixed"):
        return "篇"
    if any(row.documents[0].origin.line is None for row in selected):
        return "篇"
    return "条" if source == "records" or selected else "篇"


def single_document(work: Workspace) -> bool:
    """只有一篇且没有日期时直接阅读全文，带日期的原文保留筛选列表。"""
    return len(work.documents) == 1 and not work.timeline


def scope_state(snapshot: Snapshot) -> dict[str, Any]:
    """用工作台快照中的范围、日期草稿和图表选择生成标签。"""
    draft, period = snapshot.date_draft, snapshot.period
    years = [str(y) for y in snapshot.years]
    count = 0 if draft else snapshot.scope_count
    review_year = snapshot.review_year or 0
    if draft:
        start, end = draft.start, draft.end
    elif period:
        start, end = str(period.start), str(period.end)
    else:
        start, end = "", ""
    selection = None if draft else snapshot.selection
    full_file = not draft and snapshot.scope is Scope.ALL
    undated = not draft and snapshot.scope is Scope.UNDATED
    bounds = snapshot.date_bounds
    year = start[:4]
    whole_year = year in years and start == f"{year}-01-01" and end == f"{year}-12-31"
    key = label = ""
    if selection:
        key, scope = selection_label(selection)
        label = f"{scope} · {count:,} 条记录"
        if selection.period.start.year != review_year:
            key = ""
    return dict(
        totalPosts=f"{snapshot.total_count:,}",
        scopeCount=f"{count:,}",
        fullFile=full_file,
        undated=undated,
        hasDates=bool(snapshot.dated_count),
        hasUndated=bool(snapshot.undated_count),
        datedCount=f"{snapshot.dated_count:,}",
        undatedCount=f"{snapshot.undated_count:,}",
        firstDate=str(bounds.start) if bounds else "",
        lastDate=str(bounds.end) if bounds else "",
        start=start,
        end=end,
        years=years,
        analysisYear=year if whole_year and not full_file else "",
        reviewYear=str(review_year),
        invalid=bool(draft),
        selectionKey=key,
        selectionLabel=label,
        selectionCalendar=bool(key and selection and selection.period.hour is None),
    )
