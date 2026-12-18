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
    unavailable(action) 接收 Action，返回阻止操作的 Reason 或 None。
    快照的 revision 是当前 Revision，task 是前台任务的 Task 快照或 None。
    set_interaction(Interaction(...)) 用于报告设置页和对话框状态。

    命令返回 Operation。status 使用 Status 枚举，RUNNING、CANCELLING 和
    WAITING 表示操作尚未完成。
    reason 表示等待或阻止原因，error 保存失败说明。通过 changed.connect(fn)
    订阅工作台或单次操作的变化，fn 为无参回调，返回值用于取消订阅。

    import_files(paths, *, append=False) 读取记录或文章。操作进入 WAITING 后，
    reason 为 IMPORT_REVIEW 时，从 import_review 取得 ImportReview 清单，
    用 accept_import(selected) 提交从 0 开始的行号。reason 为 CONFIRM_REPLACE
    时用 confirm_replace(accepted) 确认或放弃替换。两者均可用 cancel_import 取消。
    每一步可传入原 task_id。cancel(task_id) 请求中断正在执行的可取消任务。
    append=True 时追加新文件，已在列表中的来源会跳过。remove_article(key)
    仅从本次分析移除文章，移除最后一篇前需要确认。

    set_year(year) 选择分析年份，None 表示全部记录。set_dates(start, end)
    包含首尾两天。set_review_year(year) 单独切换回顾年份，保留主分析范围。
    set_period(kind, key) 指定回顾年份内的月、日或小时，clear_period() 恢复全年。
    analyze() 分析当前范围，analyze_year() 计算年度关键词。两者优先复用有效结果。
    edit_word_list(kind) 返回整表编辑器，保存和冲突处理共用当前工作区。
    set_word_membership(words, target) 一次保存一个或多个词的归属，target
    为 Membership.DICTIONARY、STOPWORDS 或 NORMAL。词表变更后清除失效结果，
    由调用方另行发起分析。
    initialize_layout 接收可用的字体和配色，clear_cache 释放分析缓存和标注器。
    set_layout 设置画布、字体、最多词数（max_words）、倍率及配色，
    generate_cloud() 生成词云，传入 force=True 可重新排版。
    set_mask 接受图片路径、已确认的文字蒙版或 None。export_png(path,
    expected=revision) 与 export_glyph_zip 按版本导出。

    >>> from pathlib import Path
    >>> from tempfile import TemporaryDirectory
    >>> with TemporaryDirectory() as folder:
    ...     root = Path(folder)
    ...     path = root / "札记.txt"
    ...     _ = path.write_text("清晨读书。", encoding="utf-8")
    ...     api = WorkbenchAPI(Preferences(root / "profile"))
    ...     api.import_files([path]).status.value
    ...     api.snapshot().filename, api.snapshot().scope_count
    ...     api.shutdown()
    'succeeded'
    ('札记.txt', 1)

子包
    workbench 组装工作台、派生快照、管理退出。tasks 调度任务和确认。
    sources 导入原文，analysis 切换时段和执行分析，cloud 预览与生成词云，
    settings 读写用户偏好与词表，向工作区同步分析条件。
"""

from wordkeep.application.settings import Preferences
from wordkeep.application.sources import ImportReview
from wordkeep.application.tasks import Operation, Reason, Status, Task
from wordkeep.application.workbench import (
    Action,
    Interaction,
    Snapshot,
    TermCount,
    WorkbenchAPI,
)
from wordkeep.domain.workspace import Revision

__all__ = [
    "Action",
    "ImportReview",
    "Interaction",
    "Operation",
    "Preferences",
    "Reason",
    "Revision",
    "Snapshot",
    "Status",
    "Task",
    "TermCount",
    "WorkbenchAPI",
]
