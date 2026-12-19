"""向 MCP 客户端公开工具清单、调用结果、进度与 PNG 缩略图。"""

import asyncio
import base64
import json
import logging
from io import BytesIO
from typing import Any

from mcp import types
from mcp.server.lowlevel import Server
from PIL import Image
from pydantic import ValidationError

from wordkeep.agent.access import AccessDenied, AgentSettings
from wordkeep.agent.tools.arguments import RULES, TOOLS
from wordkeep.agent.tools.bridge import Bridge, Data, Reply
from wordkeep.agent.tools.commands import Commands, blocked
from wordkeep.agent.tools.state import Resources

logger = logging.getLogger(__name__)
READ_ONLY = {
    "get_state",
    "list_terms",
    "search_documents",
    "read_document",
    "get_word_lists",
    "preview_mask",
}


def thumbnail(data: bytes) -> types.ImageContent:
    """在后台按原始宽高比缩小到最长边 640 像素，统一输出 PNG。"""
    with Image.open(BytesIO(data)) as image:
        sample = image.convert("RGBA")
        sample.thumbnail((640, 640), Image.Resampling.LANCZOS)
        buffer = BytesIO()
        sample.save(buffer, format="PNG")
    return types.ImageContent(
        type="image",
        mimeType="image/png",
        data=base64.b64encode(buffer.getvalue()).decode("ascii"),
    )


async def response(reply: Reply, *, cancelling: bool = False) -> types.CallToolResult:
    """为支持结构化结果和只读取文本的客户端提供相同内容。"""
    data = reply.data
    failed = data["status"] in ("blocked", "failed") or (
        data["status"] == "cancelled" and not cancelling
    )
    content: list[types.ContentBlock] = [
        types.TextContent(
            type="text",
            text=json.dumps(data, ensure_ascii=False, separators=(",", ":")),
        )
    ]
    if reply.image:
        content.append(await asyncio.to_thread(thumbnail, reply.image))
    return types.CallToolResult(content=content, structuredContent=data, isError=failed)


def make_server(
    bridge: Bridge, access: AgentSettings, resources: Resources, version: str
) -> Server[Any, Any]:
    """注册当前窗口的工具，客户端共用工作台，每个请求单独校验参数。"""
    server: Server[Any, Any] = Server(
        "wordkeep",
        version=version,
        instructions=(
            "先调用 get_state。写操作原样传入最新 version 作为 expected_version。"
            "revision_changed 时重新确认用户意图，waiting 时等待用户在拾言窗口操作。"
            "取消等待不会取消窗口任务，请使用 cancel_task。" + RULES
        ),
    )
    commands = Commands(bridge, access, resources)

    async def available() -> list[types.Tool]:
        """直接从参数模型生成工具输入约束。"""
        result = []
        for name, model in TOOLS.items():
            schema = model.model_json_schema()
            description = str(schema.pop("description", ""))
            if name in ("get_word_lists", "set_word_membership"):
                description += RULES
            result.append(
                types.Tool(
                    name=name,
                    inputSchema=schema,
                    description=description,
                    annotations=types.ToolAnnotations(
                        readOnlyHint=name in READ_ONLY, openWorldHint=False
                    ),
                )
            )
        return result

    async def invoke(name: str, arguments: Data) -> types.CallToolResult:
        """将业务受限和参数错误作为结构化工具结果返回。"""
        context = server.request_context
        token = context.meta.progressToken if context.meta else None

        async def report(completed: int, total: int) -> None:
            """仅对主动请求进度的客户端转发通知。"""
            if token is not None:
                await context.session.send_progress_notification(
                    token, completed, total, related_request_id=str(context.request_id)
                )

        model = TOOLS.get(name)
        if model is None:
            return await response(blocked("unknown_tool"))
        try:
            request = model.model_validate(arguments)
            reply = await commands.run(request, report)
            return await response(reply, cancelling=name == "cancel_task")
        except ValidationError as error:
            fields = [
                ".".join(map(str, item["loc"]))
                for item in error.errors(include_input=False)
            ]
            return await response(
                Reply(
                    dict(
                        status="blocked",
                        reason="invalid_argument",
                        fields=fields,
                        message="请检查参数 " + "、".join(fields) + "。",
                    )
                )
            )
        except AccessDenied as exc:
            return await response(
                Reply(dict(status="blocked", reason="access_denied", message=str(exc)))
            )
        except ConnectionError:
            return await response(blocked("closing"))
        except (ValueError, TypeError, OverflowError) as exc:
            return await response(
                Reply(
                    dict(
                        status="blocked",
                        reason="invalid_argument",
                        message=str(exc) or "请检查工具参数。",
                    )
                )
            )
        except OSError as exc:
            return await response(
                Reply(dict(status="blocked", reason="file_error", message=str(exc)))
            )
        except Exception:
            logger.exception("工具执行失败 %s", name)
            return await response(blocked("operation_failed"))

    server.list_tools()(available)  # type: ignore[no-untyped-call]  # SDK 注册器缺少返回注解。
    server.call_tool(validate_input=False)(invoke)
    return server
