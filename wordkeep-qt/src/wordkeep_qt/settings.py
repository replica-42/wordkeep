"""Read and write the desktop profile shared with the Electron release."""

import json
import logging
import sys
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import Property, QLockFile, QObject, QSettings, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices
from wordkeep_backend import AnalysisConfig

from .about import LINKS, license_files, product_info
from .storage import atomic_write
from .word_lists import (
    DICTIONARY,
    NAMES,
    STOPWORDS,
    WordListChanged,
    WordListSnapshot,
    WordListStore,
)

SECTIONS = ("分析设置", "个人词典", "停用词", "应用维护", "关于")
LOG_LEVELS = (
    ("错误", "ERROR"),
    ("警告（默认）", "WARNING"),
    ("信息", "INFO"),
    ("调试", "DEBUG"),
)
MODEL_PATH = "data/hanlp"
PANE_NAMES = ("workspace", "review", "cloud")
MAX_SAFE_INTEGER = 2**53 - 1


def resource_root() -> Path:
    if getattr(sys, "frozen", False):
        executable_dir = Path(sys.executable).resolve().parent
        if (
            sys.platform == "darwin"
            and executable_dir.name == "MacOS"
            and executable_dir.parent.name == "Contents"
        ):
            return executable_dir.parent / "Resources/wordkeep-backend"
        return executable_dir / "resources/wordkeep-backend"
    return Path(__file__).resolve().parents[3] / "wordkeep-backend"


class Preferences:
    def __init__(self, profile: Path, legacy_profile: Path | None = None) -> None:
        self.profile = profile.resolve()
        self.profile.mkdir(parents=True, exist_ok=True)
        self.config_path = self.profile / "config.json"
        self.resources = resource_root()
        self.settings = QSettings(
            str(self.profile / "settings.ini"), QSettings.Format.IniFormat
        )
        self.legacy_profile = legacy_profile
        self.word_lists = WordListStore(self.profile / "wordlists")
        self.dictionary = self.word_lists.paths[DICTIONARY]
        self.stopwords = self.word_lists.paths[STOPWORDS]

    def _config(self) -> dict:
        try:
            value = json.loads(self.config_path.read_text(encoding="utf-8-sig"))
        except FileNotFoundError:
            return {}
        if not isinstance(value, dict) or any(
            not isinstance(value.get(key, {}), dict)
            for key in ("analysis", "runtime", "layout")
        ):
            raise ValueError(f"应用配置格式无效：{self.config_path}")
        return value

    def _update(self, section: str, values: dict) -> None:
        lock = QLockFile(str(self.config_path.with_suffix(".lock")))
        if not lock.tryLock(1000):
            raise OSError(f"无法锁定应用配置：{self.config_path}")
        try:
            config = self._config()
            config.setdefault(section, {}).update(values)
            if section == "analysis":
                config[section].pop("dictionary_path", None)
                config[section].pop("stopwords_path", None)
            text = json.dumps(config, ensure_ascii=False, indent=2)
            atomic_write(self.config_path, text + "\n")
        finally:
            lock.unlock()

    def analysis_values(self) -> dict:
        analysis = self._config().get("analysis", {})
        return dict(
            batch=analysis.get("batch_size", 32),
            minimum=analysis.get("min_occurrences", 2),
        )

    def analysis(self) -> AnalysisConfig:
        values = self.analysis_values()
        return AnalysisConfig(
            hanlp_home=self.resources / MODEL_PATH,
            dictionary_path=self.dictionary,
            stopwords_path=self.stopwords,
            batch_size=values["batch"],
            min_word_length=2,
            min_occurrences=values["minimum"],
            max_examples=3,
        )

    def set_analysis(self, batch: int, minimum: int) -> None:
        if (
            type(batch) is not int
            or not 1 <= batch <= MAX_SAFE_INTEGER
            or type(minimum) is not int
            or not 1 <= minimum <= MAX_SAFE_INTEGER
        ):
            raise ValueError("最少出现次数和每批处理句数必须是正整数。")
        self._update("analysis", dict(batch_size=batch, min_occurrences=minimum))

    def log_level(self) -> str:
        level = self._config().get("runtime", {}).get("log_level", "WARNING")
        if level not in tuple(value for _, value in LOG_LEVELS):
            raise ValueError("日志级别无效。")
        return level

    def set_log_level(self, level: str) -> None:
        self._update("runtime", {"log_level": level})

    def split_layout(self, name: str) -> dict:
        layout = self._config().get("layout", {})
        if name in layout:
            ratio = layout[name]
            if type(ratio) in (int, float) and 0 < ratio < 1:
                return {"ratio": ratio}
            return {}
        key = f"quick/splits/{name}"
        legacy = self.settings.value(key)
        if legacy is None and self.legacy_profile is not None:
            previous_settings = QSettings(
                str(self.legacy_profile / "settings.ini"), QSettings.Format.IniFormat
            )
            legacy = previous_settings.value(key)
        return {"legacy": legacy} if legacy is not None else {}

    def set_split(self, name: str, ratio: float | None) -> None:
        if name not in PANE_NAMES or (ratio is not None and not 0 < ratio < 1):
            raise ValueError("分栏比例无效。")
        self._update("layout", {name: ratio})

    def reset_splits(self) -> None:
        self._update("layout", dict.fromkeys(PANE_NAMES))


