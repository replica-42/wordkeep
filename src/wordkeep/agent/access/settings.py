"""保存本机 Agent 连接开关和访问令牌。"""

import json
import secrets
from dataclasses import dataclass, field, replace
from pathlib import Path

from wordkeep.infrastructure.storage import atomic_write

PORT = 17942


@dataclass(frozen=True, slots=True)
class AgentSettings:
    """令牌只写入本地配置和用户主动复制的请求头。"""

    enabled: bool = False
    token: str = field(default="", repr=False)

    @classmethod
    def load(cls, profile: Path) -> AgentSettings:
        """首次打开时关闭服务。损坏的配置由设置页提示用户重新配置。"""
        try:
            data = json.loads((profile / "agent.json").read_text(encoding="utf-8"))
        except FileNotFoundError:
            return cls()
        if not isinstance(data, dict) or type(data.get("enabled")) is not bool:
            raise ValueError("连接配置格式无效")
        token = data.get("token", "")
        if (
            not isinstance(token, str)
            or (token or data["enabled"])
            and (len(token) < 32 or not token.isascii() or not token.isprintable())
        ):
            raise ValueError("请重置连接令牌")

        # 旧配置中的目录字段随下一次保存移除，客户端仍可沿用原令牌。
        return cls(data["enabled"], token)

    def save(self, profile: Path) -> None:
        """只写回连接开关和访问令牌。"""
        atomic_write(
            profile / "agent.json",
            json.dumps(dict(enabled=self.enabled, token=self.token), indent=2),
        )

    def rotated(self) -> AgentSettings:
        """生成新的随机访问令牌，保留连接开关。"""
        return replace(self, token=secrets.token_urlsafe(32))
