"""设置页的草稿、离开确认与本地文档入口。"""

import logging
from dataclasses import dataclass
from typing import Any, Literal

from PySide6.QtCore import Property, QObject, QUrl, QUrlQuery, Signal, Slot
from PySide6.QtGui import QDesktopServices, QGuiApplication

from wordkeep.application import Status, WorkbenchAPI
from wordkeep.application.settings import WordListChanged, WordListEditor
from wordkeep.domain.wordlists import Membership, parse_word_list
from wordkeep.qt.adapters import FEEDBACK_EMAIL, LINKS, license_files, product_info

SECTIONS = ("分析设置", "个人词典", "停用词", "应用维护", "Agent 连接", "关于")
LOG_LEVELS = (
    ("错误", "ERROR"),
    ("警告（默认）", "WARNING"),
    ("信息", "INFO"),
    ("调试", "DEBUG"),
)


@dataclass(slots=True)
class OptionDraft:
    """一次只编辑一个设置值，保存后用当前值更新比较基准。"""

    key: str
    saved: int | str
    value: int | str

    @property
    def dirty(self) -> bool:
        """当前值是否已修改。"""
        return self.saved != self.value


@dataclass(frozen=True, slots=True)
class Confirmation:
    """等待用户选择的唯一事项，保留保存成功后要前往的页面或关闭请求。"""

    kind: Literal["leave", "review", "reload"]
    destination: int | None = None


BACK = -1
QUIT = -2


