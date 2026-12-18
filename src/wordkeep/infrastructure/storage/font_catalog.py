"""在用户目录中缓存系统字体清单，按目录修改时间和有效期刷新。"""

import json
import logging
from collections.abc import Callable
from pathlib import Path
from time import time

from wordkeep.infrastructure.storage.files import atomic_write
from wordkeep.infrastructure.system import (
    SystemFont,
    font_directory_stamps,
    list_system_fonts,
)

MAX_AGE_SECONDS = 7 * 24 * 60 * 60
logger = logging.getLogger(__name__)


def font_catalog_path(profile: Path) -> Path:
    """返回指定用户目录下带格式版本号的字体缓存路径。"""
    return profile / "cache/python/system-fonts-v1.json"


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
            ) and cached["directories"] == font_directory_stamps(fonts):
                return fonts
    except OSError, KeyError, TypeError, ValueError:
        pass

    fonts = scan()
    data = {
        "fonts": [{"name": font.name, "path": str(font.path)} for font in fonts],
        "directories": font_directory_stamps(fonts),
    }
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write(path, json.dumps(data))
    except OSError as error:
        logger.debug("Could not save system font cache: %s", error)
    return fonts
