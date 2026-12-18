"""设置页的草稿、离开确认与本地文档入口。"""

import logging
from typing import Any

from PySide6.QtCore import Property, QObject, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices

from wordkeep.application import Status, WorkbenchAPI
from wordkeep.application.settings import WordListChanged, WordListEditor
from wordkeep.domain.wordlists import Membership
from wordkeep.qt.adapters import LINKS, license_files, product_info

SECTIONS = ("分析设置", "个人词典", "停用词", "应用维护", "关于")
LOG_LEVELS = (
    ("错误", "ERROR"),
    ("警告（默认）", "WARNING"),
    ("信息", "INFO"),
    ("调试", "DEBUG"),
)


class SettingsSession(QObject):
    """设置分区、整表编辑和退出确认的界面会话。"""

    changed = Signal()
    layoutReset = Signal()
    cacheCleared = Signal()
    closed = Signal()
    quitRequested = Signal()
    closeCancelled = Signal()
    uninstallRequested = Signal()

    def __init__(
        self, api: WorkbenchAPI, parent: QObject, *, can_uninstall: bool = False
    ) -> None:
        """使用当前工作台的偏好设置，按宿主能力显示卸载入口。"""
        super().__init__(parent)
        self.api = api
        self.preferences = api.preferences
        self.can_uninstall = can_uninstall
        self.section = 0
        self.pending: int | None = None
        self.saved: dict[str, Any] = {}
        self.draft: dict[str, Any] = {}
        self.editor: WordListEditor | None = None
        self.prompt: dict[str, Any] = {}
        self.notice = self.error = self.cleanup = ""

    @property
    def dirty(self) -> bool:
        """词表只由整表编辑器持有草稿，其他设置与打开时的值比较。"""
        return self.editor.dirty if self.editor else self.draft != self.saved

    @property
    def confirming(self) -> bool:
        """是否正在确认离开、移动词语或重新载入词表。"""
        return self.pending is not None or bool(self.prompt)

    @Property(dict, notify=changed)
    def state(self) -> dict[str, Any]:
        """返回设置控件值、待保存状态与确认提示。"""
        text = self.editor.text if self.editor else ""
        return dict(
            section=self.section,
            prompt=self.prompt or self._navigation_prompt(),
            cleanup=self.cleanup,
            sections=list(SECTIONS),
            draft=dict(text=text) if self.editor else dict(self.draft),
            pending=self.pending is not None,
            dirty=self.dirty,
            count=len({line.strip() for line in text.splitlines() if line.strip()}),
            profile=str(self.preferences.profile),
            canUninstall=self.can_uninstall,
            levels=[dict(label=label, value=value) for label, value in LOG_LEVELS],
            notice=self.notice,
            error=self.error,
        )

    def open(self, section: int) -> None:
        """读取指定设置分区并建立编辑基准。"""
        self._load(section)

    def _load(self, section: int) -> None:
        """切换设置分区时清空旧草稿状态，载入目标分区的已保存值。"""
        self.keepEditing()
        self.section = section
        self.notice = self.error = self.cleanup = ""
        self.editor = None
        self.prompt = {}
        self.saved = {}
        try:
            if section == 0:
                inputs = self.preferences.inputs()
                self.saved = dict(
                    batch=inputs.batch_size, minimum=inputs.config.min_occurrences
                )
            elif section == 3:
                self.saved = dict(level=self.preferences.log_level())
            elif section in (1, 2):
                kind = Membership.DICTIONARY if section == 1 else Membership.STOPWORDS
                self.editor = self.api.edit_word_list(kind)
                current = self.api.workspace.inputs
                if current and current.lists.duplicates:
                    self.cleanup = (
                        f"两份词表中有 {len(current.lists.duplicates)} 个重复词，"
                        "保存时可清理。"
                    )
        except (OSError, ValueError) as error:
            self.error = str(error)
        self.draft = dict(self.saved)
        self.changed.emit()

    @Slot(str, "QVariant")
    def edit(self, key: str, value: str | int | float) -> None:
        """记录单项输入，保存操作由用户单独发起。"""
        if self.prompt:
            return
        if key in ("batch", "minimum"):
            value = int(value)
        if key == "text" and self.editor:
            self.editor.text = str(value)
        elif key in self.draft and self.draft[key] != value:
            self.draft[key] = value
        else:
            return
        self.notice = self.error = ""
        self.changed.emit()

    def _navigation_prompt(self) -> dict[str, Any]:
        """有待执行的跳转时，生成保存或放弃当前改动的确认内容。"""
        if self.pending is None:
            return {}
        return dict(
            title=f"「{SECTIONS[self.section]}」有未保存的修改",
            message="是否保存当前修改后继续？",
            other="放弃改动",
            action="discard",
        )

    @Slot(int)
    def navigate(self, section: int) -> None:
        """切换分区，负一返回工作台，负二请求关闭窗口。"""
        if section == self.section or self.prompt or self.pending is not None:
            return
        if self.dirty:
            self.pending = section
            self.changed.emit()
        else:
            self._follow(section)

    def _follow(self, section: int) -> None:
        """继续此前请求的分区切换、关闭设置页或退出应用。"""
        self.pending = None
        self.editor = None
        self.draft = dict(self.saved)
        self.changed.emit()
        if section in (-1, -2):
            (self.closed if section == -1 else self.quitRequested).emit()
        else:
            self._load(section)

    @Slot()
    def keepEditing(self) -> None:
        """取消离开或关闭请求并保留当前输入。"""
        cancelled_close = self.pending == -2
        if self.pending is None:
            return
        self.pending = None
        if cancelled_close:
            self.closeCancelled.emit()
        self.changed.emit()

    @Slot()
    def save(self) -> None:
        """写入当前分区，需要确认时先展示改动。"""
        if not self.prompt and (self.dirty or self.cleanup):
            self._save()

    @Slot(str)
    def resolvePrompt(self, action: str) -> None:
        """根据用户选择保存、放弃、重新加载或继续编辑。"""
        prompt, self.prompt = self.prompt, {}
        if action == "save":
            if prompt.get("action") == "reload":
                self._load(self.section)
            else:
                self._save(confirm=bool(self.editor and self.editor.review))
        elif action == "discard" and self.pending is not None:
            self._follow(self.pending)
        else:
            if self.editor:
                self.editor.cancel()
            self.keepEditing()
            self.changed.emit()

    def _save(self, *, confirm: bool = False) -> None:
        """提交当前分区的改动，遇到词表冲突或跨表移动时保留草稿等待处理。"""
        self.notice = self.error = ""
        try:
            if self.editor:
                if self.editor.save(confirm=confirm) is None:
                    review = self.editor.review
                    assert review
                    messages = []
                    if review.moves:
                        messages.append(
                            f"将从另一份词表移入 {len(review.moves)} 个词，"
                            f"包括「{sorted(review.moves)[0]}」。"
                        )
                    if review.duplicates:
                        messages.append(f"将清理 {len(review.duplicates)} 个重复词。")
                    self.prompt = dict(
                        title="确认词表改动",
                        message="".join(messages),
                        accept="确认保存",
                    )
                    self.changed.emit()
                    return
                self.cleanup = ""
            elif self.section == 0:
                self.preferences.set_analysis(
                    self.draft["batch"], self.draft["minimum"]
                )
                self.api.refresh_inputs()
            elif self.section == 3:
                level = self.draft["level"]
                self.preferences.set_log_level(level)
                logging.getLogger().setLevel(level)
            self.saved = dict(self.draft)
            self.notice = "词表已保存。" if self.editor else "设置已保存。"
        except WordListChanged:
            self.prompt = dict(
                title="词表已在其他地方修改",
                message="重新加载会放弃本次编辑，读取磁盘上的最新词表。",
                accept="重新加载",
                cancel="继续编辑",
                action="reload",
            )
        except (OSError, ValueError) as error:
            self.error = str(error)
            self.keepEditing()
        self.changed.emit()
        if not self.prompt and not self.error and self.pending is not None:
            self._follow(self.pending)

    @Slot()
    def resetLayout(self) -> None:
        """恢复当前窗口的默认分栏比例。"""
        self.layoutReset.emit()
        self.notice = "已恢复默认面板布局。"
        self.changed.emit()

    @Slot()
    def clearCache(self) -> None:
        """释放工作台的分析缓存和模型。"""
        if self.api.clear_cache().status != Status.SUCCEEDED:
            return
        self.cacheCleared.emit()
        self.notice = "缓存已清理。"
        self.changed.emit()

    @Slot()
    def openProfile(self) -> None:
        """使用系统文件管理器打开当前用户目录。"""
        if not QDesktopServices.openUrl(
            QUrl.fromLocalFile(str(self.preferences.profile))
        ):
            self.error = "无法打开应用数据目录。"
            self.changed.emit()

    @Slot(result="QVariantMap")
    def aboutInfo(self) -> dict[str, Any]:
        """返回关于页的版本、平台、链接和许可名称。"""
        return product_info()

    @Slot(str, result=str)
    def licenseText(self, name: str) -> str:
        """按显示名称读取本地许可正文。"""
        path = license_files().get(name)
        if path:
            try:
                return path.read_text(encoding="utf-8").strip()
            except OSError, UnicodeError:
                pass
        return "无法读取许可文件，请前往项目主页查看。"

    @Slot(str, result=bool)
    def openSupport(self, key: str) -> bool:
        """打开预设的项目支持链接。"""
        return key in LINKS and QDesktopServices.openUrl(QUrl(LINKS[key][2]))

    @Slot()
    def uninstall(self) -> None:
        """确认卸载后通知桌面宿主。"""
        if self.can_uninstall and self.section == 3 and not self.dirty:
            self.uninstallRequested.emit()

    def uninstall_failed(self, error: str) -> None:
        """将宿主报告的卸载失败原因显示在维护页。"""
        self.notice = ""
        self.error = error
        self.changed.emit()
