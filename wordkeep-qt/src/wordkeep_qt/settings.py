"""Read and write the desktop profile shared with the Electron release."""

import json
import logging
import sys
from collections.abc import Callable
from pathlib import Path
from tempfile import NamedTemporaryFile

from PySide6.QtCore import Property, QLockFile, QObject, QSettings, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices
from wordkeep_backend import AnalysisConfig, load_word_list

SECTIONS = ("分析设置", "个人词典", "停用词", "应用维护")
LOG_LEVELS = (
    ("错误", "ERROR"),
    ("警告（默认）", "WARNING"),
    ("信息", "INFO"),
    ("调试", "DEBUG"),
)
WORD_LISTS = {"dictionary": "dict.txt", "stopwords": "stopwords.txt"}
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
        words = self.profile / "wordlists"
        words.mkdir(exist_ok=True)
        self.dictionary = words / WORD_LISTS["dictionary"]
        self.stopwords = words / WORD_LISTS["stopwords"]
        for path in (self.dictionary, self.stopwords):
            try:
                path.touch(exist_ok=False)
            except FileExistsError:
                pass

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
                # Keep the original schema readable by an earlier desktop release.
                config[section].setdefault("hanlp_home", MODEL_PATH)
            text = json.dumps(config, ensure_ascii=False, indent=2)
            atomic_write(self.config_path, text + "\n")
        finally:
            lock.unlock()

    def _word_path(self, kind: str, value: str) -> Path:
        if not isinstance(value, str):
            raise ValueError("词表路径必须是字符串。")
        if not value.strip():
            return self.profile / "wordlists" / WORD_LISTS[kind]
        return (self.resources / Path(value).expanduser()).resolve()

    def word_path(self, kind: str) -> Path:
        return self._word_path(kind, self.analysis_values()[kind])

    def analysis_values(self) -> dict:
        analysis = self._config().get("analysis", {})

        def editable_path(key: str, default: Path) -> str:
            path = analysis.get(key, "")
            if isinstance(path, str) and (not path.strip() or Path(path) == default):
                return ""
            return path

        return dict(
            dictionary=editable_path("dictionary_path", self.dictionary),
            stopwords=editable_path("stopwords_path", self.stopwords),
            batch=analysis.get("batch_size", 32),
            minimum=analysis.get("min_occurrences", 2),
        )

    def analysis(self) -> AnalysisConfig:
        values = self.analysis_values()
        return AnalysisConfig(
            hanlp_home=self.resources / MODEL_PATH,
            dictionary_path=self._word_path("dictionary", values["dictionary"]),
            stopwords_path=self._word_path("stopwords", values["stopwords"]),
            batch_size=values["batch"],
            min_word_length=2,
            min_occurrences=values["minimum"],
            max_examples=3,
        )

    def set_analysis(
        self,
        batch: int,
        minimum: int,
        *,
        dictionary: str,
        stopwords: str,
    ) -> None:
        if (
            type(batch) is not int
            or not 1 <= batch <= MAX_SAFE_INTEGER
            or type(minimum) is not int
            or not 1 <= minimum <= MAX_SAFE_INTEGER
        ):
            raise ValueError("分析批量和最少出现次数必须是正整数。")
        dict_path = self._word_path("dictionary", dictionary)
        stop_path = self._word_path("stopwords", stopwords)
        if dict_path == stop_path:
            raise ValueError("个人词典和停用词不能使用同一个文件。")
        load_word_list(dict_path)
        load_word_list(stop_path)
        self._update(
            "analysis",
            dict(
                batch_size=batch,
                min_occurrences=minimum,
                dictionary_path="" if dict_path == self.dictionary else str(dict_path),
                stopwords_path="" if stop_path == self.stopwords else str(stop_path),
            ),
        )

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


def atomic_write(
    path: Path, text: str, validate: Callable[[Path], object] | None = None
) -> None:
    stream = NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=path.parent, delete=False
    )
    pending = Path(stream.name)
    try:
        with stream:
            stream.write(text)
        if validate is not None:
            validate(pending)
        pending.replace(path)
    finally:
        pending.unlink(missing_ok=True)


