"""组装工作台，统一命令、查询和退出流程。

WorkbenchAPI 将导入、分析和成图命令绑定到同一个工作区与任务执行器。
snapshot() 返回 Snapshot，unavailable(Action) 返回阻止原因或 None。
Interaction 描述宿主占用情况，Layout 和 TermCount 用于只读展示。
terms() 默认按出现次数降序分页，sort_by 和 ascending 只用于当前查询。
set_word_membership 直接保存所选词的归属，analyze 按最新词表分析当前范围。
open_workspace(preferences) 从用户配置、词表和排版偏好恢复 Workspace。

示例
    >>> from pathlib import Path
    >>> from tempfile import TemporaryDirectory
    >>> from wordkeep.application.settings import Preferences
    >>> with TemporaryDirectory() as folder:
    ...     api = WorkbenchAPI(Preferences(Path(folder)))
    ...     api.unavailable(Action.ANALYZE).value
    ...     api.terms(sort_by="document_count")
    ...     api.shutdown()
    'no_source'
    ()

    在临时目录中打开工作区，读取文件并按默认选择导入。

    >>> from threading import Event
    >>> from wordkeep.application.sources import read_articles
    >>> with TemporaryDirectory() as folder:
    ...     path = Path(folder) / "随笔.txt"
    ...     _ = path.write_text("清晨读书。", encoding="utf-8")
    ...     work = open_workspace(Preferences(Path(folder) / "profile"))
    ...     batch = read_articles([path], work.articles, Event(), print)
    ...     work.replace_articles(batch.pick(batch.selected))
    ...     work.request().posts[0].text
    1 1
    '清晨读书。'
"""

from wordkeep.application.workbench.api import WorkbenchAPI
from wordkeep.application.workbench.bootstrap import open_workspace
from wordkeep.application.workbench.queries import (
    Action,
    Interaction,
    Layout,
    Snapshot,
    TermCount,
)

__all__ = [
    "Action",
    "Interaction",
    "Layout",
    "Snapshot",
    "TermCount",
    "WorkbenchAPI",
    "open_workspace",
]
