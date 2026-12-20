"""组织工作台操作，协调计算引擎、领域状态和本地资源。

工作台入口
    WorkbenchAPI(preferences=None, *, runner=None, dispatch=None, executor=None)
    从 Preferences 恢复一份工作区。默认使用本地模型，在调用线程完成命令。
    传入 dispatch 时使用后台线程，宿主把收到的无参回调排队投递到所属线程。
    注入的 executor 由调用方管理。交互式退出用 request_close() 取消运行中的任务，
    宿主最终清理时用 shutdown() 结束任务并释放模型。

    snapshot() 返回只读 Snapshot。terms(query="", *, offset=0, limit=50)
    默认按出现次数降序返回 TermCount 元组，同次数按词语升序排列。sort_by 可选
    word、occurrences、document_count，ascending=True 指定升序。先过滤、
    再排序、最后分页，排序只对本次查询生效。
    documents() 捕获当前范围。search(query) 查正文，search(term=词语) 查
    分词命中的文档，返回 DocumentPage。read(document_id, offset=0, length=4000)
    按字符读取 DocumentText，标识不在当前范围时返回 None。
    unavailable(action) 接收 Action，返回阻止操作的 Reason 或 None。
    years 是可选年份，selection 是图表选择，word_lists 给出两张词表的生效词数。
    layout 包含已应用的蒙版类型和配方，output 给出成图尺寸和实际排入词数。
    task 是当前前台任务的 Task 快照或 None。set_interaction(Interaction(...))
    用于报告设置页和对话框占用。edit_dates(start, end, submit=False) 保存日期
    草稿，submit=True 时提交。date_draft 存在时暂停分析、生成和导出。
    analysis_settings 给出最少出现次数和最小词长，读取失败时为 None。
    empty_hint 解释已完成分析但没有符合条件词语的原因。

    跨入口提交命令可传 expected=快照.version。Version 包含工作台的 Revision、
    回顾年份和图表选择。若内容已改变，命令返回 Reason.REVISION_CHANGED。
    只依赖主内容的操作也可传快照的 revision。任务号是当前工作台内的字符串，
    在确认和取消时原样传回。

    命令返回 Operation。status 使用 Status 枚举，RUNNING、CANCELLING 和
    WAITING 表示操作尚未完成。
    reason 表示等待或阻止原因，error 保存失败说明。通过 changed.connect(fn)
    订阅工作台或单次操作的变化，fn 为无参回调，返回值用于取消订阅。

    import_files(paths, *, append=False, confirmed=False, on_batch=None)
    读取记录和文章。on_batch 接收本次扫描的 Batch。默认由窗口确认替换和批量选择。
    进入 WAITING 后，
    reason 为 IMPORT_REVIEW 时，从 import_review 取得 ImportReview 清单，
    用 accept_import(selected) 提交从 0 开始的行号。reason 为 CONFIRM_REPLACE
    时用 confirm_replace(accepted) 确认或放弃替换。两者均可用 cancel_import 取消。
    每一步可传入原 task_id。cancel(task_id) 请求中断正在执行的可取消任务。
    append=True 时追加新文件，已在列表中的来源会跳过。remove_document(key)
    使用上述 document_id 从工作区移除当前范围的一篇原文。整份移除和移除最后一篇
    默认由窗口确认。调用方已确认时，向本次导入或移除传 confirmed=True，
    直接导入全部可用项或移除指定内容。

    set_scope(scope) 选择全部内容或无日期原文。set_year(year) 选择分析年份，
    None 恢复全部内容。set_dates(start, end)
    包含首尾两天。set_review_year(year) 单独切换回顾年份，保留主分析范围。
    set_period(kind, key, year=...) 同时选择回顾年份和月、日或小时，省略年份
    沿用当前回顾。clear_period() 恢复全年。
    set_analysis_settings(min_occurrences) 保存最少出现次数，变化后清除过期结果。
    analyze() 分析当前范围，analyze_year() 计算年度关键词。两者优先复用有效结果。
    edit_word_list(kind) 返回整表编辑器，保存和冲突处理共用当前工作区。
    word_list(kind) 分页查询生效词条，memberships(words) 按词查询归属。
    preview_word_membership(words, target) 预查归属变化，update_word_list
    按目标归属批量提交。target 为 Membership.DICTIONARY、STOPWORDS 或 NORMAL。
    set_word_membership 供有效词频表的行操作使用。两种入口共用双表保存逻辑，
    词条变化后由调用方另行发起分析。
    initialize_layout 接收可用的字体和配色，clear_cache 释放分析缓存、换色字形和标注器。
    set_layout 设置画布、字体、最多词数（max_words）、倍率及配色，
    generate_cloud() 生成词云，传入 force=True 可重新排版。
    preview_mask 接受 TextMaskSettings 或图片路径，返回带轮廓数据的 Mask。
    set_mask 接受相同参数、已确认的 Mask 或 None。export_png(path,
    expected=version) 与 export_glyph_zip 按版本导出。传 overwrite=False
    时 PNG 只写入新文件，重名返回 FILE_EXISTS。

    >>> from pathlib import Path
    >>> from tempfile import TemporaryDirectory
    >>> with TemporaryDirectory() as folder:
    ...     root = Path(folder)
    ...     path = root / "札记.txt"
    ...     _ = path.write_text("清晨读书。", encoding="utf-8")
    ...     api = WorkbenchAPI(Preferences(root / "profile"))
    ...     api.import_files([path]).status.value
    ...     api.snapshot().filename, api.snapshot().scope_count
    ...     hit = api.documents().search("读书").documents[0]
    ...     api.documents().read(hit.document_id, offset=2, length=2).text
    ...     api.set_analysis_settings(3, expected=api.version).status.value
    ...     api.snapshot().analysis_settings.min_occurrences
    ...     api.shutdown()
    'succeeded'
    ('札记.txt', 1)
    '读书'
    'succeeded'
    3

子包
    workbench 组装工作台、派生快照、管理退出。tasks 调度任务和确认。
    sources 导入和查询原文，analysis 切换时段和执行分析，cloud 预览与生成词云，
    settings 读写用户偏好与词表，向工作区同步分析条件。
"""

from wordkeep.application.settings import Preferences
from wordkeep.application.sources import ImportReview
from wordkeep.application.tasks import Operation, Reason, Status, Task
from wordkeep.application.workbench import (
    Action,
    AnalysisSettings,
    DateDraft,
    Interaction,
    Output,
    Snapshot,
    TermCount,
    Version,
    WordChange,
    WordListSummary,
    WorkbenchAPI,
)
from wordkeep.domain.workspace import Revision

__all__ = [
    "Action",
    "AnalysisSettings",
    "DateDraft",
    "ImportReview",
    "Interaction",
    "Operation",
    "Preferences",
    "Reason",
    "Revision",
    "Output",
    "Snapshot",
    "Status",
    "Task",
    "TermCount",
    "Version",
    "WordChange",
    "WordListSummary",
    "WorkbenchAPI",
]