class SettingsSession(QObject):
    changed = Signal()
    analysisSaved = Signal()
    reanalyzeRequested = Signal()
    wordListRequested = Signal(int)
    wordListsRead = Signal(object)
    layoutReset = Signal()
    cacheClear = Signal()
    closed = Signal()
    quitRequested = Signal()
    closeCancelled = Signal()
    uninstallRequested = Signal()

    def __init__(
        self, preferences: Preferences, parent: QObject, *, can_uninstall: bool = False
    ) -> None:
        super().__init__(parent)
        self.preferences = preferences
        self.can_uninstall = can_uninstall
        self.section = 0
        self.pending: int | None = None
        self.saved: dict = {}
        self.draft: dict = {}
        self._base: WordListSnapshot | None = None
        self._retry: Callable[[], None] | None = None
        self.prompt: dict = {}
        self.notice = ""
        self.error = ""

    @Property(dict, notify=changed)
    def state(self) -> dict:
        text = self.draft.get("text", "")
        return dict(
            section=self.section,
            prompt=self.prompt or self._navigation_prompt(),
            cleanup=self._base.cleanup_note if self._base else "",
            sections=list(SECTIONS),
            draft=dict(self.draft),
            pending=self.pending is not None,
            dirty=self.draft != self.saved,
            count=len({line.strip() for line in text.splitlines() if line.strip()}),
            profile=str(self.preferences.profile),
            canUninstall=self.can_uninstall,
            levels=[dict(label=label, value=value) for label, value in LOG_LEVELS],
            notice=self.notice,
            error=self.error,
        )

    def open(self, section: int, word: str = "") -> None:
        self._load(section)
        if word and self._base is not None and not self.error:
            text = self.draft["text"]
            if word not in {line.strip() for line in text.splitlines()}:
                self.edit(
                    "text",
                    f"{text.rstrip()}\n{word}\n" if text.strip() else f"{word}\n",
                )

    def _load(self, section: int) -> None:
        self.keepEditing()
        self.section = section
        self.notice = self.error = ""
        self._base = None
        self._retry = None
        self.prompt = {}
        self.saved = {}
        try:
            if section == 0:
                self.saved = self.preferences.analysis_values()
            elif section == 3:
                self.saved = dict(level=self.preferences.log_level())
            elif section in (1, 2):
                base = self.preferences.word_lists.read()
                self.saved = dict(text=base.cleaned.text(self._kind))
                self._base = base
                self.wordListsRead.emit(base)
        except (OSError, ValueError) as error:
            self.error = str(error)
        self.draft = dict(self.saved)
        self.changed.emit()

    @property
    def _kind(self) -> str:
        return DICTIONARY if self.section == 1 else STOPWORDS

    @Slot(str, "QVariant")
    def edit(self, key: str, value: str | int | float) -> None:
        if self.prompt:
            return
        if key in ("batch", "minimum"):
            value = int(value)
        if key in self.draft and self.draft[key] != value:
            self.draft[key] = value
            self.notice = self.error = ""
            self.changed.emit()

    def _navigation_prompt(self) -> dict:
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
        if section == self.section or self.prompt or self.pending is not None:
            return
        if self.draft != self.saved:
            self.pending = section
            self.changed.emit()
        else:
            self._follow(section)

    def _follow(self, section: int) -> None:
        self.pending = None
        self.draft = dict(self.saved)
        self.changed.emit()
        if section in (-1, -2):
            (self.closed if section == -1 else self.quitRequested).emit()
        elif section in (1, 2):
            self.wordListRequested.emit(section)
        else:
            self._load(section)

    @Slot()
    def keepEditing(self) -> None:
        cancelled_close = self.pending == -2
        if self.pending is None:
            return
        self.pending = None
        if cancelled_close:
            self.closeCancelled.emit()
        self.changed.emit()

    @Slot()
    def discard(self) -> None:
        if self.pending is not None:
            self._follow(self.pending)

    @Slot()
    def undo(self) -> None:
        self._load(self.section)

    @Slot()
    def save(self, *, reanalyze: bool = False) -> None:
        if not self.prompt and (
            self.draft != self.saved or (self._base and self._base.duplicates)
        ):
            self._save(self._base, reanalyze)

    @Slot(str)
    def resolvePrompt(self, action: str) -> None:
        retry = self._retry
        self.prompt = {}
        self._retry = None
        if action == "save" and retry:
            retry()
        elif action == "save" and self.pending is not None:
            self.save()
        elif action == "discard":
            self.discard()
        elif action == "reload":
            self._load(self.section)
        else:
            self.keepEditing()
            self.changed.emit()

    def _save(
        self, base: WordListSnapshot | None, reanalyze: bool, *, confirmed: bool = False
    ) -> None:
        try:
            if self.section == 0:
                self.preferences.set_analysis(
                    self.draft["batch"],
                    self.draft["minimum"],
                )
                notice = "设置已保存。下次分析将使用新设置。"
            elif self.section == 3:
                level = self.draft["level"]
                self.preferences.set_log_level(level)
                logging.getLogger().setLevel(level)
                notice = "日志级别已保存并生效。"
            elif base is not None:
                updated, moves = base.replace_list(self._kind, self.draft["text"])
                if not confirmed and (moves or base.duplicates):
                    other = NAMES[STOPWORDS if self._kind == DICTIONARY else DICTIONARY]
                    words = moves or base.duplicates
                    examples = "、".join(sorted(words)[:8])
                    if len(words) > 8:
                        examples += "……"
                    detail = (
                        f"将以下词语从{other}移至{NAMES[self._kind]}。\n{examples}"
                        if moves
                        else f"重复词包括「{examples}」。"
                    )
                    self.prompt = dict(
                        title=f"有 {len(moves)} 个词已在{other}中"
                        if moves
                        else "清理历史重复词",
                        message="\n".join(filter(None, [detail, base.cleanup_note])),
                        accept="确认移动并保存" if moves else "清理并保存",
                    )
                    self._retry = lambda: self._save(base, reanalyze, confirmed=True)
                    self.changed.emit()
                    return
                self.preferences.word_lists.save(base, updated)
                notice = "词表已保存。重新分析后应用到词频结果。"
            else:
                return
        except WordListChanged as conflict:
            current = conflict.current
            self.wordListsRead.emit(current)
            self._retry = lambda: self._save(current, reanalyze)
            self.prompt = dict(
                title="编辑期间词表已更改",
                message=f"重新加载会放弃草稿。\n覆盖保存会用草稿替换磁盘上的{NAMES[self._kind]}。",
                cancel="继续编辑",
                other="重新加载",
                accept="覆盖保存",
                action="reload",
            )
            self.changed.emit()
            return
        except (OSError, ValueError) as error:
            self.keepEditing()
            self.error = str(error)
            self.changed.emit()
            return
        destination = self.pending
        self.pending = None
        self._load(self.section)
        self.notice = notice
        self.changed.emit()
        if self.section != 3:
            self.analysisSaved.emit()
        if destination is not None:
            self._follow(destination)
        elif reanalyze:
            self.reanalyzeRequested.emit()

    @Slot()
    def resetLayout(self) -> None:
        try:
            self.preferences.reset_splits()
        except (OSError, ValueError) as error:
            self.notice = ""
            self.error = str(error)
        else:
            self.layoutReset.emit()
            self.error = ""
            self.notice = "已恢复默认面板布局。"
        self.changed.emit()

    @Slot()
    def clearCache(self) -> None:
        self.cacheClear.emit()
        self.notice = "缓存已清理。"
        self.changed.emit()

    @Slot()
    def openProfile(self) -> None:
        if not QDesktopServices.openUrl(
            QUrl.fromLocalFile(str(self.preferences.profile))
        ):
            self.error = "无法打开应用数据目录。"
            self.changed.emit()

    @Slot(result="QVariantMap")
    def aboutInfo(self) -> dict:
        return product_info(self.preferences.resources)

    @Slot(str, result=str)
    def licenseText(self, name: str) -> str:
        path = license_files(self.preferences.resources).get(name)
        if path:
            try:
                return path.read_text(encoding="utf-8").strip()
            except OSError, UnicodeError:
                pass
        return "无法读取许可文件，请前往项目主页查看。"

    @Slot(str, result=bool)
    def openSupport(self, key: str) -> bool:
        return key in LINKS and QDesktopServices.openUrl(QUrl(LINKS[key][2]))

    @Slot()
    def uninstall(self) -> None:
        if self.can_uninstall and self.section == 3 and self.draft == self.saved:
            self.uninstallRequested.emit()

    def uninstall_failed(self, error: str) -> None:
        self.notice = ""
        self.error = error
        self.changed.emit()
