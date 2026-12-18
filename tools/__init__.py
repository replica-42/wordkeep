"""拾言的仓库维护工具。

models 准备分词模型，bundle 构建桌面应用和安装包。
两者共用仓库根目录 ROOT，用 checked_path 限定文件位置，用 digest 核对摘要。
"""

from tools.files import ROOT, checked_path, digest

__all__ = ["ROOT", "checked_path", "digest"]
