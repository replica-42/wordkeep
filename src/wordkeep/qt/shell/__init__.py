"""管理应用窗口、macOS 单实例和安装包卸载。

Desktop(app, preferences, qml) 接收 QGuiApplication、用户偏好和 Main.qml
所在目录。claim_instance() 在取得当前配置目录的实例锁时返回 True，已运行
时向原窗口发送激活请求并返回 False。

open_window() 创建工作台并加载主窗口，返回加载是否成功。activate() 显示
现有窗口或重建已关闭的窗口。close_window() 结束任务并释放 QML 引擎。
"""

from wordkeep.qt.shell.desktop import Desktop

__all__ = ["Desktop"]
