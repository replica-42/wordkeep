"""维护一个工作区的原文、时段、分析条件、词表和成图状态。

子包
    workspace 统一维护业务状态和版本。sources 定义原文、时段和年度统计，
    analysis 管理分析结果及缓存，wordlists 管理词表快照与归属规则，
    cloud 定义排版和成图的有效性。

原文与时段
    workspace.Workspace 是每个工作台唯一的可写业务状态。load_records 接收
    来源路径和带日期的 Document，支持日期筛选、年度统计和原文摘句。普通文件
    使用 replace_articles 或 append_articles，按文件来源和正文判断重复。

分析与缓存
    configure 接收 AnalysisInputs。request(annual=False) 捕获有序原文、
    时段和条件，返回 AnalysisRequest。matches(request) 判断原请求是否仍然
    匹配当前来源、分析范围与配置。lookup 命中时返回 AnalysisResult，
    未命中时返回 None。accept_analysis 核对请求后提交当前结果。
    annual=True 用于单独的年度回顾。

    每个工作区缓存最近使用的八组有序原文及其分析结果。来源或分析条件
    变化时清空缓存，切换时段时可以复用。
    WordListSnapshot 记录两张词表的原文和生效词条。

成图
    set_layout 更新排版。accept_output 以 revision 核对成图归属。
    export_png 返回当前可导出的 PNG 字节，失效时返回 None。

示例
    >>> from wordkeep.domain.workspace import Workspace
    >>> from wordkeep.domain.analysis import AnalysisInputs
    >>> from pathlib import Path
    >>> from wordkeep.domain.sources import Document, DocumentOrigin
    >>> from wordkeep.engines.analysis import AnalysisResult, Post
    >>> work = Workspace()
    >>> work.configure(AnalysisInputs())
    >>> post = Post("1", "今天读书。")
    >>> note = Document(post, DocumentOrigin(Path("随笔.txt")), title="随笔.txt")
    >>> work.append_articles((note,))
    >>> request = work.request()
    >>> work.lookup(request) is None
    True
    >>> empty = AnalysisResult((), 1, 1)
    >>> work.accept_analysis(request, empty)
    >>> work.lookup(request) is empty
    True
"""
