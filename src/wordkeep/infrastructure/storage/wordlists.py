"""在同一个锁内读取、比较和替换两份 UTF-8 原文。"""

from pathlib import Path

from wordkeep.infrastructure.storage.files import atomic_write, file_lock, read_text

type TextPair = tuple[str, str]
_LOCK_NAME = "wordlists.lock"


def read_word_list_pair(dictionary: Path, stopwords: Path) -> TextPair:
    """按个人词典、停用词的顺序，在同一把锁内读取两个文件。"""
    with file_lock(dictionary.parent / _LOCK_NAME):
        return read_text(dictionary), read_text(stopwords)


class WordListFiles:
    """在一次独占访问内管理个人词典和停用词。"""

    def __init__(self, folder: Path) -> None:
        """在指定目录补齐缺少的词表文件。"""
        folder.mkdir(parents=True, exist_ok=True)
        self.dictionary = folder / "dict.txt"
        self.stopwords = folder / "stopwords.txt"
        self.lock_path = folder / _LOCK_NAME
        with file_lock(self.lock_path):
            for path in (self.dictionary, self.stopwords):
                try:
                    path.touch(exist_ok=False)
                except FileExistsError:
                    pass

    def read(self) -> TextPair:
        """共同读取两份文件的原始文本。"""
        return read_word_list_pair(self.dictionary, self.stopwords)

    def replace(self, before: TextPair, after: TextPair) -> TextPair | None:
        """比较原文后替换，冲突时返回锁内读到的两份内容，成功返回 None。"""
        with file_lock(self.lock_path):
            current = read_text(self.dictionary), read_text(self.stopwords)
            if current != before:
                return current
            saved = []
            try:
                for path, old, new in zip(
                    (self.dictionary, self.stopwords), before, after, strict=True
                ):
                    if old != new:
                        atomic_write(path, new)
                        saved.append((path, old))
            except OSError, UnicodeError:
                for path, original in saved:
                    atomic_write(path, original)
                raise
        return None
