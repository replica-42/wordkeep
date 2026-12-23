"""组装工作台，统一命令、查询和退出流程。

Qt 与 MCP 通过同一个 WorkbenchAPI 读写当前工作区，共用任务执行器。snapshot()
返回 Snapshot，unavailable(Action) 返回阻止原因或 None。Interaction 描述设置页和
对话框占用。edit_dates 接收日期输入，DateDraft 记录未提交的起止日期。

快照的 total_count、dated_count 和 undated_count 统计整个集合，scope_count 只统计
当前范围。scope 表示实际筛选，period 供日期控件展示。全部原文都有日期时，选择
全部内容也会显示最早和最晚日期。尚未导入时日期操作返回 NO_SOURCE，已导入且
全部无日期时返回 EMPTY_SCOPE。快照还提供年份、图表选择、词表摘要
WordListSummary、排版 Layout 和成图信息 Output。传入 expected=快照.version
可核对工作台、内容和回顾选择。任务号在工作台重开后失效。
documents() 返回当前范围的只读原文查询，search 按关键词或命中关系分页，
read 通过搜索结果的 document_id 分段读取。每次请求重新获取当前范围。
set_scope 选择全部或无日期，remove_document 按标识移除当前范围内的原文。
files() 按文件名和路径返回全部来源的 (路径, 剩余篇数) 元组，供窗口和 MCP 共用。
remove_file(path) 按来源路径移除全部相关原文，覆盖当前筛选范围外的内容。
窗口手动操作时，批量导入、替换、整份移除和移除最后一篇原文都需要用户确认。
MCP 通过 confirmed=True 确认本次请求。两种入口都保留磁盘上的文件。
切换时段或移除原文时按剩余原文自动汇总，missing_count 提供范围内待分词的篇数。
analyze 只处理缺少统计的原文。set_analysis_settings 保存最少出现次数并重新汇总，
AnalysisSettings 给出当前次数和词长下限。empty_hint 给出分析无词时的提示。
terms() 返回含归属的 TermCount，sort_by 和 ascending 只用于当前查询。
preview_word_membership 返回 WordChange 元组，update_word_list 保存全局归属。
set_word_membership 供词频行操作使用，analyze 按最新词表分析当前范围。
preview_mask 只试排文字或读取图片，set_mask 应用或清除蒙版。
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

    导入前添加专名。按旧版本重复提交时，调用方需先读取当前状态。

    >>> from wordkeep.domain.wordlists import Membership
    >>> with TemporaryDirectory() as folder:
    ...     api = WorkbenchAPI(Preferences(Path(folder)))
    ...     initial = api.version
    ...     api.update_word_list(
    ...         "拾言", Membership.DICTIONARY, expected=initial
    ...     ).status.value
    ...     api.word_list(Membership.DICTIONARY)
    ...     api.update_word_list(
    ...         "拾言", Membership.NORMAL, expected=initial
    ...     ).reason.value
    ...     api.shutdown()
    'succeeded'
    ('拾言',)
    'revision_changed'

    在临时目录中打开工作区，读取文件并按默认选择导入。

    >>> from threading import Event
    >>> from wordkeep.application.sources import read_batch
    >>> with TemporaryDirectory() as folder:
    ...     path = Path(folder) / "随笔.txt"
    ...     _ = path.write_text("清晨读书。", encoding="utf-8")
    ...     work = open_workspace(Preferences(Path(folder) / "profile"))
    ...     batch = read_batch([path], work.documents, Event(), print)
    ...     work.replace_documents(batch.pick(batch.selected))
    ...     work.request().posts[0].text
    1 1
    '清晨读书。'
"""

from wordkeep.application.workbench.api import WorkbenchAPI
from wordkeep.application.workbench.bootstrap import open_workspace
from wordkeep.application.workbench.queries import (
    Action,
    AnalysisSettings,
    DateDraft,
    Interaction,
    Layout,
    Output,
    Snapshot,
    TermCount,
    Version,
    WordChange,
    WordListSummary,
)

__all__ = [
    "Action",
    "AnalysisSettings",
    "DateDraft",
    "Interaction",
    "Layout",
    "Output",
    "Snapshot",
    "TermCount",
    "Version",
    "WordChange",
    "WordListSummary",
    "WorkbenchAPI",
    "open_workspace",
]
