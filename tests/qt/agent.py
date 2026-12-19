"""在真实 Qt 事件循环中调用本机 MCP 服务。"""

import asyncio
from concurrent.futures import ThreadPoolExecutor

from PySide6.QtCore import QObject, Signal

from tests.agent.client import client
from wordkeep.qt.adapters import app_version


class ClientRequest(QObject):
    """将客户端线程的请求完成通知投回窗口的事件循环。"""

    finished = Signal()


def remote(ui, action):
    """在独立客户端线程运行请求，窗口线程持续交付工作台回调。"""
    url = ui.work.agent.state["url"]

    async def invoke():
        async with client(url, version=app_version()) as session:
            return await action(session)

    request = ClientRequest()
    ui.step("等待 MCP 客户端完成")
    with ThreadPoolExecutor(1) as worker:
        with ui.qtbot.waitSignal(request.finished, timeout=90_000):
            future = worker.submit(asyncio.run, invoke())
            future.add_done_callback(lambda _: request.finished.emit())
        return future.result()


def running(ui):
    """等待服务绑定完成，遇到启动失败时显示具体消息。"""
    ui.wait(
        lambda: ui.work.agent.state["running"] or ui.work.agent.state["error"],
        "启动本机 MCP 服务",
        timeout=30,
    )
    assert not ui.work.agent.state["error"], ui.work.agent.state["error"]
