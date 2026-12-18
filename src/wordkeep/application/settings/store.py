"""在文件原文与词表快照之间转换，提交前检查两张词表的归属。"""

from pathlib import Path

from wordkeep.domain.wordlists import WordListSnapshot
from wordkeep.infrastructure.storage import WordListFiles


class WordListChanged(ValueError):
    """保存基准已失效，current 是锁内读到的最新文件。"""

    def __init__(self, current: WordListSnapshot) -> None:
        """提供锁内读到的两份文件，供工作区同步分析条件。"""
        super().__init__("词表文件已更改，请重新加载后再编辑。")
        self.current = current


class WordListStore:
    """在受管理的目录中读取和提交两张词表的快照。"""

    def __init__(self, folder: Path) -> None:
        """首次使用时补齐缺少的词表。"""
        self.files = WordListFiles(folder)

    def read(self) -> WordListSnapshot:
        """返回两份未经改写的原文，允许打开包含历史重复词的文件。"""
        return WordListSnapshot(*self.files.read())

    def save(self, before: WordListSnapshot, after: WordListSnapshot) -> None:
        """提交合法快照，文件已变化时抛出包含最新快照的冲突错误。"""
        after.validate_for_save()
        current = self.files.replace(
            (before.dictionary, before.stopwords), (after.dictionary, after.stopwords)
        )
        if current is not None:
            raise WordListChanged(WordListSnapshot(*current))