class SettingsSession(QObject):
    changed = Signal()
    analysisSaved = Signal()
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
        self.analysis_preferences = preferences
        self.can_uninstall = can_uninstall
        self.section = 0
        self.pending: int | None = None
        self.saved: dict = {}
        self.draft: dict = {}
        self.path: Path | None = None
        self.notice = ""
        self.error = ""

    @Property(dict, notify=changed)
    def state(self) -> dict:
        text = self.draft.get("text", "")
        default = (
            self.analysis_preferences.dictionary
            if self.section == 1
            else self.analysis_preferences.stopwords
        )
        return dict(
            section=self.section,
            sections=list(SECTIONS),
            project=self.analysis_preferences is not self.preferences,
            draft=dict(self.draft),
            pending=self.pending is not None,
            dirty=self.draft != self.saved,
            count=len({line.strip() for line in text.splitlines() if line.strip()}),
            profile=str(self.preferences.profile),
            canUninstall=self.can_uninstall,
            path=str(self.path) if self.path and self.path != default else "",
            levels=[dict(label=label, value=value) for label, value in LOG_LEVELS],
            notice=self.notice,
            error=self.error,
        )

    def open(self, section: int, word: str = "") -> None:
        self._load(section)
        if word and self.path is not None and not self.error:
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
        self.path = None
        self.saved = {}
        try:
            if section == 0:
                self.saved = self.analysis_preferences.analysis_values()
            elif section == 3:
                self.saved = dict(level=self.preferences.log_level())
            else:
                kind = "dictionary" if section == 1 else "stopwords"
                self.path = self.analysis_preferences.word_path(kind)
                self.saved = dict(text=self.path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as error:
            self.error = str(error)
        self.draft = dict(self.saved)
        self.changed.emit()

    @Slot(str, "QVariant")
    def edit(self, key: str, value: str | int | float) -> None:
        if key in ("batch", "minimum"):
            value = int(value)
        if key in self.draft and self.draft[key] != value:
            self.draft[key] = value
            self.notice = self.error = ""
            self.changed.emit()

    @Slot(str, QUrl)
    def choosePath(self, key: str, url: QUrl) -> None:
        if url.isLocalFile():
            self.edit(key, url.toLocalFile())

    @Slot(int)
    def navigate(self, section: int) -> None:
        if section == self.section:
            return
        if self.draft != self.saved:
            self.pending = section
            self.changed.emit()
        else:
            self._follow(section)

    def _follow(self, section: int) -> None:
        if section in (-1, -2):
            self.pending = None
            self.draft = dict(self.saved)
            self.changed.emit()
            (self.closed if section == -1 else self.quitRequested).emit()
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
    def save(self) -> None:
        if self.draft == self.saved:
            return
        try:
            if self.section == 0:
                self.analysis_preferences.set_analysis(
                    self.draft["batch"],
                    self.draft["minimum"],
                    dictionary=self.draft["dictionary"].strip(),
                    stopwords=self.draft["stopwords"].strip(),
                )
                notice = "设置已保存。下次分析将使用新设置。"
            elif self.section == 3:
                level = self.draft["level"]
                self.preferences.set_log_level(level)
                logging.getLogger().setLevel(level)
                notice = "日志级别已保存并生效。"
            elif self.path is not None:
                atomic_write(self.path, self.draft["text"], load_word_list)
                notice = (
                    "词表已应用。重新分析后请保存作品。"
                    if self.analysis_preferences is not self.preferences
                    else "词表已保存。重新分析后应用到词频结果。"
                )
            else:
                return
        except (OSError, ValueError) as error:
            self.error = str(error)
            self.changed.emit()
            return
        self._load(self.section)
        self.notice = notice
        self.changed.emit()
        if self.section != 3:
            self.analysisSaved.emit()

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

    @Slot()
    def uninstall(self) -> None:
        if self.can_uninstall and self.section == 3 and self.draft == self.saved:
            self.uninstallRequested.emit()

    def uninstall_failed(self, error: str) -> None:
        self.notice = ""
        self.error = error
        self.changed.emit()
