"""Freeze the Qt application and build its platform installer."""

import argparse
import os
import platform
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path
from runpy import run_path
from tempfile import TemporaryDirectory

from signing import certificate_file, mac_signing_identity, sign_windows

QT = Path(__file__).resolve().parents[1]
ROOT = QT.parent
DIST = QT / "dist"
APP = DIST / "wordkeep-app"
MAC_APP = DIST / "wordkeep-app.app"
INSTALLERS = DIST / "installer"


def freeze(version: str, identity: str | None) -> None:
    shared = run_path(str(ROOT / "wordkeep-backend/packaging/build.py"))
    shared["install_runtime"](Path(sys.executable))
    subprocess.run(
        [
            sys.executable,
            "-m",
            "PyInstaller",
            "--noconfirm",
            "--distpath",
            str(DIST),
            "--workpath",
            str(QT / "build/pyinstaller"),
            str(QT / "packaging/wordkeep.spec"),
        ],
        cwd=QT,
        check=True,
        env={
            **os.environ,
            "PYINSTALLER_CONFIG_DIR": str(QT / "build/pyinstaller-cache"),
            "WORDKEEP_QT_BUNDLE_VERSION": version,
            "WORDKEEP_CODESIGN_IDENTITY": identity or "",
        },
    )
    shared["prepare_models"](APP / "resources/wordkeep-backend")
    shared["collect_licenses"](
        APP,
        extra_licenses={
            package: ["qt/LGPL-3.0-only.txt", "qt/GPL-3.0-only.txt"]
            for package in ("pyside6_essentials", "shiboken6")
        },
    )
    shutil.copytree(QT / "packaging/licenses", APP / "licenses/qt")
    shutil.copyfile(
        QT / "packaging/Remix-Icon-NOTICE.txt",
        APP / "licenses/Remix-Icon-NOTICE.txt",
    )
    if sys.platform == "darwin":
        resources = MAC_APP / "Contents/Resources"
        shutil.copytree(
            APP / "resources/wordkeep-backend", resources / "wordkeep-backend"
        )
        shutil.copytree(APP / "licenses", resources / "licenses")
        signing = ["/usr/bin/codesign", "--force", "--sign", identity or "-"]
        if identity:
            signing += ["--timestamp", "--options", "runtime"]
        subprocess.run([*signing, str(MAC_APP)], check=True)


def notarize_dmg(dmg: Path) -> None:
    apple_id = os.environ.get("APPLE_ID")
    password = os.environ.get("APPLE_APP_SPECIFIC_PASSWORD")
    team_id = os.environ.get("APPLE_TEAM_ID")
    if not all((apple_id, password, team_id)):
        return
    submission = subprocess.run(
        [
            "xcrun",
            "notarytool",
            "submit",
            str(dmg),
            "--apple-id",
            apple_id,
            "--password",
            password,
            "--team-id",
            team_id,
            "--wait",
        ],
        check=False,
    )
    if submission.returncode:
        raise SystemExit("Apple notarization of the Qt DMG failed.")
    subprocess.run(["xcrun", "stapler", "staple", str(dmg)], check=True)


def build_dmg(version: str, identity: str | None) -> None:
    output = INSTALLERS / f"wordkeep-qt-{version}-mac-arm64.dmg"
    with TemporaryDirectory(dir=INSTALLERS) as temporary:
        staging = Path(temporary) / "image"
        staging.mkdir()
        subprocess.run(["ditto", str(MAC_APP), str(staging / MAC_APP.name)], check=True)
        (staging / "Applications").symlink_to("/Applications", target_is_directory=True)
        dmg = staging.parent / output.name
        subprocess.run(
            [
                "hdiutil",
                "create",
                "-format",
                "UDZO",
                "-fs",
                "HFS+",
                "-volname",
                "拾言 Wordkeep",
                "-srcfolder",
                str(staging),
                str(dmg),
            ],
            check=True,
        )
        if identity:
            subprocess.run(
                ["codesign", "--sign", identity, "--timestamp", str(dmg)], check=True
            )
            notarize_dmg(dmg)
        dmg.replace(output)


def build_windows_installer(version: str, makensis: str) -> None:
    output = INSTALLERS / f"wordkeep-qt-{version}-win-x64.exe"
    with TemporaryDirectory(dir=INSTALLERS) as temporary:
        directory = Path(temporary)
        installer = directory / output.name
        env = dict(os.environ)
        signing = []
        if link := env.get("WIN_CSC_LINK", "").strip():
            certificate = certificate_file(link, directory)
            sign_windows(APP / "wordkeep-app.exe", certificate)
            env.update(
                WORDKEEP_SIGNING_CERTIFICATE=str(certificate),
                WORDKEEP_SIGNING_PYTHON=sys.executable,
                WORDKEEP_SIGNING_SCRIPT=str(QT / "packaging/signing.py"),
            )
            signing = ["/DSIGN_UNINSTALLER"]
        subprocess.run(
            [
                makensis,
                "/INPUTCHARSET",
                "UTF8",
                "/WX",
                f"/DAPP_DIR={APP}",
                f"/DINSTALLER={installer}",
                f"/DVERSION={version}",
                *signing,
                str(QT / "packaging/installer.nsi"),
            ],
            env=env,
            check=True,
        )
        if signing:
            sign_windows(installer, certificate)
        installer.replace(output)


def main() -> None:
    with (QT / "pyproject.toml").open("rb") as stream:
        version = tomllib.load(stream)["project"]["version"]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("freeze", "dist"))
    parser.add_argument("--version", default=version)
    args = parser.parse_args()
    if not re.fullmatch(r"\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?", args.version):
        parser.error("Use a version such as 0.3.0 or 0.3.0-rc.1.")
    makensis = None
    if args.command == "dist":
        arch = platform.machine().lower()
        if not (
            (sys.platform == "darwin" and arch == "arm64")
            or (sys.platform == "win32" and arch in ("amd64", "x86_64"))
        ):
            parser.error("Build the installer on macOS arm64 or Windows x64.")
        if sys.platform == "win32":
            makensis = shutil.which("makensis")
            if not makensis:
                parser.error("Install NSIS and add makensis.exe to PATH.")
    with mac_signing_identity() as identity:
        freeze(args.version, identity)
        if args.command == "dist":
            INSTALLERS.mkdir(exist_ok=True)
            if makensis:
                build_windows_installer(args.version, makensis)
            else:
                build_dmg(args.version, identity)


if __name__ == "__main__":
    main()
