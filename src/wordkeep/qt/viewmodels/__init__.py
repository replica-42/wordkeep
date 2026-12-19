"""把同一个工作台连接到 Qt Quick。

Workbench(preferences, *, runner=None) 接收用户偏好和可选的分词运行器。
Python 通过 api 发起操作，QML 通过属性、槽和 changed 信号访问同一份业务状态。
imports 处理导入清单，documents 统一原文与命中阅读，studio 负责词云和蒙版，
card 准备分享卡预览与导出，
settings 管理当前设置页，agent 随窗口管理本机 MCP 服务和文件夹授权。

requestClose() 返回窗口能否立即关闭。关闭前需要等待任务或处理设置草稿时，
通过 closeReady 通知窗口继续关闭。销毁时调用 shutdown() 释放预览和工作台。
"""

from wordkeep.qt.viewmodels.controller import Workbench

__all__ = ["Workbench"]
