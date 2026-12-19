"""管理本机 MCP 连接配置。

AgentSettings.load(profile) 恢复开关和令牌，save(profile) 原子写回。
rotated() 返回使用新令牌的配置。文件位置由调用工具的客户端提供。
"""

from wordkeep.agent.access.settings import PORT, AgentSettings

__all__ = ["PORT", "AgentSettings"]
