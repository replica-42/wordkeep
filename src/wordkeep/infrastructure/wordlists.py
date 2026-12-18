"""解析编辑器和分词引擎共用的 UTF-8 词表。"""

from io import StringIO
from pathlib import Path

from wordkeep.engines.analysis import WordLists


def parse_word_list(text: str) -> frozenset[str]:
    r"""逐行读取词条，移除开头的 BOM、行首尾空白、空行和重复项。

    词条内部允许空格。遇到控制字符时抛出 ValueError，并指出原始行号。

    >>> sorted(parse_word_list("\ufeff  上海 图书馆 \r\n\n咖啡\n咖啡"))
    ['上海 图书馆', '咖啡']
    >>> parse_word_list("拾言\n\n上海\t图书馆")
    Traceback (most recent call last):
        ...
    ValueError: word list entry 3 contains a control character
    """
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
    """读取每行一词的 UTF-8 文件，任一词条校验失败时终止加载。"""
    return parse_word_list(Path(path).read_text(encoding="utf-8"))


def load_word_lists(dictionary: Path, stopwords: Path) -> WordLists:
    """从个人词典和停用词文件构建一次分析共用的词表快照。"""
    return WordLists(load_word_list(dictionary), load_word_list(stopwords))
