"""管理用户偏好、词表持久化和工作区的分析条件。

Preferences(profile=None) 默认使用系统用户目录。inputs() 组合筛选参数和
词表，返回 AnalysisInputs。工作台按命中标识回查原文，关闭分词例句采集。
sync_inputs(workspace, preferences) 将分析条件应用到工作区，输入读取失败时
使旧结果过期。

WordListEditor 管理整表草稿。save() 返回已保存的词表快照，需要确认时返回
None 并设置 review。Review.decision 用 Decision.MOVE 表示跨表移动，用
Decision.CLEAN 表示清理已有的重复词。moves 和 duplicates 分别列出两类
词语。核对后用 save(confirm=True) 提交。文件变化时抛出
WordListChanged，草稿保留到调用 reload() 重新加载。save_word_lists 提交
词频表中的批量修改。WordListStore 在原文和 WordListSnapshot 之间转换。

>>> from pathlib import Path
>>> from tempfile import TemporaryDirectory
>>> with TemporaryDirectory() as folder:
...     preferences = Preferences(Path(folder))
...     preferences.set_analysis(batch_size=16, min_occurrences=3)
...     inputs = preferences.inputs()
...     inputs.batch_size, inputs.config.min_occurrences
(16, 3)
"""

from wordkeep.application.settings.inputs import sync_inputs
from wordkeep.application.settings.preferences import Preferences
from wordkeep.application.settings.store import WordListChanged, WordListStore
from wordkeep.application.settings.wordlists import (
    Decision,
    Review,
    WordListEditor,
    save_word_lists,
)

__all__ = [
    "Decision",
    "Preferences",
    "Review",
    "WordListChanged",
    "WordListEditor",
    "WordListStore",
    "save_word_lists",
    "sync_inputs",
]
