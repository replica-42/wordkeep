"""准备和导出 HanLP 模型。

在仓库根目录运行 python -m tools.models.prepare，校验并输出推理资源目录。
从 tools.models.prepare 导入 fingerprint 和 prepare。fingerprint() 返回缓存指纹。
prepare(home) 接收模型根目录，按需在独立环境中运行 export.py，
返回可供加载和打包的推理文件目录。
"""
