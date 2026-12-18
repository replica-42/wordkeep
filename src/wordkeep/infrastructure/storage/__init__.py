"""读写应用在本机管理的配置、词表、工作区分区及字体目录缓存。

配置与分区
    read_config(path) 返回配置字典，文件缺失时返回空字典。
    update_config(path, section, changes) 在文件锁内合并指定分区。
    read_section(path) 解析一个 JSON 文件。write_sections(directory, values)
    接收分区名到值的映射，先编码全部值，再逐文件原子替换。

词表
    WordListFiles(folder) 补齐个人词典和停用词文件。read() 按此顺序返回
    两份原文，保留 BOM 与换行。replace(before, after) 在锁内比较并更新，
    成功返回 None，冲突时返回最新原文，后续写入失败时回滚已写入项。
    read_word_list_pair(dictionary, stopwords) 可直接读取已有的一对文件。

字体目录
    font_catalog_path(profile) 返回缓存路径。cached_system_fonts(profile)
    返回 SystemFont 元组，目录变化、缓存损坏或已满七天时重新扫描。

文件操作
    read_text(path) 按 UTF-8 读取原文。atomic_write(path, text) 接受文本或
    二进制内容，在同一目录写入临时文件后替换目标。file_lock(path) 提供文件锁。

    >>> from pathlib import Path
    >>> from tempfile import TemporaryDirectory
    >>> with TemporaryDirectory() as folder:
    ...     files = WordListFiles(Path(folder))
    ...     before = files.read()
    ...     files.replace(before, ("拾言", ""))
    ...     files.replace(before, ("", "散步"))
    ('拾言', '')
"""

from wordkeep.infrastructure.storage.config import read_config, update_config
from wordkeep.infrastructure.storage.files import atomic_write, file_lock, read_text
from wordkeep.infrastructure.storage.font_catalog import (
    cached_system_fonts,
    font_catalog_path,
)
from wordkeep.infrastructure.storage.sections import read_section, write_sections
from wordkeep.infrastructure.storage.wordlists import WordListFiles, read_word_list_pair

__all__ = [
    "WordListFiles",
    "atomic_write",
    "cached_system_fonts",
    "file_lock",
    "font_catalog_path",
    "read_config",
    "read_section",
    "read_text",
    "read_word_list_pair",
    "update_config",
    "write_sections",
]
