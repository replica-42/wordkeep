"""在宿主线程调用共享工作台。

Bridge(api, post) 将查询和命令投递到窗口并等待 Operation 变化。
resources 回调返回可选字体和调色盘。make_server 在服务线程加载 MCP SDK。
"""

from typing import TYPE_CHECKING, Any

from wordkeep.agent.access import AgentSettings
from wordkeep.agent.tools.bridge import Bridge
from wordkeep.agent.tools.state import Resources

if TYPE_CHECKING:
    from mcp.server.lowlevel import Server

__all__ = ["Bridge", "Resources", "make_server"]


def make_server(
    bridge: Bridge, access: AgentSettings, resources: Resources, version: str
) -> Server[Any, Any]:
    """在用户启用本机连接后加载协议依赖并注册工具。"""
    from wordkeep.agent.tools import protocol

    return protocol.make_server(bridge, access, resources, version)
