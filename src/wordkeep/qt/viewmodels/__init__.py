"""把同一个工作台连接到 Qt Quick。

Workbench(preferences) 公开 api 供 Python 操作，QML 通过属性、槽和变化通知
访问同一份业务状态。articles 处理导入清单与阅读，studio 负责词云和蒙版，
card 准备分享卡预览与导出，settings 管理当前设置页。
窗口关闭前调用 requestClose，销毁时调用 shutdown。
"""

from wordkeep.qt.viewmodels.controller import Workbench

__all__ = ["Workbench"]
