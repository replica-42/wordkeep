"""把同一个工作台连接到 Qt Quick。

Workbench(preferences, *, runner=None) 接收用户偏好和可选的分词运行器。
Python 通过 api 发起操作，QML 通过属性、槽和 changed 信号访问同一份业务状态。
imports 处理导入清单、来源文件列表与整份移除，documents 统一原文与命中阅读。
原文搜索按当前范围匹配标题、正文、日期和来源。查询与分页只保存在窗口中，
词频和年度关键词回查沿用分词命中关系，返回原文页时保留原有查询。
studio 负责词云和蒙版，card 准备分享卡预览与导出。
settings 管理设置页，按词语展示已保存的词表，编辑时提供整表文本。
agent 随窗口管理本机 MCP 服务和监听端口，提供插件、技能导出和安装指令。
Reading.focus() 按当前可见的全文、回查词或勾选项为 get_state 提供阅读位置。

时间筛选和年度回顾按快照中的 dated_count 显示。日期覆盖提示统计整个工作区，
分析按钮显示当前范围数量。追加后在状态栏提示新增数量和其中落在范围外的数量。
增删原文时刷新年度日历，保留当前页签，最后一篇带日期的原文移除后回到词云。
用户再次点选同一图表时段会回到该年全年。年度回顾和分享卡由桌面端提供。

requestClose() 返回窗口能否立即关闭。关闭前需要等待任务或确认分析设置或日志级别时，
通过 closeReady 通知窗口继续关闭。销毁时调用 shutdown() 释放预览和工作台。
"""

from wordkeep.qt.viewmodels.controller import Workbench

__all__ = ["Workbench"]
