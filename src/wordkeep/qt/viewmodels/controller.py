"""连接工作台命令、窗口状态、各视图与退出流程。"""

from pathlib import Path
from sys import platform
from typing import Any

from PySide6.QtCore import Property, QObject, QSettings, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QGuiApplication

from wordkeep.application import (
    Action,
    Interaction,
    Preferences,
    Reason,
    Status,
    WorkbenchAPI,
)
from wordkeep.domain.sources import Scope, select_period
from wordkeep.engines.analysis import AnalysisRunner
from wordkeep.qt.adapters import (
    Dispatcher,
    Images,
    reading_family,
)
from wordkeep.qt.viewmodels.agent import AgentConnection
from wordkeep.qt.viewmodels.presentation import (
    STALE,
    scope_state,
    single_document,
    task_state,
)
from wordkeep.qt.viewmodels.reading import Reading
from wordkeep.qt.viewmodels.settings import SettingsSession
from wordkeep.qt.viewmodels.share import ShareCard
from wordkeep.qt.viewmodels.studio import CloudStudio


class Workbench(Reading):
    """连接单个工作台和主窗口，持有各功能区视图。"""

    changed = Signal()
    resetSplits = Signal()
    closeReady = Signal()
    closeCancelled = Signal()

    def __init__(
        self,
        preferences: Preferences,
        *,
        runner: AnalysisRunner | None = None,
    ) -> None:
        """使用指定用户目录创建工作台，任务回调统一投递到当前线程。"""
        dispatcher = Dispatcher()
        super().__init__(
            WorkbenchAPI(preferences, dispatch=dispatcher.post, runner=runner)
        )
        dispatcher.setParent(self)
        self._geometry = QSettings(
            str(preferences.profile / "settings.ini"), QSettings.Format.IniFormat
        )
        self._last = self.api.snapshot()
        self._review = self.api.workspace.review_result
        self.result_index = 0
        self._error = self._notice = ""
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._clear_notice)
        self._in_settings = False
        self._dialog = False
        self._closing = False
        self.images = Images()
        self._studio = CloudStudio(self.api, self.images, dispatcher)
        self._agent = AgentConnection(self.api, dispatcher, self._studio, self)
        self._agent.feedback.connect(self._notify)
        self._studio.failed.connect(self._report)
        self._studio.applying.connect(self._applying)
        self.settings_session = SettingsSession(self.api, self)
        session = self.settings_session
        session.changed.connect(self._sync_interaction)
        session.closed.connect(self._leave_settings)
        session.layoutReset.connect(self.resetSplits)
        session.cacheCleared.connect(self._studio.clear_cache)
        session.quitRequested.connect(self._quit_after_settings)
        session.closeCancelled.connect(self.closeCancelled)
        self._card = ShareCard(self.api, self.images)
        self._card.saved.connect(self._notify)
        self._studio.saved.connect(self._notify)
        self._unsubscribe = self.api.changed.connect(self._refresh)

    def _refresh(self) -> None:
        """按版本刷新相关视图。进度通知不翻页、不发起新的业务操作。"""
        before = self._last
        after = self.api.snapshot()
        self._last = after
        source = before.revision.source != after.revision.source
        analysis = before.revision.analysis != after.revision.analysis
        year = source or before.review_year != after.review_year
        w = self.api.workspace
        if source:
            self._imports.filesChanged.emit()
            if not after.dated_count:
                self.result_index = 0
        if analysis:
            self.setPicking(False)
            self._documents.close_reader(
                reset_list=source or before.scope != after.scope
            )
            self.details.reset()
            # 追加和移除保留文件页。调用方已确认的移除同步完成，没有等待中的任务。
            keep_files = (
                self.detail_index == 2
                and after.total_count
                and source
                and (
                    before.task.kind in ("append", "remove_file")
                    if before.task
                    else after.total_count < before.total_count
                )
            )
            # 自动汇总期间保留用户正在阅读的页签，手动分析完成才切到词频。
            manual = before.task and before.task.kind == "analyze"
            if not keep_files:
                if manual and after.term_count is not None:
                    self.detail_index = 0
                elif (
                    (before.scope != after.scope and self.detail_index == 2)
                    or not after.total_count
                    or after.missing_count
                ):
                    self.detail_index = 1
            self.termPageChanged.emit()
            self.termChanged.emit()
        elif source and self._documents.file:
            # 文件可包含分析范围之外的原文，移除它们时分析版本会保持不变。
            self._documents.close_reader()
            self.termChanged.emit()
        elif source and (before.total_count == 1 or after.total_count == 1):
            # 无日期筛选下增删有日期的原文，可能在单篇全文和列表之间切换。
            self._documents.changed.emit()
            self._documents.documentChanged.emit()
            self.termChanged.emit()
        if year or self._review is not w.review_result:
            self._review = w.review_result
            self.refresh_annual(year)
            self._card.clear()
        self._imports.refresh()
        self._studio.refresh(after)
        if after.task or source or analysis or after.error:
            self._notice = ""
        if source and before.task and before.task.kind == "append":
            added = after.total_count - before.total_count
            outside = after.outside_after_append(before)
            self._notice = f"已追加 {added:,} 篇"
            if outside:
                self._notice += f"，其中 {outside:,} 篇在当前范围外"
            self._timer.start(5000)
        self.changed.emit()

    def _report(self, message: str) -> None:
        """发布需要用户处理的错误并通知视图刷新。"""
        self._error = message
        self.changed.emit()

    def _notify(self, message: str) -> None:
        """用新提示替换上一条短时反馈，并从头计时三秒。"""
        self._notice = message
        self._timer.start(3000)
        self.changed.emit()

    def _clear_notice(self) -> None:
        """清除短时反馈，让状态栏重新呈现当前任务状态。"""
        self._notice = ""
        self.changed.emit()

    @Property(QObject, constant=True)
    def agent(self) -> AgentConnection:
        """提供本机 Agent 连接设置和服务状态。"""
        return self._agent

    @Property(QObject, constant=True)
    def settings(self) -> SettingsSession:
        """返回本窗口共用的设置会话。"""
        return self.settings_session

    @Property(QObject, constant=True)
    def studio(self) -> CloudStudio:
        """返回词云预览与排版控件的绑定对象。"""
        return self._studio

    @Slot()
    def load_resources(self) -> None:
        """在主窗口就绪后异步加载字体和调色盘。"""
        self._studio.load_resources()
        self._agent.start()

    @Property(str, constant=True)
    def readingFamily(self) -> str:
        """返回界面和分享卡共用的阅读字体族名。"""
        return reading_family()

    @Property(bool, constant=True)
    def macDesktop(self) -> bool:
        """是否使用 macOS 的窗口行为。"""
        return platform == "darwin"

    @Property(str, notify=changed)
    def windowTitle(self) -> str:
        """根据当前文档和设置页生成窗口标题。"""
        if platform != "darwin":
            return "拾言 · Wordkeep"
        context = "设置" if self._in_settings else self.api.snapshot().filename
        return f"{context} — 拾言 Wordkeep" if context else "拾言 Wordkeep"

    @property
    def represented_file(self) -> str:
        """返回 macOS 标题栏关联的来源文件路径。"""
        w = self.api.workspace
        if self._in_settings:
            return ""
        if w.records_path:
            return str(w.records_path)
        if len(w.documents) == 1:
            return str(w.documents[0].origin.path)
        return ""

    @Property(dict, notify=changed)
    def state(self) -> dict[str, Any]:
        """合并业务快照与当前页签、输入草稿和提示。"""
        snapshot = self.api.snapshot()
        scope = scope_state(snapshot)
        count = snapshot.term_count
        return dict(
            **task_state(snapshot, self._notice, self._error),
            **scope,
            single=single_document(self.api.workspace),
            analyzed=count is not None,
            numTerms=f"{count:,}" if count is not None else "—",
            hasTerms=bool(count),
            stale=snapshot.stale_reason is not None,
            staleReason=STALE[snapshot.stale_reason] if snapshot.stale_reason else "",
            settings=snapshot.in_settings,
            filename=snapshot.filename,
            singleRecordFile=self.api.workspace.records_path is not None,
            fileHint=self.represented_file or snapshot.filename,
            canAnalyze=count is None and snapshot.unavailable(Action.ANALYZE) is None,
            canImport=snapshot.unavailable(Action.IMPORT) is None,
            canRemoveFile=snapshot.unavailable(Action.REMOVE_FILE) is None,
            canRemoveDocument=snapshot.unavailable(Action.REMOVE_DOCUMENT) is None,
            canGenerate=snapshot.unavailable(Action.GENERATE) is None,
            canLayout=snapshot.unavailable(Action.LAYOUT) is None,
            canExport=snapshot.exportable,
            detailIndex=self.detail_index,
            resultIndex=self.result_index,
        )

    @Slot()
    def dismissError(self) -> None:
        """关闭当前界面或工作台错误。"""
        self._error = ""
        self.api.dismiss_error()
        self.changed.emit()

    @Slot()
    def cancel(self) -> None:
        """请求取消当前可中断的任务。"""
        self.api.cancel()

    @Slot("QVariantList", result=bool)
    def dropPosts(self, urls: list[QUrl]) -> bool:
        """工作区已有原文时，拖入文件默认追加。"""
        return self.openFiles(urls, bool(self.api.workspace.documents))

    @Slot("QVariantList", bool, result=bool)
    def openFiles(self, urls: list[QUrl], append: bool) -> bool:
        """将本地文件和文件夹交给工作台，返回导入请求是否已受理。"""
        if not all(url.isLocalFile() for url in urls):
            self._report("请选择本地文件或文件夹。")
            return False
        paths = [Path(url.toLocalFile()) for url in urls]
        result = self.api.import_files(paths, append=append)
        return result.status not in (Status.BLOCKED, Status.FAILED)

    @Slot(str, str)
    def draftDates(self, start: str, end: str) -> None:
        """同步尚未提交的日期文本。"""
        self.api.edit_dates(start, end, submit=False)

    @Slot(str, str)
    def setDates(self, start: str, end: str) -> None:
        """输入完成或点击日历时提交日期。"""
        self.api.edit_dates(start, end)

    @Slot(str)
    def setAnalysisYear(self, year: str) -> None:
        """选择左侧分析年份。"""
        self.api.set_year(int(year))

    @Slot()
    def showAllYears(self) -> None:
        """恢复全部内容，包括无日期的原文。"""
        self.api.set_scope(Scope.ALL)

    @Slot()
    def showUndated(self) -> None:
        """只显示和分析没有日期的原文。"""
        self.api.set_scope(Scope.UNDATED)

    @Slot(str)
    def setReviewYear(self, year: str) -> None:
        """切换年度回顾并请求该年关键词。"""
        if self.api.set_review_year(int(year)).status == Status.SUCCEEDED:
            self.analyzeYear()

    @Slot()
    def clearSelection(self) -> None:
        """清除图表选择并回到回顾年份的全年。"""
        self.api.clear_period()

    @Slot(str, str)
    def selectPeriod(self, kind: str, key: str) -> None:
        """选中图表时段，再次点击同一时段回到全年。"""
        timeline = self.api.workspace.timeline
        if not timeline:
            return
        if self.api.workspace.selection == select_period(timeline.year, kind, key):
            self.clearSelection()
        else:
            self.api.set_period(kind, key)

    @Slot(int)
    def setDetailTab(self, index: int) -> None:
        """切换词频、原文和文件页签。"""
        self.detail_index = index
        self.changed.emit()

    @Slot(int)
    def setResultTab(self, index: int) -> None:
        """切换右侧视图，首次进入回顾时请求关键词。"""
        if self.result_index == index or (index and not self.api.workspace.timeline):
            return
        self.closeReader()
        self.result_index = index
        self.changed.emit()
        if index == 1:
            self.analyzeYear()

    @Slot()
    def analyze(self) -> None:
        """分析当前范围，等待日期输入完整后再提交。"""
        self.api.analyze()

    @Slot()
    def analyzeYear(self) -> None:
        """请求当前回顾年份的关键词。"""
        self.api.analyze_year()

    @Slot(str)
    def copy(self, text: str) -> None:
        """将用户选择的内容复制到系统剪贴板。"""
        QGuiApplication.clipboard().setText(text)

    @Property(QObject, constant=True)
    def card(self) -> ShareCard:
        """返回与当前年度回顾关联的分享卡。"""
        return self._card

    @Slot()
    def openShare(self) -> None:
        """按当前阅读中的关键词准备分享卡。"""
        self._card.prepare(self._documents.keyword)

    @Slot(bool)
    def setDialogOpen(self, opened: bool) -> None:
        """通知工作台当前是否有模态预览。"""
        self._dialog = opened
        self._sync_interaction()

    def _applying(self, applying: bool) -> None:
        """在对话框提交操作期间同步工作台的交互限制。"""
        self._sync_interaction(applying)

    def _sync_interaction(self, applying: bool = False) -> None:
        """将设置页、对话框和确认状态合并为工作台的操作条件。"""
        self.api.set_interaction(
            Interaction(
                self._in_settings,
                self._dialog and not applying,
                self.settings_session.confirming,
            )
        )

    @Slot(int)
    def openSettings(self, section: int) -> None:
        """打开指定的设置分区。"""
        if self.api.unavailable(Action.IMPORT):
            return
        self._in_settings = True
        self._sync_interaction()
        self.settings_session.open(section)

    def _leave_settings(self) -> None:
        """返回工作台并解除设置页占用。"""
        self._in_settings = False
        self._sync_interaction()

    @Slot(result="QVariantMap")
    def loadGeometry(self) -> dict[str, object]:
        """从用户目录读取窗口尺寸。"""
        return dict(
            width=self._geometry.value("quick/width", 1440, int),
            height=self._geometry.value("quick/height", 1000, int),
        )

    @Slot(int, int)
    def saveGeometry(self, width: int, height: int) -> None:
        """退出时保存窗口宽高。"""
        self._geometry.setValue("quick/width", width)
        self._geometry.setValue("quick/height", height)
        self._geometry.sync()

    @property
    def awaiting_confirmation(self) -> bool:
        """是否有需要先处理的关闭或替换确认。"""
        return self.api.confirmation not in (None, Reason.IMPORT_REVIEW)

    @Slot(result=bool)
    def requestClose(self) -> bool:
        """处理待保存设置与任务取消，返回窗口能否立即关闭。"""
        previews = self._studio.previews
        if self._closing:
            return self.api.snapshot().task is None and previews.drained
        if self.awaiting_confirmation:
            return False
        if self._in_settings and self.settings_session.needs_confirmation:
            self.settings_session.navigate(-2)
            return False
        if self.api.confirmation == Reason.IMPORT_REVIEW:
            self.api.cancel_import()
        self._agent.stop()
        op = self.api.request_close()
        self._closing = op.status != Status.BLOCKED
        if not self._closing:
            return False

        def done() -> None:
            """前台任务和后台预览都回收后，通知宿主继续关闭窗口。"""
            if op.done and previews.drained:
                QTimer.singleShot(0, self, self.closeReady.emit)

        previews.close(done)
        if op.status == Status.RUNNING:
            op.changed.connect(done)
        return op.status == Status.SUCCEEDED and previews.drained

    def _quit_after_settings(self) -> None:
        """设置页完成保存或放弃改动后，继续处理关闭请求。"""
        if self.requestClose():
            self.closeReady.emit()

    def shutdown(self) -> None:
        """断开订阅并释放后台预览与工作台。"""
        self._agent.stop()
        self._unsubscribe()
        self._timer.stop()
        self._studio.previews.shutdown()
        self.api.shutdown()
