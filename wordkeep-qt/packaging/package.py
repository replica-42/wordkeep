"""Freeze the Qt application and build its platform installer."""

import argparse
import json
import os
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path
from runpy import run_path

QT = Path(__file__).resolve().parents[1]
ROOT = QT.parent
DIST = QT / "dist"
APP = DIST / "wordkeep-app"
MAC_APP = DIST / "wordkeep-app.app"
INSTALLERS = DIST / "installer"


def freeze(version: str) -> None:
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
        ROOT / "packaging/Remix-Icon-NOTICE.txt",
        APP / "licenses/Remix-Icon-NOTICE.txt",
    )
    if sys.platform == "darwin":
        resources = MAC_APP / "Contents/Resources"
        shutil.copytree(
            APP / "resources/wordkeep-backend", resources / "wordkeep-backend"
        )
        shutil.copytree(APP / "licenses", resources / "licenses")
        identity = os.environ.get("WORDKEEP_CODESIGN_IDENTITY")
        signing = ["/usr/bin/codesign", "--force", "--sign", identity or "-"]
        if identity:
            signing += ["--timestamp", "--options", "runtime"]
        subprocess.run([*signing, str(MAC_APP)], check=True)


def notarize_dmg(dmg: Path) -> None:
    apple_id = os.environ.get("APPLE_ID")
    password = os.environ.get("APPLE_APP_SPECIFIC_PASSWORD")
    team_id = os.environ.get("APPLE_TEAM_ID")
    if not all(
        (os.environ.get("WORDKEEP_CODESIGN_IDENTITY"), apple_id, password, team_id)
    ):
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


def build_installer(version: str, electron_version: str) -> None:
    macos = sys.platform == "darwin"
    app = MAC_APP if macos else APP
    identity = os.environ.get("WORDKEEP_CODESIGN_IDENTITY") if macos else None
    signing = bool(identity if macos else os.environ.get("WIN_CSC_LINK"))
    target = ["--mac", "dmg", "--arm64"] if macos else ["--win", "nsis", "--x64"]
    signing_args = (
        ["--config.dmg.sign=true", f"--config.mac.identity={identity}"]
        if identity
        else []
    )
    subprocess.run(
        [
            "node",
            str(ROOT / "node_modules/electron-builder/cli.js"),
            "--projectDir",
            str(ROOT),
            "--config",
            str(ROOT / "packaging/electron-builder.yml"),
            f"--config.electronVersion={electron_version}",
            f"--config.extraMetadata.version={version}",
            "--config.artifactName=wordkeep-qt-${version}-${os}-${arch}.${ext}",
            f"--config.directories.output={INSTALLERS}",
            f"--config.forceCodeSigning={str(signing).lower()}",
            *signing_args,
            *target,
            "--prepackaged",
            str(app),
            "--publish",
            "never",
        ],
        cwd=ROOT / "wordkeep-app",
        check=True,
    )
    if macos:
        notarize_dmg(INSTALLERS / f"wordkeep-qt-{version}-mac-arm64.dmg")


def main() -> None:
    metadata = json.loads(
        (ROOT / "wordkeep-app/package.json").read_text(encoding="utf-8")
    )
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("freeze", "dist"))
    parser.add_argument("--version", default=metadata["version"])
    args = parser.parse_args()
    if not re.fullmatch(r"\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?", args.version):
        parser.error("Use a version such as 0.3.0 or 0.3.0-rc.1.")
    if args.command == "dist":
        arch = platform.machine().lower()
        if not (
            (sys.platform == "darwin" and arch == "arm64")
            or (sys.platform == "win32" and arch in ("amd64", "x86_64"))
        ):
            parser.error("Build the installer on macOS arm64 or Windows x64.")
        if not (ROOT / "node_modules/electron-builder/cli.js").is_file():
            parser.error("Run npm ci at the repository root before packaging.")
    freeze(args.version)
    if args.command == "dist":
        build_installer(args.version, metadata["devDependencies"]["electron"])


if __name__ == "__main__":
    main()
