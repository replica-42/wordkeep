"""在桌面版配置分区与排版对象之间转换，分区损坏时独立恢复。"""

import logging
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from wordkeep.domain.cloud import CloudSettings, Mask, TextMaskSettings
from wordkeep.domain.workspace import Workspace
from wordkeep.infrastructure.imports import read_image
from wordkeep.infrastructure.storage import read_section, write_sections

logger = logging.getLogger(__name__)
SECTIONS = ("cloud", "text_mask", "mask", "cloud_zoom")


def _object(value: object) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError("工作区设置必须是对象")
    return value


def _font(value: object) -> Path | None:
    if not isinstance(value, str) or (value and not Path(value).is_absolute()):
        raise ValueError("字体必须使用绝对路径")
    return Path(value) if value else None


def _cloud(value: object) -> CloudSettings:
    fields = _object(value)
    return CloudSettings(
        _font(fields.get("font_path")),
        fields["width"],
        fields["height"],
        fields["max_words"],
        fields["colormap"],
        fields["scale"],
    )


def _recipe(value: object) -> TextMaskSettings:
    fields = _object(value)
    return TextMaskSettings(
        fields["text"],
        _font(fields.get("font_path")),
        fields["width"],
        fields["height"],
        fields.get("font_size"),
        fields.get("bold", False),
        fields.get("italic", False),
    )


def _active(value: object) -> TextMaskSettings | None:
    if value is None:
        return None
    fields = _object(value)
    if fields.get("kind") == "file":
        # 旧版曾持久化图片路径，启动时保持未选择图片的状态。
        return None
    if fields.get("kind") != "text":
        raise ValueError("工作区蒙版类型无效")
    return _recipe(fields.get("settings"))


def _zoom(value: object) -> str:
    if not isinstance(value, str) or value not in ("fit", "100", "50"):
        raise ValueError("词云预览缩放无效")
    return value


def _encode(settings: CloudSettings | TextMaskSettings) -> dict[str, object]:
    return {**asdict(settings), "font_path": str(settings.font_path or "")}


@dataclass(frozen=True, slots=True)
class SavedLayout:
    """分别保存普通排版、文字编辑草稿、已应用的文字蒙版和预览倍率。"""

    cloud: CloudSettings = CloudSettings()
    text_mask: TextMaskSettings | None = None
    mask: TextMaskSettings | None = None
    cloud_zoom: str = "fit"

    @classmethod
    def capture(cls, workspace: Workspace) -> SavedLayout:
        """只捕获可跨会话恢复的偏好，不写原文、图片路径或生成结果。"""
        mask = workspace.layout.mask
        return cls(
            workspace.layout.settings,
            workspace.text_mask,
            mask.recipe if mask else None,
            workspace.zoom,
        )

    def section(self, name: str) -> object:
        """按桌面版字段名序列化一个分区，缺少的蒙版以空值表示。"""
        match name:
            case "cloud":
                return _encode(self.cloud)
            case "text_mask":
                return _encode(self.text_mask) if self.text_mask else None
            case "mask":
                return (
                    {"kind": "text", "settings": _encode(self.mask)}
                    if self.mask
                    else None
                )
            case "cloud_zoom":
                return _zoom(self.cloud_zoom)
            case _:
                raise ValueError(f"未知工作区设置：{name}")


class WorkspaceStore:
    """每个分区使用一个同名文件，独立读取、校验和原子替换。"""

    def __init__(self, profile: Path) -> None:
        """定位用户目录下的 workspace 子目录。"""
        self.directory = profile / "workspace"

    def read(self) -> SavedLayout:
        """读取已有分区，旧版缺少的粗斜体开关默认关闭。"""
        values: dict[str, Any] = {}
        for name, decode in (
            ("cloud", _cloud),
            ("text_mask", _recipe),
            ("mask", _active),
            ("cloud_zoom", _zoom),
        ):
            path = self.directory / f"{name}.json"
            try:
                value = read_section(path)
                if name == "text_mask" and value is None:
                    continue
                values[name] = decode(value)
            except FileNotFoundError:
                continue
            except (OSError, ValueError, KeyError, OverflowError) as error:
                logger.warning("无法读取工作区设置 %s：%s", name, error)
        return SavedLayout(**values)

    def save(self, state: SavedLayout, *sections: str) -> None:
        """先验证全部待写分区，再逐项替换。省略分区名时保存所有偏好。"""
        values = {name: state.section(name) for name in sections or SECTIONS}
        write_sections(self.directory, values)


def read_mask(path: Path) -> Mask:
    """读取本次会话的图片，按原文件名和像素尺寸创建蒙版。"""
    width, height, data = read_image(path)
    return Mask(path.name, width, height, data)
