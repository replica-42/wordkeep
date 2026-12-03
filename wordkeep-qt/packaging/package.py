"""Freeze the Qt application and build the compatible Windows installer."""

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
        bundle = DIST / "wordkeep-app.app"
        resources = bundle / "Contents/Resources"
        shutil.copytree(
            APP / "resources/wordkeep-backend", resources / "wordkeep-backend"
        )
        shutil.copytree(APP / "licenses", resources / "licenses")
        identity = os.environ.get("WORDKEEP_CODESIGN_IDENTITY")
        signing = ["/usr/bin/codesign", "--force", "--sign", identity or "-"]
        if identity:
            signing += ["--timestamp", "--options", "runtime"]
        subprocess.run([*signing, str(bundle)], check=True)


def main() -> None:
    metadata = json.loads((ROOT / "wordkeep-app/package.json").read_text("utf-8"))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("freeze", "dist"))
    parser.add_argument("--version", default=metadata["version"])
    args = parser.parse_args()
    if not re.fullmatch(r"\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?", args.version):
        parser.error("Use a version such as 0.3.0 or 0.3.0-rc.1.")
    if args.command == "dist":
        if sys.platform != "win32" or platform.machine().lower() not in (
            "amd64",
            "x86_64",
        ):
            parser.error("Build the Windows installer on Windows x64.")
        if not (ROOT / "node_modules/electron-builder/cli.js").is_file():
            parser.error("Run npm ci at the repository root before packaging.")
    freeze(args.version)
    if args.command == "dist":
        subprocess.run(
            [
                "node",
                str(ROOT / "node_modules/electron-builder/cli.js"),
                "--projectDir",
                str(ROOT),
                "--config",
                str(ROOT / "packaging/electron-builder.yml"),
                f"--config.electronVersion={metadata['devDependencies']['electron']}",
                f"--config.extraMetadata.version={args.version}",
                "--config.artifactName=wordkeep-qt-${version}-${os}-${arch}.${ext}",
                f"--config.directories.output={DIST / 'installer'}",
                f"--config.forceCodeSigning={str(bool(os.environ.get('WIN_CSC_LINK'))).lower()}",
                "--win",
                "nsis",
                "--x64",
                "--prepackaged",
                str(APP),
                "--publish",
                "never",
            ],
            cwd=ROOT / "wordkeep-app",
            check=True,
        )


if __name__ == "__main__":
    main()
