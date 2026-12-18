"""在同一个锁内读取、校验和提交两份 UTF-8 词表文件。"""

from pathlib import Path

from wordkeep.domain.wordlists import WordListSnapshot, parse_word_list
from wordkeep.engines.analysis import WordLists

from .storage import atomic_write, file_lock


def load_word_list(path: str | Path) -> frozenset[str]:
    """读取每行一词的 UTF-8 文件，任一词条校验失败时终止加载。"""
    return parse_word_list(Path(path).read_text(encoding="utf-8"))


def load_word_lists(dictionary: Path, stopwords: Path) -> WordLists:
    """从个人词典和停用词文件构建一次分析共用的词表快照。"""
    with file_lock(dictionary.parent / "wordlists.lock"):
        return WordLists(load_word_list(dictionary), load_word_list(stopwords))


class WordListChanged(ValueError):
    """保存基准已失效，current 是锁内读到的最新文件。"""

    def __init__(self, current: WordListSnapshot) -> None:
        """保留两份实际内容，供调用方重新确认。"""
        super().__init__("词表已更改，请重新确认。")
        self.current = current


class WordListStore:
    """在一次独占访问内管理个人词典和停用词。"""

    def __init__(self, folder: Path) -> None:
        """在指定目录补齐缺少的词表文件。"""
        folder.mkdir(parents=True, exist_ok=True)
        self.dictionary = folder / "dict.txt"
        self.stopwords = folder / "stopwords.txt"
        self.lock_path = folder / "wordlists.lock"
        with file_lock(self.lock_path):
            for path in (self.dictionary, self.stopwords):
                try:
                    path.touch(exist_ok=False)
                except FileExistsError:
                    pass

    def _read(self) -> WordListSnapshot:
        # 直接解码字节，避免通用换行转换掩盖外部修改。
        return WordListSnapshot(
            self.dictionary.read_bytes().decode("utf-8"),
            self.stopwords.read_bytes().decode("utf-8"),
        )

    def read(self) -> WordListSnapshot:
        """在同一把锁内读取两份文件的完整内容。"""
        with file_lock(self.lock_path):
            return self._read()

    def save(self, before: WordListSnapshot, after: WordListSnapshot) -> None:
        """比较两份原文件并校验目标内容，后续替换失败时恢复已写入的文件。"""
        with file_lock(self.lock_path):
            current = self._read()
            if current != before:
                raise WordListChanged(current)
            if after.duplicates:
                raise ValueError("同一个词只能保存在一张词表中。")
            changes = [
                (self.dictionary, before.dictionary, after.dictionary),
                (self.stopwords, before.stopwords, after.stopwords),
            ]
            saved = []
            try:
                for path, old, new in changes:
                    if old != new:
                        atomic_write(path, new)
                        saved.append((path, old))
            except OSError, UnicodeError:
                for path, original in saved:
                    atomic_write(path, original)
                raise
