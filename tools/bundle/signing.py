"""用平台签名工具处理发行证书和安装程序。"""

import base64
import binascii
import os
import re
import secrets
import shutil
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen


def certificate_file(link: str, directory: Path) -> Path:
    """解析本地文件、HTTPS 地址或 Base64 证书，返回签名工具可用的路径。"""
    if not link.startswith(("https://", "data:")):
        local = Path(link.removeprefix("file://")).expanduser()
        if local.is_file():
            return local.resolve()
    certificate = directory / "certificate.p12"
    if link.startswith("https://"):
        with urlopen(link, timeout=60) as response, certificate.open("wb") as file:
            shutil.copyfileobj(response, file)
    else:
        encoded = link.partition(",")[2] if link.startswith("data:") else link
        try:
            certificate.write_bytes(
                base64.b64decode("".join(encoded.split()), validate=True)
            )
        except binascii.Error:
            raise SystemExit("请提供证书文件、HTTPS 地址或 Base64 证书。") from None
    return certificate


def security(*args: str) -> str:
    """执行 macOS 钥匙串命令，失败时只报告子命令和错误信息。"""
    result = subprocess.run(
        ["/usr/bin/security", *args], capture_output=True, text=True
    )
    if result.returncode:
        raise SystemExit(f"security {args[0]} 执行失败。{result.stderr.strip()}")
    return result.stdout


@contextmanager
def mac_signing_identity() -> Iterator[str | None]:
    """按发行配置提供签名身份，在退出时恢复用户的钥匙串列表。"""
    if sys.platform != "darwin":
        yield None
        return
    link = os.environ.get("CSC_LINK", "").strip()
    requested = (
        os.environ.get("WORDKEEP_CODESIGN_IDENTITY", "").strip()
        or os.environ.get("CSC_NAME", "").strip()
    )
    keychain = os.environ.get("CSC_KEYCHAIN", "").strip()
    if not (link or requested or keychain):
        yield None
        return
    if not link:
        yield find_mac_identity(requested, keychain)
        return

    with TemporaryDirectory(prefix="wordkeep-signing-") as temporary:
        directory = Path(temporary)
        certificate = certificate_file(link, directory)
        password = secrets.token_hex(32)
        keychain = str(directory / "build.keychain-db")
        previous = re.findall(r'"([^"]+)"', security("list-keychains", "-d", "user"))
        security("create-keychain", "-p", password, keychain)
        try:
            security("set-keychain-settings", "-lut", "21600", keychain)
            security("unlock-keychain", "-p", password, keychain)
            security(
                "import",
                str(certificate),
                "-k",
                keychain,
                "-P",
                os.environ.get("CSC_KEY_PASSWORD", ""),
                "-T",
                "/usr/bin/codesign",
            )
            security(
                "set-key-partition-list",
                "-S",
                "apple-tool:,apple:",
                "-s",
                "-k",
                password,
                keychain,
            )
            security("list-keychains", "-d", "user", "-s", keychain, *previous)
            yield find_mac_identity(requested, keychain)
        finally:
            try:
                security("list-keychains", "-d", "user", "-s", *previous)
            finally:
                security("delete-keychain", keychain)


def find_mac_identity(requested: str, keychain: str) -> str:
    """在指定钥匙串中匹配唯一的 Developer ID 应用签名证书。"""
    options = [keychain] if keychain else []
    output = security("find-identity", "-v", "-p", "codesigning", *options)
    identities = [
        fingerprint
        for fingerprint, name in re.findall(
            r'^\s*\d+\)\s+([A-Fa-f0-9]{40})\s+"(Developer ID Application: [^"]+)"',
            output,
            re.MULTILINE,
        )
        if not requested
        or requested == name
        or requested.upper() == fingerprint.upper()
    ]
    if len(identities) != 1:
        raise SystemExit("请用 WORDKEEP_CODESIGN_IDENTITY 指定一张 Developer ID 证书。")
    return identities[0]


def sign_windows(executable: Path, certificate: Path) -> None:
    """使用 Windows SDK 签名并为程序添加时间戳。"""
    tool = shutil.which("signtool")
    if tool is None:
        sdk = Path(os.environ["ProgramFiles(x86)"]) / "Windows Kits/10/bin"
        candidates = sorted(sdk.glob("10.*/x64/signtool.exe"), reverse=True)
        if not candidates:
            raise SystemExit("请安装 Windows SDK 中的 SignTool。")
        tool = str(candidates[0])
    result = subprocess.run(
        [
            tool,
            "sign",
            "/fd",
            "SHA256",
            "/tr",
            "http://timestamp.digicert.com",
            "/td",
            "SHA256",
            "/f",
            str(certificate),
            "/p",
            os.environ.get("WIN_CSC_KEY_PASSWORD", ""),
            str(executable),
        ],
        check=False,
    )
    if result.returncode:
        raise SystemExit(
            f"SignTool 签名 {executable.name} 失败，退出码 {result.returncode}。"
        )


if __name__ == "__main__":
    sign_windows(Path(sys.argv[1]), Path(os.environ["WORDKEEP_SIGNING_CERTIFICATE"]))
