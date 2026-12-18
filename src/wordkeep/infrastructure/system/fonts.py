"""发现系统字体，检查字形覆盖并查询字体目录的修改时间。"""

import logging
import os
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class SystemFont:
    """记录字体的显示名称和字体文件的绝对路径。"""

    name: str
    path: Path


def list_system_fonts() -> tuple[SystemFont, ...]:
    """列出 Pillow 可读取的系统字体，按实际字体名称和文件路径排序。"""
    from matplotlib.font_manager import findSystemFonts
    from PIL import ImageFont

    fonts = []
    paths = {Path(path).resolve() for path in findSystemFonts()}
    for path in sorted(paths):
        try:
            family, style = ImageFont.truetype(str(path)).getname()
        except OSError as error:
            logger.warning("Cannot open system font %s: %s", path, error)
            continue
        name = " ".join(part for part in (family, style) if part) or path.stem
        fonts.append(SystemFont(name, path))
    return tuple(sorted(fonts, key=lambda font: (font.name.casefold(), str(font.path))))


def covering_font(paths: Iterable[Path], characters: frozenset[str]) -> Path | None:
    """按给定顺序查找覆盖全部目标字符的字体，找不到时返回 None。"""
    from matplotlib.ft2font import FT2Font

    for path in paths:
        try:
            face = FT2Font(str(path))
            if all(face.get_char_index(ord(char)) for char in characters):
                return path
        except OSError, RuntimeError, ValueError:
            continue
    return None


def font_directory_stamps(fonts: tuple[SystemFont, ...]) -> dict[str, int | None]:
    """记录字体目录的修改时间，包括尚未创建的系统和用户字体目录。"""
    home = Path.home()
    directories = {font.path.parent for font in fonts}
    if sys.platform == "darwin":
        directories.update(
            (
                home / "Library/Fonts",
                Path("/Library/Fonts"),
                Path("/System/Library/Fonts"),
            )
        )
    elif sys.platform == "win32":
        local = Path(os.environ.get("LOCALAPPDATA", home / "AppData/Local"))
        directories.update(
            (
                Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts",
                local / "Microsoft/Windows/Fonts",
            )
        )
    else:
        data = Path(os.environ.get("XDG_DATA_HOME", home / ".local/share"))
        directories.update((data / "fonts", home / ".fonts", Path("/usr/share/fonts")))
    stamps: dict[str, int | None] = {}
    for directory in directories:
        try:
            stamps[str(directory)] = directory.stat().st_mtime_ns
        except OSError:
            stamps[str(directory)] = None
    return stamps
