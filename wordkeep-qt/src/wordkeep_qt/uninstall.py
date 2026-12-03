"""Remove an installed macOS bundle and its managed profile."""

import plistlib
import subprocess
import sys
from os import getpid
from pathlib import Path
from xml.parsers.expat import ExpatError

from PySide6.QtCore import QFile

BUNDLE_ID = "com.replica42.wordkeep"

_CLEANUP = """
set -eu
IFS= read -r action
[ "$action" = uninstall ] || exit 0
[ "$2" = "$3/Library/Application Support/Wordkeep" ] || exit 1
while kill -0 "$1" 2>/dev/null; do sleep 1; done
/usr/bin/defaults delete com.replica42.wordkeep >/dev/null 2>&1 || true
/bin/rm -f -- "$3/Library/Preferences/com.replica42.wordkeep.plist"
/bin/rm -rf -- "$2"
"""


def installed_bundle() -> Path | None:
    if sys.platform != "darwin" or not getattr(sys, "frozen", False):
        return None
    executable = Path(sys.executable).resolve()
    if executable.parent.name != "MacOS" or executable.parent.parent.name != "Contents":
        return None
    contents = executable.parent.parent
    bundle = contents.parent
    if bundle.suffix != ".app":
        return None
    try:
        with (contents / "Info.plist").open("rb") as stream:
            identity = plistlib.load(stream)
    except OSError, ValueError, ExpatError:
        return None
    if (
        isinstance(identity, dict)
        and identity.get("CFBundleIdentifier") == BUNDLE_ID
        and identity.get("CFBundleExecutable") == executable.name
    ):
        return bundle
    return None


def uninstall(profile: Path) -> None:
    bundle = installed_bundle()
    if bundle is None:
        raise OSError("仅安装后的 macOS 应用支持此操作。")
    home = Path.home()
    expected = home / "Library/Application Support/Wordkeep"
    if profile != expected or profile.resolve() != expected:
        raise OSError("用户数据目录异常，已取消卸载。")

    app = QFile(str(bundle))
    # The helper waits for authorization to clean up and for this process to exit.
    helper = subprocess.Popen(
        [
            "/bin/sh",
            "-c",
            _CLEANUP,
            "wordkeep-uninstall",
            str(getpid()),
            str(profile),
            str(home),
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        bufsize=0,
        start_new_session=True,
    )
    assert helper.stdin is not None
    try:
        with helper.stdin:
            if not app.moveToTrash():
                raise OSError(f"无法将应用移到废纸篓：{app.errorString()}")
            try:
                helper.stdin.write(b"uninstall\n")
            except OSError as error:
                if not app.rename(str(bundle)):
                    raise OSError("应用已移到废纸篓，用户数据清理未能启动。") from error
                raise OSError("无法启动用户数据清理，已恢复应用。") from error
    except OSError:
        try:
            helper.wait(timeout=1)
        except subprocess.TimeoutExpired:
            helper.terminate()
            helper.wait()
        raise
