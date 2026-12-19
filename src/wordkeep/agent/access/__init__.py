"""管理本机 MCP 连接配置。

AgentSettings.load(profile) 恢复连接开关和端口，首次启动默认启用 PORT。
save(profile) 将这两项选择原子写回用户目录的 agent.json。
"""

from wordkeep.agent.access.settings import PORT, AgentSettings

__all__ = ["PORT", "AgentSettings"]
