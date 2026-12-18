"""拾言（Wordkeep）的工作台、计算引擎与本地资源。

application 组织导入、词表保存和工作区恢复。domain 管理单一工作区的
业务状态和有效性。engines.analysis 从原文统计词频，engines.cloud
按词频生成图像。infrastructure 处理文件、字体、模型资源和内存查询。

模块的调用入口、入参、结果与示例见各包的文档字符串。
"""
