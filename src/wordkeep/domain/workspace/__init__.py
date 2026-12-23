"""维护一个工作台的唯一可写业务状态。

Workspace(layout=...) 接收初始排版。用 configure(inputs) 同步分析设置和词表，
再用 replace_documents(documents) 替换全部原文，append_documents(documents)
追加原文，remove_document(key) 按内部标识移除一篇。documents 是有序原文元组，
列表、检索和主分析共用 visible_documents 的顺序和标识。source 只区分导入来源，
时间筛选和年度统计取决于 timeline 中有日期的原文。
file_counts 从全部原文按文件路径汇总篇数。remove_file(path) 一次移除同一文件的
全部原文，包括同一 ZIP 内的不同成员，文件夹中的普通文章按各自路径区分。

替换后默认选择全部内容和最新回顾年份。追加保留当前筛选，移除后筛选结果为空时
回到全部。增删时保留仍有原文的回顾年份，否则选择剩余的最新年份。
set_scope(scope) 可选 Scope.ALL、Scope.UNDATED 或 AnalysisRange。set_year(None)
回到全部内容。只切换回顾年份使用 set_review_year(year)。

set_period(kind, key, year=...) 同时设置回顾年份和分析时段，省略年份时沿用当前回顾。
request() 生成当前分析范围的请求，request(annual=True) 取回顾年份的所有记录。
missing_count 给出主范围待分词篇数。statistics_for(request) 按标识取出已有统计。
lookup(request) 复用可见结果，accept_analysis(request, result, added=...) 同时
提交新增统计和完整汇总。已分析的空篇也保留，清理缓存时保留正在展示的结果。
主分析与年度分析分别校验工作台标识、版本、范围和有序输入。切换主分析范围保留
年度请求，只切换回顾年份保留主分析。已提交的结果可按相同的有序输入复用。
增删原文后，当前范围及有序输入保持一致时保留词频和成图。年度关键词单独按回顾
年份及该年原文判断。来源变化后旧请求失效，替换全部或改变生效词表会清空统计。
最少出现次数只在汇总后生效。
stale_reason 给出当前分析需要重算的原因。

set_layout(layout) 更新排版，mask_defaults() 从已应用的蒙版或当前画布取得
文字参数。revision 返回不可变的 Revision，包含工作台标识、来源、范围、分析、排版和图片
版本。accept_output(revision, result) 按生成前的版本接收成图。export_png 属性
返回当前可导出的 PNG 字节，没有有效成图时返回 None。

>>> work = Workspace()
>>> work.revision.source, work.export_png is None
(0, True)
"""

from wordkeep.domain.workspace.state import Revision, SourceKind, Workspace

__all__ = ["Revision", "SourceKind", "Workspace"]
