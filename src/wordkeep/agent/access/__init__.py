"""管理本机连接授权。

AgentSettings.load(profile) 恢复开关、令牌和三种目录。save(profile) 原子写回。
read_path 和 destination 分别核对读取范围及导出名称。未授权的目录默认不可用。
"""

from wordkeep.agent.access.settings import PORT, AccessDenied, AgentSettings

__all__ = ["PORT", "AccessDenied", "AgentSettings"]
