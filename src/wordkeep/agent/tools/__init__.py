"""在宿主线程调用共享工作台。

Bridge(api, post, focus) 将查询和命令投递到窗口并等待 Operation 变化。
get_state 在窗口线程调用 focus()，按需附上 Focus 中的原文标识和词语。
resources 回调返回可选字体和调色盘。make_server 在服务线程加载 MCP SDK。
原文查询、阅读和移除共用当前范围内的 document_id。remove_article 沿用公开工具名，
支持记录和普通文章。修改原文前通过 expected_version 核对共享工作台的版本。
list_files 按文件列出工作区所有来源，remove_file 使用返回的路径和版本请求整份移除。
助手按用户意图确认本次导入和移除，窗口已有的手动确认仍由用户处理。
import_files 提交全部有效文件，返回导入篇数、重复项、失败项和扫描跳过统计。
导入原文、读取图片及导出成图均使用客户端提供的本机绝对路径。
原文查询分页和单次请求的参数上限由 arguments 中的工具模型定义。
"""

from typing import TYPE_CHECKING, Any

from wordkeep.agent.tools.bridge import Bridge, Focus
from wordkeep.agent.tools.state import Resources

if TYPE_CHECKING:
    from mcp.server.lowlevel import Server

__all__ = ["Bridge", "Focus", "Resources", "make_server"]


def make_server(bridge: Bridge, resources: Resources, version: str) -> Server[Any, Any]:
    """在用户启用本机连接后加载协议依赖并注册工具。"""
    from wordkeep.agent.tools import protocol

    return protocol.make_server(bridge, resources, version)
