"""从根项目构建桌面应用和当前平台的安装包。"""

import argparse
import os
import platform
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path
from tempfile import TemporaryDirectory

from tools import ROOT
from tools.bundle.licenses import collect_licenses
from tools.bundle.signing import certificate_file, mac_signing_identity, sign_windows

BUNDLE_DIR = Path(__file__).resolve().parent
DIST = ROOT / "dist"
APP = DIST / "wordkeep-app"
MAC_APP = DIST / "wordkeep-app.app"
INSTALLERS = DIST / "installer"


def freeze(version: str, identity: str | None) -> None:
    """生成应用目录，收集实际随包分发的许可后再签名。"""
    subprocess.run(
        [
            sys.executable,
            "-m",
            "PyInstaller",
            "--noconfirm",
            "--distpath",
            str(DIST),
            "--workpath",
            str(ROOT / "build/pyinstaller"),
            str(BUNDLE_DIR / "wordkeep.spec"),
        ],
        cwd=ROOT,
        check=True,
        env={
            **os.environ,
            "PYINSTALLER_CONFIG_DIR": str(ROOT / "build/pyinstaller-cache"),
            "WORDKEEP_QT_BUNDLE_VERSION": version,
            "WORDKEEP_CODESIGN_IDENTITY": identity or "",
        },
    )
    collect_licenses(APP)
    if sys.platform == "darwin":
        resources = MAC_APP / "Contents/Resources"
        shutil.copytree(APP / "licenses", resources / "licenses")
        signing = ["/usr/bin/codesign", "--force", "--sign", identity or "-"]
        if identity:
            signing += ["--timestamp", "--options", "runtime"]
        subprocess.run([*signing, str(MAC_APP)], check=True)


def notarize_dmg(dmg: Path) -> None:
    """配置齐全时提交磁盘镜像公证并装订票据。"""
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
        raise SystemExit("Apple 对 DMG 的公证失败。")
    subprocess.run(["xcrun", "stapler", "staple", str(dmg)], check=True)


def build_dmg(version: str, identity: str | None) -> None:
    """构建含应用和「应用程序」快捷方式的磁盘镜像。"""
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
    """调用 NSIS 构建安装包，按配置签名主程序、卸载程序及安装程序。"""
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
                WORDKEEP_SIGNING_SCRIPT=str(BUNDLE_DIR / "signing.py"),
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
                str(BUNDLE_DIR / "installer.nsi"),
            ],
            env=env,
            check=True,
        )
        if signing:
            sign_windows(installer, certificate)
        installer.replace(output)


def main() -> None:
    """解析版本与构建目标，检查平台和安装程序依赖。"""
    with (ROOT / "pyproject.toml").open("rb") as stream:
        version = tomllib.load(stream)["project"]["version"]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("freeze", "dist"))
    parser.add_argument("--version", default=version)
    args = parser.parse_args()
    if not re.fullmatch(r"\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?", args.version):
        parser.error("请使用 1.2.3 或 1.2.3-rc.1 格式的版本号。")
    makensis = None
    if args.command == "dist":
        arch = platform.machine().lower()
        if not (
            (sys.platform == "darwin" and arch == "arm64")
            or (sys.platform == "win32" and arch in ("amd64", "x86_64"))
        ):
            parser.error("请在 macOS arm64 或 Windows x64 上构建安装包。")
        if sys.platform == "win32":
            makensis = shutil.which("makensis")
            if not makensis:
                parser.error("请安装 NSIS 并将 makensis.exe 加入 PATH。")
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
