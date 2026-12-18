"""从原文提取词频，按词频排版并渲染词云。

analysis 接受有序原文、词表和筛选参数，返回 AnalysisResult。已有标注器
可直接传给 analyze。AnalysisRunner 负责分批推理和标注器复用。

cloud 接收词频映射、排版参数与可选蒙版，返回图像字节和可复用的布局。
调用方将 AnalysisResult.frequencies 传给 generate_wordcloud 即可衔接
两个引擎。工作区负责保存原文、结果和当前选择。
"""
