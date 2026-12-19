"""保存本机 Agent 连接开关和监听端口。"""

import json
from dataclasses import dataclass
from pathlib import Path

from wordkeep.infrastructure.storage import atomic_write

PORT = 17942


@dataclass(frozen=True, slots=True)
class AgentSettings:
    """连接默认启用，端口固定到用户选择的值。"""

    enabled: bool = True
    port: int = PORT

    def __post_init__(self) -> None:
        """配置文件和界面共用同一组校验，排除自动分配端口的 0。"""
        if type(self.enabled) is not bool:
            raise ValueError("连接开关格式无效")
        if type(self.port) is not int or not 1 <= self.port <= 65535:
            raise ValueError("端口应为 1 到 65535 之间的整数。")

    @classmethod
    def load(cls, profile: Path) -> AgentSettings:
        """首次启动直接使用默认值，旧版配置保留开关并清理废弃字段。"""
        path = profile / "agent.json"
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return cls()
        if not isinstance(data, dict) or "enabled" not in data:
            raise ValueError("连接配置格式无效")
        settings = cls(enabled=data["enabled"], port=data.get("port", PORT))
        if "port" not in data:
            settings.save(profile)
        return settings

    def save(self, profile: Path) -> None:
        """原子写回开关和端口。"""
        profile.mkdir(parents=True, exist_ok=True)
        atomic_write(
            profile / "agent.json",
            json.dumps(dict(enabled=self.enabled, port=self.port), indent=2),
        )
