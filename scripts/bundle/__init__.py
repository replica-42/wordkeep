"""拾言桌面发行工具。

在仓库根目录运行 python -m scripts.bundle freeze 生成应用，
用 dist 追加当前平台的安装包。可用 --version 指定发行版本，
默认读取 pyproject.toml。输出位于 dist/ 与 dist/installer/。

resources 为 PyInstaller 提供资源清单，licenses 根据成品收集许可，
signing 对接系统签名工具。运行时只读取成品内的文件。
"""
