"""在宿主线程调用共享工作台。

Bridge(api, post) 将查询和命令投递到窗口并等待 Operation 变化。
resources 回调返回可选字体和调色盘。make_server 在服务线程加载 MCP SDK。
原文查询、阅读和移除共用当前范围内的 document_id。remove_article 沿用公开工具名，
支持记录和普通文章。修改原文前通过 expected_version 核对共享工作台的版本。
原文查询分页和单次请求的参数上限由 arguments 中的工具模型定义。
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
