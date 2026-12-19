"""拾言（Wordkeep）的工作台、计算引擎与本地资源。

application.WorkbenchAPI 组织工作台命令、查询、任务与确认。domain 管理单一工作区的
业务状态和有效性。engines.analysis 从原文统计词频，engines.cloud
按词频生成图像。infrastructure 处理文件、字体、模型资源和内存查询。

agent 通过本机 MCP 服务调用当前窗口的 WorkbenchAPI。
qt 负责桌面宿主、界面绑定与系统交互。使用 python -m wordkeep 启动。

模块的调用入口、入参、结果与示例见各包的文档字符串。
"""
