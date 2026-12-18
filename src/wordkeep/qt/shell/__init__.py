"""管理应用窗口、macOS 单实例和安装包卸载。

Desktop.open_window 为窗口创建工作台，close_window 结束任务并释放引擎。
Desktop.claim_instance 获得当前配置目录的窗口所有权，或通知已有实例激活。
"""

from wordkeep.qt.shell.desktop import Desktop

__all__ = ["Desktop"]
