"""Stage term-table edits without changing either word list until confirmation."""

from pathlib import Path

from PySide6.QtCore import Property, QObject, Signal, Slot
from wordkeep_backend import load_word_list

from .analysis import AnalysisInputs
from .settings import atomic_write


class WordEdits(QObject):
    changed = Signal()

    def __init__(self, parent: QObject) -> None:
        super().__init__(parent)
        self.selected: dict[str, None] = {}
        self.pending: dict[str, str] = {}
        self.history: list[dict[str, str]] = []
        self.inputs: AnalysisInputs | None = None

    @Property(dict, notify=changed)
    def state(self) -> dict:
        return dict(
            selected=list(self.selected),
            targets=dict(self.pending),
            pending=[
                dict(word=word, target=target, label=self._label(word, target))
                for word, target in self.pending.items()
            ],
        )

    def _label(self, word: str, target: str) -> str:
        stop = target == "stopwords"
        other = getattr(self.inputs, "dictionary" if stop else "stopwords", ())
        label = "停用词" if stop else "个人词典"
        return ("移至" if word in other else "加入") + label

    @Slot(str)
    def toggle(self, word: str) -> None:
        if word in self.selected:
            del self.selected[word]
        else:
            self.selected[word] = None
        self.changed.emit()

    @Slot()
    def clear_selection(self) -> None:
        self.selected.clear()
        self.changed.emit()

    @Slot(str, str)
    def stage(self, word: str, target: str) -> None:
        if not self.inputs or target not in ("dictionary", "stopwords"):
            return
        before = self.pending.copy()
        for item in (word,) if word else self.selected:
            if item in getattr(self.inputs, target):
                self.pending.pop(item, None)
            else:
                self.pending[item] = target
        if self.pending != before:
            self.history.append(before)
        self.clear_selection()

    @Slot(str)
    def remove(self, word: str) -> None:
        if word in self.pending:
            self.history.append(self.pending.copy())
            del self.pending[word]
            self.changed.emit()

    @Slot()
    def undo(self) -> None:
        if self.history:
            self.pending = self.history.pop()
            self.changed.emit()

    @Slot()
    def discard(self) -> None:
        self.pending.clear()
        self.history.clear()
        self.clear_selection()

    def save(self) -> None:
        if not self.inputs or not self.pending:
            return
        config = self.inputs.config
        if AnalysisInputs.read(config) != self.inputs:
            raise ValueError("词表已更改，请重新分析后再确认。")
        changes: dict[Path, tuple[str, str]] = {}
        for kind, path in (
            ("dictionary", config.dictionary_path),
            ("stopwords", config.stopwords_path),
        ):
            original = path.read_text(encoding="utf-8")
            additions = [w for w, target in self.pending.items() if target == kind]
            existing = original.removeprefix("\ufeff").splitlines()
            lines = [line for line in existing if line.strip() not in self.pending]
            if additions or len(lines) != len(existing):
                updated = "".join(line + "\n" for line in lines + additions)
                if original.startswith("\ufeff"):
                    updated = "\ufeff" + updated
                changes[path] = original, updated

        saved: list[Path] = []
        try:
            for path, (_, value) in changes.items():
                atomic_write(path, value, load_word_list)
                saved.append(path)
        except OSError, ValueError:
            for path in saved:
                atomic_write(path, changes[path][0])
            raise
        self.discard()
