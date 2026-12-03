"""Wordkeep's in-window settings, backed by a separate Qt profile."""

import logging
from pathlib import Path
from tempfile import NamedTemporaryFile

from PySide6.QtCore import Property, QObject, QSettings, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices
from wordkeep_backend import AnalysisConfig, load_word_list

DEFAULT_MODEL = Path(__file__).resolve().parents[3] / "wordkeep-backend/data/hanlp"
SECTIONS = ("分析设置", "个人词典", "停用词", "应用维护")
LOG_LEVELS = (
    ("错误", "ERROR"),
    ("警告（默认）", "WARNING"),
    ("信息", "INFO"),
    ("调试", "DEBUG"),
)


class Preferences:
    def __init__(self, profile: Path) -> None:
        self.profile = profile.resolve()
        self.profile.mkdir(parents=True, exist_ok=True)
        self.settings = QSettings(
            str(self.profile / "settings.ini"), QSettings.Format.IniFormat
        )
        self.dictionary = self.profile / "dict.txt"
        self.stopwords = self.profile / "stopwords.txt"
        for path in (self.dictionary, self.stopwords):
            if not path.exists():
                path.touch()

    def word_path(self, kind: str) -> Path:
        default = self.dictionary if kind == "dictionary" else self.stopwords
        value = self.settings.value(f"analysis/{kind}", "", str)
        return Path(value).expanduser().resolve() if value else default

    def analysis(self) -> AnalysisConfig:
        model = self.settings.value("analysis/model", "", str)
        return AnalysisConfig(
            hanlp_home=Path(model).expanduser().resolve() if model else DEFAULT_MODEL,
            dictionary_path=self.word_path("dictionary"),
            stopwords_path=self.word_path("stopwords"),
            batch_size=self.settings.value("analysis/batch", 32, int),
            min_word_length=2,
            min_occurrences=self.settings.value("analysis/minimum", 2, int),
            max_examples=3,
        )

    def set_analysis(
        self,
        model: Path | None,
        batch: int,
        minimum: int,
        *,
        dictionary: str | None = None,
        stopwords: str | None = None,
    ) -> None:
        self.settings.setValue("analysis/model", str(model) if model else "")
        self.settings.setValue("analysis/batch", batch)
        self.settings.setValue("analysis/minimum", minimum)
        if dictionary is not None:
            self.settings.setValue("analysis/dictionary", dictionary)
        if stopwords is not None:
            self.settings.setValue("analysis/stopwords", stopwords)
        self.sync()

    def sync(self) -> None:
        self.settings.sync()
        if self.settings.status() != QSettings.Status.NoError:
            raise OSError("无法写入 Wordkeep Qt 设置。")

    def log_level(self) -> str:
        return self.settings.value("runtime/log_level", "WARNING", str)


def save_word_list(path: Path, text: str) -> None:
    stream = NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=path.parent, delete=False
    )
    pending = Path(stream.name)
    try:
        with stream:
            stream.write(text)
        load_word_list(pending)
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

    def __init__(self, preferences: Preferences, parent: QObject) -> None:
        super().__init__(parent)
        self.preferences = preferences
        self.section = 0
        self.pending: int | None = None
        self.saved: dict = {}
        self.draft: dict = {}
        self.path: Path | None = None
        self.notice = ""
        self.error = ""

    @Property("QVariantMap", notify=changed)
    def state(self) -> dict:
        text = self.draft.get("text", "")
        return dict(
            section=self.section,
            sections=list(SECTIONS),
            draft=dict(self.draft),
            pending=self.pending is not None,
            dirty=self.draft != self.saved,
            count=len({line.strip() for line in text.splitlines() if line.strip()}),
            profile=str(self.preferences.profile),
            path=str(self.path) if self.path else "",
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
        self.section = section
        self.pending = None
        self.notice = self.error = ""
        self.path = None
        settings = self.preferences.settings
        self.saved = {}
        try:
            if section == 0:
                config = self.preferences.analysis()
                self.saved = dict(
                    model=settings.value("analysis/model", "", str),
                    dictionary=settings.value("analysis/dictionary", "", str),
                    stopwords=settings.value("analysis/stopwords", "", str),
                    batch=config.batch_size,
                    minimum=config.min_occurrences,
                )
            elif section == 3:
                self.saved = dict(level=self.preferences.log_level())
            else:
                kind = "dictionary" if section == 1 else "stopwords"
                self.path = self.preferences.word_path(kind)
                self.saved = dict(text=self.path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as error:
            self.error = str(error)
        self.draft = dict(self.saved)
        self.changed.emit()

    @Slot(str, "QVariant")
    def edit(self, key: str, value: object) -> None:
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
        self.pending = None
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
                model = self.draft["model"].strip()
                path = Path(model).expanduser().resolve() if model else DEFAULT_MODEL
                if not (path / "executorch/encode.pte").is_file():
                    raise ValueError("模型目录缺少 executorch/encode.pte，请检查路径。")
                dictionary = self.draft["dictionary"].strip()
                stopwords = self.draft["stopwords"].strip()
                for resource in filter(None, (dictionary, stopwords)):
                    load_word_list(Path(resource).expanduser())
                self.preferences.set_analysis(
                    path if model else None,
                    self.draft["batch"],
                    self.draft["minimum"],
                    dictionary=dictionary,
                    stopwords=stopwords,
                )
                notice = "设置已保存。下次分析将使用新设置。"
            elif self.section == 3:
                level = self.draft["level"]
                self.preferences.settings.setValue("runtime/log_level", level)
                self.preferences.sync()
                logging.getLogger().setLevel(level)
                notice = "日志级别已保存并生效。"
            elif self.path is not None:
                save_word_list(self.path, self.draft["text"])
                notice = "词表已保存。重新分析后应用到词频结果。"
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
        self.layoutReset.emit()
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