class SettingsSession(QObject):
    """选项离开时确认，词表仅在编辑态显式保存，离开即丢弃本次输入。"""

    changed = Signal()
    layoutReset = Signal()
    cacheCleared = Signal()
    closed = Signal()
    quitRequested = Signal()
    closeCancelled = Signal()

    def __init__(self, api: WorkbenchAPI, parent: QObject) -> None:
        """使用当前工作台的偏好设置初始化设置页。"""
        super().__init__(parent)
        self.api = api
        self.preferences = api.preferences
        self.section = 0
        self._draft: OptionDraft | WordListEditor | None = None
        self._editing_words = False
        self._confirmation: Confirmation | None = None
        self.notice = self.error = ""

    @property
    def dirty(self) -> bool:
        """设置和整表编辑器各自比较草稿与打开时的值。"""
        return self._draft is not None and self._draft.dirty

    @property
    def needs_confirmation(self) -> bool:
        """只有普通设置在离开前询问是否保存。"""
        return isinstance(self._draft, OptionDraft) and self.dirty

    @property
    def confirming(self) -> bool:
        """是否正在等待用户决定保存、移词或重新加载。"""
        return self._confirmation is not None

    @Property(dict, notify=changed)
    def state(self) -> dict[str, Any]:
        """按当前草稿生成控件值和提示，所有确认文案均按需生成。"""
        draft = self._draft
        values: dict[str, Any] = {}
        cleanup = ""
        words: list[str] = []
        if isinstance(draft, WordListEditor):
            if self._editing_words:
                values["text"] = draft.text
            else:
                words = sorted(parse_word_list(draft.text))
            if draft.duplicate_count:
                cleanup = (
                    f"两份词表中有 {draft.duplicate_count} 个重复词，保存时可清理。"
                )
        elif isinstance(draft, OptionDraft):
            values[draft.key] = draft.value
        text = values.get("text", "")
        return dict(
            section=self.section,
            prompt=self._prompt(),
            cleanup=cleanup,
            sections=list(SECTIONS),
            draft=values,
            dirty=self.dirty,
            editingWords=self._editing_words,
            canEditWords=isinstance(draft, WordListEditor),
            words=words,
            count=len(words)
            if not self._editing_words
            else len({line.strip() for line in text.splitlines() if line.strip()}),
            profile=str(self.preferences.profile),
            levels=[dict(label=label, value=value) for label, value in LOG_LEVELS],
            notice=self.notice,
            error=self.error,
        )

    def open(self, section: int) -> None:
        """打开分区，只加载本次要编辑的值。"""
        self.section = section
        self._editing_words = False
        self.notice = self.error = ""
        self._confirmation = None
        self._draft = None
        try:
            if section == 0:
                minimum = self.preferences.inputs().config.min_occurrences
                self._draft = OptionDraft("minimum", minimum, minimum)
            elif section == 3:
                level = self.preferences.log_level()
                self._draft = OptionDraft("level", level, level)
            elif section in (1, 2):
                kind = Membership.DICTIONARY if section == 1 else Membership.STOPWORDS
                self._draft = self.api.edit_word_list(kind)
        except (OSError, ValueError) as error:
            self.error = str(error)
        self.changed.emit()

    @Slot()
    def beginWordEdit(self) -> None:
        """从当前显示的词表进入编辑态。"""
        if isinstance(self._draft, WordListEditor) and not self.confirming:
            self._editing_words = True
            self.notice = ""
            self.changed.emit()

    @Slot()
    def cancelWordEdit(self) -> None:
        """放弃当前输入，重新读取已保存的词表。"""
        if self._editing_words and not self.confirming:
            self.open(self.section)

    @Slot(str, "QVariant")
    def edit(self, key: str, value: str | int | float) -> None:
        """确认期间保持原草稿，避免确认内容与实际提交内容不同。"""
        draft = self._draft
        if self.confirming:
            return
        if isinstance(draft, WordListEditor) and key == "text" and self._editing_words:
            draft.text = str(value)
        elif isinstance(draft, OptionDraft) and key == draft.key:
            draft.value = int(value) if key == "minimum" else str(value)
        else:
            return
        self.notice = self.error = ""
        self.changed.emit()

    def _prompt(self) -> dict[str, Any]:
        """根据当前确认事项和编辑器中的词表变更生成对话框。"""
        pending = self._confirmation
        if pending is None:
            return {}
        if pending.kind == "leave":
            return dict(
                title=f"「{SECTIONS[self.section]}」有未保存的修改",
                message="是否保存当前修改后继续？",
                other="放弃改动",
                action="discard",
            )
        if pending.kind == "reload":
            return dict(
                title="词表已在其他地方修改",
                message="重新加载会放弃本次编辑，读取磁盘上的最新词表。",
                accept="重新加载",
                cancel="继续编辑",
                action="reload",
            )
        assert isinstance(self._draft, WordListEditor) and self._draft.review
        review = self._draft.review
        messages = []
        if review.moves:
            messages.append(
                f"将从另一份词表移入 {len(review.moves)} 个词，"
                f"包括「{min(review.moves)}」。"
            )
        if review.duplicates:
            messages.append(f"将清理 {len(review.duplicates)} 个重复词。")
        return dict(title="确认词表改动", message="".join(messages), accept="确认保存")

    @Slot(int)
    def navigate(self, section: int) -> None:
        """切换分区、返回工作台或关闭窗口，待保存时记住目标。"""
        if section == self.section or self.confirming:
            return
        if self.needs_confirmation:
            self._confirmation = Confirmation("leave", section)
            self.changed.emit()
        else:
            self._finish(section)

    def _finish(self, destination: int | None) -> None:
        """一次完成当前操作。只有成功保存或放弃后才继续离开。"""
        self._confirmation = None
        if destination is None:
            self.changed.emit()
        elif destination in (BACK, QUIT):
            self._draft = None
            self._editing_words = False
            self.changed.emit()
            (self.closed if destination == BACK else self.quitRequested).emit()
        else:
            self.open(destination)

    def _stay(self, destination: int | None) -> None:
        """撤销本次跳转和退出，保留可继续编辑的草稿。"""
        self._confirmation = None
        if isinstance(self._draft, WordListEditor):
            self._draft.cancel()
        if destination == QUIT:
            self.closeCancelled.emit()
        self.changed.emit()

    @Slot()
    def save(self) -> None:
        """写入当前分区，允许直接保存历史重复词的清理结果。"""
        if isinstance(self._draft, WordListEditor) and not self._editing_words:
            return
        cleanup = (
            isinstance(self._draft, WordListEditor) and self._draft.duplicate_count
        )
        if not self.confirming and (self.dirty or cleanup):
            self._save(None)

    @Slot(str)
    def resolvePrompt(self, action: str) -> None:
        """只处理当前确认允许的操作，词表二次确认沿用同一个跳转目标。"""
        pending = self._confirmation
        if not pending:
            return
        if action == "cancel":
            self._stay(pending.destination)
        elif action == "discard" and pending.kind == "leave":
            self._finish(pending.destination)
        elif action == "save":
            if pending.kind == "reload":
                self._stay(pending.destination)
                self.open(self.section)
            else:
                self._save(pending.destination, confirm=pending.kind == "review")

    def _save(self, destination: int | None, *, confirm: bool = False) -> None:
        """提交一次修改，失败时保留输入，待确认时保留原目标。"""
        self.notice = self.error = ""
        draft = self._draft
        self._confirmation = None
        try:
            if isinstance(draft, WordListEditor):
                if draft.save(confirm=confirm) is None:
                    self._confirmation = Confirmation("review", destination)
                    self.changed.emit()
                    return
                self._editing_words = False
                self.notice = "词表已保存。"
            elif isinstance(draft, OptionDraft):
                if draft.key == "minimum":
                    op = self.api.set_analysis_settings(
                        int(draft.value), from_settings=True
                    )
                    # 设置已写入时，已有词频可能仍在后台按新门槛汇总。
                    if op.status not in (Status.SUCCEEDED, Status.RUNNING):
                        self.error = (
                            op.error or "无法保存分析设置，请检查最少出现次数。"
                        )
                        self._stay(destination)
                        return
                else:
                    level = str(draft.value)
                    self.preferences.set_log_level(level)
                    logging.getLogger().setLevel(level)
                draft.saved = draft.value
                self.notice = "设置已保存。"
        except WordListChanged:
            self._confirmation = Confirmation("reload", destination)
            self.changed.emit()
            return
        except (OSError, ValueError) as error:
            self.error = str(error)
            self._stay(destination)
            return
        self._finish(destination)

    @Slot()
    def resetLayout(self) -> None:
        """恢复当前窗口的默认分栏比例。"""
        self.layoutReset.emit()
        self.notice = "已恢复默认面板布局。"
        self.changed.emit()

    @Slot()
    def clearCache(self) -> None:
        """释放工作台的分析缓存、字形和模型。"""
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
        """打开预设的支持链接。邮件主题带上关于页的版本和平台，正文由用户填写。"""
        if key not in LINKS:
            return False
        url = QUrl(LINKS[key][2])
        if key == "email":
            info = self.aboutInfo()
            query = QUrlQuery()
            query.addQueryItem(
                "subject", f"拾言反馈 · {info['version']} · {info['platform']}"
            )
            url.setQuery(query)
        return QDesktopServices.openUrl(url)

    @Slot()
    def copyFeedbackEmail(self) -> None:
        """复制纯邮箱地址，方便用户在其他邮件应用中填写收件人。"""
        QGuiApplication.clipboard().setText(FEEDBACK_EMAIL)
