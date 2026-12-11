"""Use the platform signing tools with the release certificates."""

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
            raise SystemExit(
                "Provide a certificate file, HTTPS URL, or Base64 certificate."
            ) from None
    return certificate


def security(*args: str) -> str:
    result = subprocess.run(
        ["/usr/bin/security", *args], capture_output=True, text=True
    )
    if result.returncode:
        raise SystemExit(f"security {args[0]} failed: {result.stderr.strip()}")
    return result.stdout


@contextmanager
def mac_signing_identity() -> Iterator[str | None]:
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
        raise SystemExit(
            "Use WORDKEEP_CODESIGN_IDENTITY to select a Developer ID certificate."
        )
    return identities[0]


def sign_windows(executable: Path, certificate: Path) -> None:
    tool = shutil.which("signtool")
    if tool is None:
        sdk = Path(os.environ["ProgramFiles(x86)"]) / "Windows Kits/10/bin"
        candidates = sorted(sdk.glob("10.*/x64/signtool.exe"), reverse=True)
        if not candidates:
            raise SystemExit("Install SignTool from the Windows SDK.")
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
            f"SignTool failed for {executable.name} ({result.returncode})."
        )


if __name__ == "__main__":
    sign_windows(Path(sys.argv[1]), Path(os.environ["WORDKEEP_SIGNING_CERTIFICATE"]))
