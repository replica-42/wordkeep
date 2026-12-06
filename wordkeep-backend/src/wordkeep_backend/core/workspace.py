"""Last-used workspace settings shared by the desktop clients."""

import json
import logging
from collections.abc import Callable, Mapping
from datetime import date
from pathlib import Path
from tempfile import NamedTemporaryFile

from wordkeep_backend.core.config import (
    _nonempty_string,
    _positive_integer,
    _validate_scale,
)

logger = logging.getLogger(__name__)


def _object(value: object) -> Mapping[str, object]:
    if not isinstance(value, Mapping):
        raise ValueError("工作区设置必须是对象。")
    return value


def _path(value: object, *, empty: bool = False) -> str:
    if not isinstance(value, str) or not (
        (empty and value == "") or Path(value).is_absolute()
    ):
        raise ValueError("工作区资源必须使用绝对路径。")
    return value


def _cloud(value: object) -> dict[str, object]:
    fields = _object(value)
    return {
        "font_path": _path(fields.get("font_path"), empty=True),
        "width": _positive_integer(fields.get("width"), "width"),
        "height": _positive_integer(fields.get("height"), "height"),
        "max_words": _positive_integer(fields.get("max_words"), "max_words"),
        "colormap": _nonempty_string(fields.get("colormap"), "colormap"),
        "scale": _validate_scale(fields.get("scale")),
    }


def _text_mask(value: object) -> dict[str, object]:
    fields = _object(value)
    text = fields.get("text")
    if not isinstance(text, str):
        raise ValueError("蒙版文字必须是字符串。")
    size = fields.get("font_size")
    bold, italic = fields.get("bold", False), fields.get("italic", False)
    if not isinstance(bold, bool) or not isinstance(italic, bool):
        raise ValueError("粗体和斜体设置必须为布尔值。")
    return {
        "text": text,
        "font_path": _path(fields.get("font_path"), empty=True),
        "width": _positive_integer(fields.get("width"), "width"),
        "height": _positive_integer(fields.get("height"), "height"),
        "font_size": None if size is None else _positive_integer(size, "font_size"),
        "bold": bold,
        "italic": italic,
    }


def _mask(value: object) -> dict[str, object] | None:
    if value is None:
        return None
    fields = _object(value)
    if fields.get("kind") == "file":
        return {"kind": "file", "path": _path(fields.get("path"))}
    if fields.get("kind") == "text":
        return {"kind": "text", "settings": _text_mask(fields.get("settings"))}
    raise ValueError("工作区蒙版类型无效。")


def _range(value: object) -> dict[str, str]:
    fields = _object(value)
    start, end = fields.get("from"), fields.get("to")
    if not isinstance(start, str) or not isinstance(end, str):
        raise ValueError("分析日期必须使用 YYYY-MM-DD 格式。")
    first, last = date.fromisoformat(start), date.fromisoformat(end)
    if first > last:
        raise ValueError("开始日期须早于或等于结束日期。")
    return {"from": first.isoformat(), "to": last.isoformat()}


def _zoom(value: object) -> str:
    if not isinstance(value, str) or value not in ("fit", "100", "50"):
        raise ValueError("词云预览缩放无效。")
    return value


def _review_year(value: object) -> str:
    if not (
        isinstance(value, str)
        and len(value) == 4
        and value.isascii()
        and value.isdecimal()
        and value != "0000"
    ):
        raise ValueError("回顾年份必须是四位数字。")
    return value


_SECTIONS: Mapping[str, Callable[[object], object]] = {
    "cloud": _cloud,
    "text_mask": _text_mask,
    "mask": _mask,
    "analysis_range": _range,
    "review_year": _review_year,
    "cloud_zoom": _zoom,
}


class WorkspaceStore:
    """Atomically replace each independent section in the shared user profile."""

    def __init__(self, profile: Path) -> None:
        self.directory = profile / "workspace"

    def read(self) -> dict[str, object]:
        result = {}
        for key, validate in _SECTIONS.items():
            path = self.directory / f"{key}.json"
            try:
                result[key] = validate(json.loads(path.read_text(encoding="utf-8")))
            except FileNotFoundError:
                continue
            except (OSError, ValueError) as error:
                logger.warning("Cannot read workspace section %s: %s", key, error)
        return result

    def save(self, changes: Mapping[str, object]) -> None:
        if unknown := changes.keys() - _SECTIONS.keys():
            raise ValueError(f"未知工作区设置：{', '.join(sorted(unknown))}")
        values = {key: _SECTIONS[key](value) for key, value in changes.items()}
        self.directory.mkdir(parents=True, exist_ok=True)
        for key, value in values.items():
            stream = NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=self.directory, delete=False
            )
            pending = Path(stream.name)
            try:
                with stream:
                    json.dump(value, stream, ensure_ascii=False, allow_nan=False)
                    stream.write("\n")
                pending.replace(self.directory / f"{key}.json")
            finally:
                pending.unlink(missing_ok=True)
