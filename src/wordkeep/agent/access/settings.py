"""保存本机 Agent 连接配置，按用途分别校验文件权限。"""

import json
import secrets
from dataclasses import dataclass, field, replace
from pathlib import Path, PureWindowsPath
from typing import Literal

from wordkeep.infrastructure.storage import atomic_write

PORT = 17942
type Role = Literal["source", "mask", "export"]


class AccessDenied(ValueError):
    """目录未授权或目标文件超出允许范围。"""


@dataclass(frozen=True, slots=True)
class AgentSettings:
    """令牌只写入本地配置和用户主动复制的请求头。"""

    enabled: bool = False
    token: str = field(default="", repr=False)
    source: Path | None = None
    mask: Path | None = None
    export: Path | None = None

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

        def directory(key: Role) -> Path | None:
            """只恢复授权时选定的绝对路径。"""
            value = data.get(key)
            if value is None:
                return None
            if not isinstance(value, str) or not Path(value).is_absolute():
                raise ValueError("授权目录无效")
            return Path(value)

        return cls(
            data["enabled"],
            token,
            directory("source"),
            directory("mask"),
            directory("export"),
        )

    def save(self, profile: Path) -> None:
        """用仅含连接偏好的独立文件保存配置。"""
        data = dict(
            enabled=self.enabled,
            token=self.token,
            source=self.source,
            mask=self.mask,
            export=self.export,
        )
        atomic_write(
            profile / "agent.json",
            json.dumps(data, default=str, ensure_ascii=False, indent=2),
        )

    def rotated(self) -> AgentSettings:
        """生成新的随机访问令牌，保留开关和目录选择。"""
        return replace(self, token=secrets.token_urlsafe(32))

    def folder(self, role: str, value: Path | None) -> AgentSettings:
        """仅允许窗口选择或清除指定用途的目录。"""
        if role not in ("source", "mask", "export"):
            raise ValueError("目录用途无效")
        if value is not None:
            value = value.resolve(strict=True)
            if not value.is_dir():
                raise ValueError("请选择文件夹")
        if role == "source":
            return replace(self, source=value)
        if role == "mask":
            return replace(self, mask=value)
        return replace(self, export=value)

    def _root(self, role: Role) -> Path:
        """授权目录被替换为链接时，要求在窗口重新选择。"""
        root = {"source": self.source, "mask": self.mask, "export": self.export}[role]
        if root is None or not root.is_dir() or root.resolve() != root:
            raise AccessDenied("请在设置中选择对应的授权目录")
        return root

    def read_path(self, role: Literal["source", "mask"], value: str) -> Path:
        """按实际路径检查目录边界，允许相对于授权目录的文件名。"""
        root = self._root(role)
        path = root / value
        if not path.is_relative_to(root) or ".." in path.parts:
            raise AccessDenied("请使用授权目录内的文件")
        path = path.resolve()
        if not path.is_relative_to(root):
            raise AccessDenied("文件指向授权目录外")
        if not path.is_file() and not (role == "source" and path.is_dir()):
            raise ValueError("未找到指定文件或目录")
        return path

    def destination(self, filename: str) -> Path:
        """导出只接受当前授权目录下的单个 PNG 文件名。"""
        root = self._root("export")
        if (
            Path(filename).name != filename
            or PureWindowsPath(filename).name != filename
            or ":" in filename
            or filename in (".", "..")
            or filename != filename.strip()
            or any(ord(c) < 32 for c in filename)
        ):
            raise AccessDenied("请仅提供 PNG 文件名")
        if Path(filename).suffix.lower() != ".png":
            filename += ".png"
        return root / filename
