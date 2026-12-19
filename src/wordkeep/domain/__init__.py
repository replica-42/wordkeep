"""维护一个工作区的原文、时段、分析条件、词表和成图状态。

子包
    workspace 统一维护业务状态和版本。sources 定义原文、时段和年度统计，
    analysis 管理分析结果及缓存，wordlists 管理词表快照与归属规则，
    cloud 定义排版和成图的有效性。

原文与时段
    workspace.Workspace 通过 replace_documents、append_documents 和
    remove_document 维护一个有序原文集合。visible_documents 给出当前范围
    的原文，timeline 只索引带日期的原文。普通文件按来源和正文判断重复。

分析与缓存
    configure 接收 AnalysisInputs。request(annual=False) 捕获有序原文、
    时段和条件，返回 AnalysisRequest。matches(request) 判断原请求是否仍然
    匹配当前来源、分析范围与配置。lookup 命中时返回 AnalysisResult，
    未命中时返回 None。accept_analysis 核对请求后提交当前结果。
    annual=True 用于单独的年度回顾。

    每个工作区缓存最近使用的八组有序原文及其分析结果。追加和切换时段时按输入复用，
    移除时淘汰包含已移除原文的缓存，替换全部或修改生效的分析条件时清空缓存。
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
    >>> work.append_documents((note,))
    >>> request = work.request()
    >>> work.lookup(request) is None
    True
    >>> empty = AnalysisResult((), 1, 1)
    >>> work.accept_analysis(request, empty)
    >>> work.lookup(work.request()) is empty
    True
"""
