"""Stage term-table edits without changing either word list until confirmation."""

from PySide6.QtCore import Property, QObject, Signal, Slot

from .analysis import AnalysisInputs
from .word_lists import NAMES, NORMAL, WordListStore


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
            cleanup=self.inputs.lists.cleanup_note if self.inputs else "",
            pending=[
                dict(word=word, target=target, label=self._label(word, target))
                for word, target in self.pending.items()
            ],
        )

    def _label(self, word: str, target: str) -> str:
        source = self.inputs.lists.membership(word) if self.inputs else NORMAL
        if target == NORMAL:
            return "移出" + NAMES[source] if source != NORMAL else "恢复普通词"
        return ("移至" if source != NORMAL else "加入") + NAMES[target]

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
        if not self.inputs or target not in (*NAMES, NORMAL):
            return
        before = self.pending.copy()
        for item in (word,) if word else self.selected:
            if self.inputs.lists.membership(item) == target:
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

    def save(self, store: WordListStore) -> None:
        if not self.inputs or not self.pending:
            return
        before = self.inputs.lists
        store.save(before, before.edited(self.pending))
        self.discard()
