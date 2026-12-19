"""在独立线程运行 HTTP 事件循环，窗口停止服务时立即撤销工具访问。"""

import asyncio
import errno
import logging
import socket
from collections.abc import Callable
from threading import Thread
from typing import TYPE_CHECKING

from wordkeep.agent.access import PORT
from wordkeep.agent.tools import Bridge, Focus, Resources
from wordkeep.application import WorkbenchAPI
from wordkeep.application.tasks import Dispatch

if TYPE_CHECKING:
    import uvicorn

logger = logging.getLogger(__name__)


def local_url(port: int = PORT) -> str:
    """提供本机服务地址，未启动时也可用默认端口生成安装指令。"""
    return f"http://127.0.0.1:{port}/mcp"


class Connection:
    """为一个窗口在指定的本机端口监听，端口变更时由窗口重建服务。"""

    def __init__(
        self,
        api: WorkbenchAPI,
        post: Dispatch,
        resources: Resources,
        notify: Callable[[str], None],
        *,
        focus: Callable[[], Focus] = Focus,
        port: int = PORT,
        version: str = "dev",
    ) -> None:
        """由 notify 在窗口线程接收启动结果，空字符串表示服务就绪。"""
        self.bridge = Bridge(api, post, focus)
        self.resources = resources
        self.port = port
        self.version = version
        self._notify = notify
        self._server: uvicorn.Server | None = None
        self._thread = Thread(target=self._run, name="wordkeep-mcp", daemon=True)

    @property
    def url(self) -> str:
        """当前实例的本机地址。"""
        return local_url(self.port)

    def start(self) -> None:
        """启用后在后台加载 SDK 和监听端口。"""
        self._thread.start()

    def _signal(self, message: str) -> None:
        """窗口切换设置后丢弃旧服务迟到的通知。"""
        if not self.bridge.closed.is_set():
            self.bridge.post(
                lambda: None if self.bridge.closed.is_set() else self._notify(message)
            )

    def _run(self) -> None:
        """先独占本机端口，绑定失败时保留窗口和已有工作内容。"""
        try:
            with socket.create_server(("127.0.0.1", self.port)) as listener:
                self.port = listener.getsockname()[1]
                asyncio.run(self._serve(listener))
        except OSError as error:
            logger.warning("本机 MCP 服务监听失败 %s", error)
            if error.errno in (errno.EADDRINUSE, 10048):
                self._signal(f"端口 {self.port} 已被占用，MCP 服务未启动。")
            else:
                self._signal(
                    f"MCP 无法监听端口 {self.port}，请更换端口或查看应用日志。"
                )
        except Exception:
            logger.exception("本机 MCP 服务异常退出")
            self._signal("MCP 服务启动失败，请查看应用日志。")

    async def _serve(self, listener: socket.socket) -> None:
        """只在启用后导入服务器模块，限定本机请求的目标和来源。"""
        import uvicorn
        from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
        from mcp.server.transport_security import TransportSecuritySettings
        from starlette.datastructures import Headers
        from starlette.responses import Response
        from starlette.types import Receive, Scope, Send

        from wordkeep.agent.tools import make_server

        address = f"127.0.0.1:{self.port}"
        manager = StreamableHTTPSessionManager(
            make_server(self.bridge, self.resources, self.version),
            stateless=True,
            security_settings=TransportSecuritySettings(
                allowed_hosts=[address], allowed_origins=[f"http://{address}"]
            ),
        )

        async def app(scope: Scope, receive: Receive, send: Send) -> None:
            """验证请求目标和来源。进度通过对应 POST 的事件流发送。"""
            headers = Headers(scope=scope)
            if scope["path"] != "/mcp":
                reply = Response(status_code=404)
            elif self.bridge.closed.is_set():
                reply = Response(status_code=503)
            elif headers.getlist("host") != [address]:
                reply = Response(status_code=421)
            elif headers.getlist("origin") not in ([], [f"http://{address}"]):
                reply = Response(status_code=403)
            elif scope["method"] != "POST":
                reply = Response(status_code=405, headers={"Allow": "POST"})
            else:
                await manager.handle_request(scope, receive, send)
                return
            await reply(scope, receive, send)

        server = uvicorn.Server(
            uvicorn.Config(
                app,
                loop="asyncio",
                http="h11",
                ws="none",
                lifespan="off",
                log_config=None,
                access_log=False,
                proxy_headers=False,
                timeout_graceful_shutdown=1,
            )
        )
        self._server = server
        if self.bridge.closed.is_set():
            return
        async with manager.run():
            self._signal("")
            await server.serve(sockets=[listener])

    def stop(self) -> None:
        """先解除工作台订阅，再结束 HTTP 监听，允许同一端口立即重开。"""
        self.bridge.close()
        if self._server is not None:
            self._server.should_exit = True
        if self._thread.is_alive():
            self._thread.join()
