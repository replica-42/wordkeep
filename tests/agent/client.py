"""用官方 SDK 建立连接并校验协议响应。"""

import base64
import json
from contextlib import asynccontextmanager
from io import BytesIO

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from PIL import Image


@asynccontextmanager
async def client(url, token, *, version=None):
    """使用 HTTP 客户端的授权请求头完成真实握手。"""
    async with httpx.AsyncClient(
        headers={"Authorization": f"Bearer {token}"}, trust_env=False, timeout=30
    ) as http:
        async with streamable_http_client(url, http_client=http) as (reader, writer, _):
            async with ClientSession(reader, writer) as session:
                result = await session.initialize()
                assert result.serverInfo.name == "wordkeep"
                if version is not None:
                    assert result.serverInfo.version == version
                yield session


async def call(session, name, *, error=None, **kwargs):
    """核对工具文本和结构化数据，并检查业务错误码。"""
    result = await session.call_tool(name, kwargs)
    data = result.structuredContent
    assert data is not None, result
    assert json.loads(result.content[0].text) == data
    assert result.isError == bool(error), data
    if error:
        assert data["reason"] == error, data
    if data.get("image_kind"):
        with Image.open(BytesIO(base64.b64decode(result.content[1].data))) as image:
            assert max(image.size) <= 640 and image.format == "PNG"
    return data
