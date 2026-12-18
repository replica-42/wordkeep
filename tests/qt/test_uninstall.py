"""使用模拟安装包检查 macOS 卸载目录和清理时机。"""

import plistlib
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from wordkeep.qt.shell.uninstall import BUNDLE_ID, installed_bundle, uninstall


class UninstallTest(TestCase):
    """使用临时目录和模拟系统服务检查卸载流程。"""

    def test_only_identifies_the_packaged_wordkeep_bundle(self) -> None:
        """仅匹配已安装且应用标识正确的程序。"""
        with TemporaryDirectory() as directory:
            bundle = Path(directory).resolve() / "Wordkeep.app"
            executable = bundle / "Contents/MacOS/wordkeep-app"
            executable.parent.mkdir(parents=True)
            info = bundle / "Contents/Info.plist"
            with (
                patch.object(sys, "platform", "darwin"),
                patch.object(sys, "frozen", True, create=True),
                patch.object(sys, "executable", str(executable)),
            ):
                for app_id, expected in (("com.other.app", None), (BUNDLE_ID, bundle)):
                    info.write_bytes(
                        plistlib.dumps(
                            {
                                "CFBundleIdentifier": app_id,
                                "CFBundleExecutable": executable.name,
                            }
                        )
                    )
                    self.assertEqual(installed_bundle(), expected)

    def test_trash_failure_does_not_authorize_cleanup(self) -> None:
        """移入废纸篓失败时保留用户目录。"""
        with TemporaryDirectory() as directory:
            home = Path(directory).resolve()
            profile = home / "Library/Application Support/Wordkeep"
            with (
                patch(
                    "wordkeep.qt.shell.uninstall.installed_bundle",
                    return_value=home / "Wordkeep.app",
                ),
                patch.object(Path, "home", return_value=home),
                patch("wordkeep.qt.shell.uninstall.QFile") as file_type,
                patch("wordkeep.qt.shell.uninstall.subprocess.Popen") as start,
            ):
                move = file_type.return_value.moveToTrash
                move.return_value = False
                with self.assertRaisesRegex(OSError, "废纸篓"):
                    uninstall(profile)
                pipe = start.return_value.stdin
                pipe.write.assert_not_called()
                start.return_value.wait.assert_called_once()

                move.return_value = True
                uninstall(profile)
                pipe.write.assert_called_once_with(b"uninstall\n")

    def test_rejects_profiles_outside_the_managed_directory(self) -> None:
        """在启动清理前校验用户目录位置。"""
        with TemporaryDirectory() as directory:
            home = Path(directory).resolve()
            with (
                patch(
                    "wordkeep.qt.shell.uninstall.installed_bundle",
                    return_value=home / "Wordkeep.app",
                ),
                patch.object(Path, "home", return_value=home),
                patch("wordkeep.qt.shell.uninstall.subprocess.Popen") as start,
                self.assertRaisesRegex(OSError, "用户数据目录异常"),
            ):
                uninstall(home / "elsewhere")
            start.assert_not_called()
