"""发现系统字体，检查字形覆盖范围，并在本地缓存字体目录。"""

import json
import logging
import os
import sys
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import time

MAX_AGE_SECONDS = 7 * 24 * 60 * 60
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


def font_catalog_path(profile: Path) -> Path:
    """返回指定用户目录下带格式版本号的字体缓存路径。"""
    return profile / "cache/python/system-fonts-v1.json"


def _directory_stamps(fonts: tuple[SystemFont, ...]) -> dict[str, int | None]:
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


def cached_system_fonts(
    profile: Path, scan: Callable[[], tuple[SystemFont, ...]] = list_system_fonts
) -> tuple[SystemFont, ...]:
    """读取字体缓存，目录变化、缓存损坏或已满七天时调用 scan 重新扫描。

    缓存写入失败时仍返回本次扫描结果。
    """
    path = font_catalog_path(profile)
    try:
        if 0 <= time() - path.stat().st_mtime < MAX_AGE_SECONDS:
            cached = json.loads(path.read_text(encoding="utf-8"))
            fonts = tuple(
                SystemFont(entry["name"], Path(entry["path"]))
                for entry in cached["fonts"]
            )
            if all(
                isinstance(font.name, str) and font.path.is_absolute() for font in fonts
            ) and cached["directories"] == _directory_stamps(fonts):
                return fonts
    except OSError, KeyError, TypeError, ValueError:
        pass

    fonts = scan()
    data = {
        "fonts": [{"name": font.name, "path": str(font.path)} for font in fonts],
        "directories": _directory_stamps(fonts),
    }
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        # 临时文件与缓存同目录，完整写入并关闭后再替换，避免读到半份目录。
        stream = NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, delete=False
        )
        pending = Path(stream.name)
        try:
            with stream:
                json.dump(data, stream)
            pending.replace(path)
        finally:
            pending.unlink(missing_ok=True)
    except OSError as error:
        logger.debug("Could not save system font cache: %s", error)
    return fonts
