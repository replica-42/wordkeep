"""在窗口生命周期内运行本机 Streamable HTTP 服务。

Connection(api, post, settings, resources, notify) 接受窗口的投递、资源查询
和状态回调。start() 绑定本机端口，stop() 撤销访问并终止服务。
"""

from wordkeep.agent.connection.service import Connection

__all__ = ["Connection"]
