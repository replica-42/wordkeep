"""Persist the discovered system font faces across desktop sessions."""

import json
import logging
import os
import sys
from collections.abc import Callable
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import time

from wordkeep_backend.core.cloud import SystemFont, list_system_fonts

MAX_AGE_SECONDS = 7 * 24 * 60 * 60
logger = logging.getLogger(__name__)


def font_catalog_path(profile: Path) -> Path:
    return profile / "cache/python/system-fonts-v1.json"


def _directory_stamps(fonts: tuple[SystemFont, ...]) -> dict[str, int | None]:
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
    """Use a fresh catalog and refresh it after fonts change or the cache expires."""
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
