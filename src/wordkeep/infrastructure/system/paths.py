"""定位当前操作系统的用户配置目录。"""

import os
import sys
from pathlib import Path


def profile_directory() -> Path:
    """返回当前系统的 Wordkeep 用户目录，测试与便携环境可显式指定其他目录。"""
    home = Path.home()
    if sys.platform == "darwin":
        parent = home / "Library" / "Application Support"
    elif sys.platform == "win32":
        parent = Path(os.environ.get("APPDATA") or home / "AppData" / "Roaming")
    else:
        parent = Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config")
    return parent / "Wordkeep"
