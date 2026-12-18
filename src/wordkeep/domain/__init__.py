"""维护一个工作区的原文、时段、分析条件、词表草稿和成图状态。

原文与时段
    workspace.Workspace 是每个工作台唯一的可写业务状态。load_records 接收
    来源路径和有序的 Record，支持日期筛选、年度统计和原文摘句。普通文章
    使用 replace_articles 或 append_articles，按来源和正文判定更新与重复。

分析与缓存
    configure 接收 AnalysisInputs。request(annual=False) 捕获有序原文、
    时段和条件，返回 AnalysisRequest。lookup 命中时返回 AnalysisResult，
    未命中时返回 None。accept_analysis 核对请求后提交结果，同一原文范围的
    主分析重算可返回 AnalysisDiff。annual=True 用于单独的年度回顾。

    每个工作区缓存最近使用的八组有序原文及其分析结果。来源或分析条件
    变化时清空缓存，切换时段时可以复用。edits 保存词频表修改草稿，
    WordListSnapshot 记录两张词表的原文和生效词条。

成图
    set_layout 更新排版。accept_output 以 revision 核对成图归属。
    export_png 返回当前可导出的 PNG 字节，失效时返回 None。

示例
    >>> from wordkeep.domain.workspace import Workspace
    >>> from wordkeep.domain.analysis import AnalysisInputs
    >>> from wordkeep.domain.articles import pasted
    >>> from wordkeep.engines.analysis import AnalysisResult
    >>> work = Workspace()
    >>> work.configure(AnalysisInputs())
    >>> work.append_articles((pasted("随笔", "今天读书。"),))
    >>> request = work.request()
    >>> work.lookup(request) is None
    True
    >>> empty = AnalysisResult((), 1, 1)
    >>> work.accept_analysis(request, empty)
    >>> work.lookup(request) is empty
    True
"""
