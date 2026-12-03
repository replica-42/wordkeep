"""Exercise macOS uninstall guards and the cleanup trigger with a fake bundle."""

import plistlib
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from wordkeep_qt.uninstall import BUNDLE_ID, installed_bundle, uninstall


class UninstallTest(TestCase):
    def test_only_identifies_the_packaged_wordkeep_bundle(self) -> None:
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
        with TemporaryDirectory() as directory:
            home = Path(directory).resolve()
            profile = home / "Library/Application Support/Wordkeep"
            with (
                patch(
                    "wordkeep_qt.uninstall.installed_bundle",
                    return_value=home / "Wordkeep.app",
                ),
                patch.object(Path, "home", return_value=home),
                patch("wordkeep_qt.uninstall.QFile") as file_type,
                patch("wordkeep_qt.uninstall.subprocess.Popen") as start,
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
        with TemporaryDirectory() as directory:
            home = Path(directory).resolve()
            with (
                patch(
                    "wordkeep_qt.uninstall.installed_bundle",
                    return_value=home / "Wordkeep.app",
                ),
                patch.object(Path, "home", return_value=home),
                patch("wordkeep_qt.uninstall.subprocess.Popen") as start,
                self.assertRaisesRegex(OSError, "用户数据目录异常"),
            ):
                uninstall(home / "elsewhere")
            start.assert_not_called()
