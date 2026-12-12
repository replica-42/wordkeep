"""UTF-8 word lists supplied by the application."""

from io import StringIO
from pathlib import Path

WordSets = tuple[frozenset[str], frozenset[str]]


def parse_word_list(text: str) -> frozenset[str]:
    """Validate the same UTF-8 text used by the editor and the analyzer."""
    values = StringIO(text.removeprefix("\ufeff"), newline=None)
    result = set()
    for number, value in enumerate(values, 1):
        word = value.strip()
        if any(ord(char) < 32 for char in word):
            raise ValueError(f"word list entry {number} contains a control character")
        if word:
            result.add(word)
    return frozenset(result)


def load_word_list(path: str | Path) -> frozenset[str]:
    """Read UTF-8, one term per line; invalid entries abort loading."""
    return parse_word_list(Path(path).read_text(encoding="utf-8"))
