"""在桌面版配置分区与排版对象之间转换，分区损坏时独立恢复。"""

import logging
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from wordkeep.domain.cloud import CloudSettings, TextMaskSettings
from wordkeep.domain.workspace import Workspace
from wordkeep.engines.cloud import MAX_SCALE
from wordkeep.infrastructure.storage import read_section, write_sections

logger = logging.getLogger(__name__)
SECTIONS = ("cloud", "mask")


def _object(value: object) -> dict[str, Any]:
    """校验单个工作区配置分区的 JSON 顶层结构。"""
    if not isinstance(value, dict):
        raise ValueError("工作区设置必须是对象")
    return value


def _font(value: object) -> Path | None:
    """将空字符串还原为未选字体，已选字体须使用绝对路径。"""
    if not isinstance(value, str) or (value and not Path(value).is_absolute()):
        raise ValueError("字体必须使用绝对路径")
    return Path(value) if value else None


def _cloud(value: object) -> CloudSettings:
    """从普通排版分区恢复画布、字体、词数、配色与倍率。"""
    fields = _object(value)
    scale = fields["scale"]
    # 旧版允许 8 倍，恢复时仅收窄倍率，保留同一分区的其余排版偏好。
    if isinstance(scale, (int, float)) and MAX_SCALE < scale <= 8:
        scale = MAX_SCALE
    return CloudSettings(
        _font(fields.get("font_path")),
        fields["width"],
        fields["height"],
        fields["max_words"],
        fields["colormap"],
        scale,
    )


def _recipe(value: object) -> TextMaskSettings:
    """还原文字蒙版配方，缺少粗体或斜体字段时使用常规字形。"""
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
    """只恢复已应用的文字蒙版，忽略旧版保存的图片路径。"""
    if value is None:
        return None
    fields = _object(value)
    if fields.get("kind") == "file":
        # 旧版曾持久化图片路径，启动时保持未选择图片的状态。
        return None
    if fields.get("kind") != "text":
        raise ValueError("工作区蒙版类型无效")
    return _recipe(fields.get("settings"))


def _encode(settings: CloudSettings | TextMaskSettings) -> dict[str, object]:
    """将排版或蒙版配方序列化为字典，未选字体用空字符串保存。"""
    return {**asdict(settings), "font_path": str(settings.font_path or "")}


@dataclass(frozen=True, slots=True)
class SavedLayout:
    """保存普通排版和已应用的文字蒙版配方。"""

    cloud: CloudSettings = CloudSettings()
    mask: TextMaskSettings | None = None

    @classmethod
    def capture(cls, workspace: Workspace) -> SavedLayout:
        """只捕获可跨会话恢复的偏好，不写原文、图片路径或生成结果。"""
        mask = workspace.layout.mask
        return cls(workspace.layout.settings, mask.recipe if mask else None)

    def section(self, name: str) -> object:
        """按桌面版字段名序列化一个分区，缺少的蒙版以空值表示。"""
        match name:
            case "cloud":
                return _encode(self.cloud)
            case "mask":
                return (
                    {"kind": "text", "settings": _encode(self.mask)}
                    if self.mask
                    else None
                )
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
            ("mask", _active),
        ):
            path = self.directory / f"{name}.json"
            try:
                values[name] = decode(read_section(path))
            except FileNotFoundError:
                continue
            except (OSError, ValueError, KeyError, OverflowError) as error:
                logger.warning("无法读取工作区设置 %s：%s", name, error)
        return SavedLayout(**values)

    def save(self, state: SavedLayout, *sections: str) -> None:
        """先验证全部待写分区，再逐项替换。省略分区名时保存所有偏好。"""
        values = {name: state.section(name) for name in sections or SECTIONS}
        write_sections(self.directory, values)
