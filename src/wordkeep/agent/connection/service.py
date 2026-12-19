"""在独立线程运行 HTTP 事件循环，窗口停止服务时立即撤销工具访问。"""

import asyncio
import logging
import socket
from collections.abc import Callable
from threading import Thread
from typing import TYPE_CHECKING

from wordkeep.agent.access import PORT, AgentSettings
from wordkeep.agent.tools import Bridge, Resources
from wordkeep.application import WorkbenchAPI
from wordkeep.application.tasks import Dispatch

if TYPE_CHECKING:
    import uvicorn

logger = logging.getLogger(__name__)


class Connection:
    """一个窗口的一次监听。启动时固定当前授权，修改授权后重新绑定。"""

    def __init__(
        self,
        api: WorkbenchAPI,
        post: Dispatch,
        settings: AgentSettings,
        resources: Resources,
        notify: Callable[[str], None],
        *,
        port: int = PORT,
        version: str = "dev",
    ) -> None:
        """由 notify 在窗口线程接收启动结果，空字符串表示服务就绪。"""
        self.bridge = Bridge(api, post)
        self.settings = settings
        self.resources = resources
        self.port = port
        self.version = version
        self._notify = notify
        self._server: uvicorn.Server | None = None
        self._thread = Thread(target=self._run, name="wordkeep-mcp", daemon=True)

    @property
    def url(self) -> str:
        """当前实例的本机地址。"""
        return f"http://127.0.0.1:{self.port}/mcp"

    def start(self) -> None:
        """启用后在后台加载 SDK 和监听端口。"""
        if not self.settings.enabled or not self.settings.token:
            raise ValueError("请先启用连接并创建令牌")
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
            self._signal(f"无法监听端口 {self.port}，请检查其他窗口是否已启用连接。")
        except Exception:
            logger.exception("本机 MCP 服务异常退出")
            self._signal("服务启动失败，请查看应用日志。")

    async def _serve(self, listener: socket.socket) -> None:
        """只在启用后导入服务器模块。每个 HTTP 请求均重新校验授权。"""
        import secrets

        import uvicorn
        from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
        from mcp.server.transport_security import TransportSecuritySettings
        from starlette.datastructures import Headers
        from starlette.responses import Response
        from starlette.types import Receive, Scope, Send

        from wordkeep.agent.tools import make_server

        address = f"127.0.0.1:{self.port}"
        auth = f"Bearer {self.settings.token}".encode("ascii")
        manager = StreamableHTTPSessionManager(
            make_server(self.bridge, self.settings, self.resources, self.version),
            stateless=True,
            security_settings=TransportSecuritySettings(
                allowed_hosts=[address], allowed_origins=[f"http://{address}"]
            ),
        )

        async def app(scope: Scope, receive: Receive, send: Send) -> None:
            """验证请求目标、来源和令牌。进度通过对应 POST 的事件流发送。"""
            headers = Headers(scope=scope)
            keys = headers.getlist("authorization")
            if scope["path"] != "/mcp":
                reply = Response(status_code=404)
            elif self.bridge.closed.is_set():
                reply = Response(status_code=503)
            elif headers.getlist("host") != [address]:
                reply = Response(status_code=421)
            elif headers.getlist("origin") not in ([], [f"http://{address}"]):
                reply = Response(status_code=403)
            elif len(keys) != 1 or not secrets.compare_digest(
                keys[0].encode("latin-1"), auth
            ):
                reply = Response(
                    status_code=401, headers={"WWW-Authenticate": "Bearer"}
                )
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
