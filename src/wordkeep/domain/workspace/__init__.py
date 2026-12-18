"""维护一个工作台的唯一可写业务状态。

Workspace 接收初始排版，mask_defaults() 从已应用的蒙版或当前画布取得文字参数。
载入记录或文章后，request() 获取分析输入，accept_analysis() 提交结果。
set_layout() 更新排版，accept_output() 核对生成时的版本并接收成图。

revision 返回不可变的 Revision，包含来源、时段、分析、排版和图片版本。
export_png 只返回当前可导出的 PNG 字节。输入发生实质变化时清除失效结果。

>>> work = Workspace()
>>> work.revision.source, work.export_png is None
(0, True)
"""

from wordkeep.domain.workspace.state import Revision, Workspace

__all__ = ["Revision", "Workspace"]
