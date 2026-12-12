"""Read, validate and commit personal dictionary and stopword changes together."""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from functools import cached_property
from pathlib import Path

from PySide6.QtCore import QLockFile
from wordkeep_backend.core.wordlists import WordSets, parse_word_list

from .storage import atomic_write

DICTIONARY = "dictionary"
STOPWORDS = "stopwords"
NORMAL = "normal"
NAMES = {DICTIONARY: "个人词典", STOPWORDS: "停用词"}
BOM = "\ufeff"


@dataclass(frozen=True)
class WordListSnapshot:
    """Keep the original file contents, including line endings, for conflict checks."""

    dictionary: str
    stopwords: str

    @cached_property
    def _raw_words(self) -> WordSets:
        return parse_word_list(self.dictionary), parse_word_list(self.stopwords)

    @cached_property
    def duplicates(self) -> frozenset[str]:
        dictionary, stopwords = self._raw_words
        return dictionary & stopwords

    @cached_property
    def words(self) -> WordSets:
        dictionary, stopwords = self._raw_words
        return dictionary, stopwords - dictionary

    def membership(self, word: str) -> str:
        dictionary, stopwords = self.words
        if word in dictionary:
            return DICTIONARY
        return STOPWORDS if word in stopwords else NORMAL

    @property
    def cleanup_note(self) -> str:
        if not self.duplicates:
            return ""
        return f"保存时清理 {len(self.duplicates)} 个重复词，未调整的词保留在个人词典。"

    def text(self, kind: str) -> str:
        return (
            getattr(self, kind)
            .removeprefix(BOM)
            .replace("\r\n", "\n")
            .replace("\r", "\n")
        )

    def with_text(self, kind: str, text: str) -> WordListSnapshot:
        if text == self.text(kind):
            return self
        original = getattr(self, kind)
        value = text.removeprefix(BOM)
        if "\r\n" in original:
            value = value.replace("\n", "\r\n")
        if original.startswith(BOM):
            value = BOM + value
        return replace(self, **{kind: value})

    def without(self, kind: str, words: frozenset[str]) -> WordListSnapshot:
        if not words:
            return self
        original = getattr(self, kind)
        lines = original.removeprefix(BOM).splitlines(keepends=True)
        kept = "".join(line for line in lines if line.strip() not in words)
        if original.startswith(BOM):
            kept = BOM + kept
        return replace(self, **{kind: kept})

    @property
    def cleaned(self) -> WordListSnapshot:
        return self.without(STOPWORDS, self.duplicates)

    def replace_list(
        self, kind: str, text: str
    ) -> tuple[WordListSnapshot, frozenset[str]]:
        updated = self.cleaned.with_text(kind, text)
        moves = updated.duplicates
        other = STOPWORDS if kind == DICTIONARY else DICTIONARY
        return updated.without(other, moves), moves

    def edited(self, changes: dict[str, str]) -> WordListSnapshot:
        result = self.cleaned
        # A reanalysis can pick up changes already made in another editor.
        changed = {
            word: kind
            for word, kind in changes.items()
            if self.membership(word) != kind
        }
        affected = frozenset(changed)
        for kind in NAMES:
            result = result.without(kind, affected)
            additions = [word for word, target in changed.items() if target == kind]
            if additions:
                kept = getattr(result, kind)
                newline = "\r\n" if "\r\n" in kept else "\n"
                if kept.removeprefix(BOM) and not kept.endswith(("\n", "\r")):
                    kept += newline
                result = replace(
                    result, **{kind: kept + "".join(w + newline for w in additions)}
                )
        return result


class WordListChanged(ValueError):
    def __init__(self, current: WordListSnapshot):
        super().__init__("词表已更改，请重新分析后再确认。")
        self.current = current


class WordListStore:
    def __init__(self, folder: Path) -> None:
        folder.mkdir(exist_ok=True)
        self.paths = {
            DICTIONARY: folder / "dict.txt",
            STOPWORDS: folder / "stopwords.txt",
        }
        self.lock_path = folder / "wordlists.lock"
        for path in self.paths.values():
            try:
                path.touch(exist_ok=False)
            except FileExistsError:
                pass

    @contextmanager
    def _locked(self) -> Iterator[None]:
        lock = QLockFile(str(self.lock_path))
        if not lock.tryLock(1000):
            raise OSError("词表正在保存，请稍后重试。")
        try:
            yield
        finally:
            lock.unlock()

    def read(self) -> WordListSnapshot:
        with self._locked():
            return self._read()

    def _read(self) -> WordListSnapshot:
        return WordListSnapshot(
            **{
                kind: path.read_bytes().decode("utf-8")
                for kind, path in self.paths.items()
            }
        )

    def save(self, before: WordListSnapshot, after: WordListSnapshot) -> None:
        with self._locked():
            current = self._read()
            if current != before:
                raise WordListChanged(current)
            # Validate both documents before replacing the first file.
            if after.duplicates:
                raise ValueError("同一个词只能保存在一张词表中。")
            saved = {}
            try:
                for kind, path in self.paths.items():
                    old, new = getattr(before, kind), getattr(after, kind)
                    if old != new:
                        atomic_write(path, new)
                        saved[path] = old
            except OSError:
                for path, original in saved.items():
                    atomic_write(path, original)
                raise
