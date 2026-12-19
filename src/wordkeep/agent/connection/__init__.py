"""在窗口生命周期内运行本机 Streamable HTTP 服务。

Connection(api, post, resources, notify, focus=..., port=PORT) 接受窗口的投递、
资源查询、状态回调和阅读位置查询。start() 绑定本机端口，stop() 终止服务。
local_url(port) 返回指定端口的本机地址，省略端口时使用默认值。
"""

from wordkeep.agent.connection.service import Connection, local_url

__all__ = ["Connection", "local_url"]
