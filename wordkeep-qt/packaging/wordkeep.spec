import os
import sys
import tomllib
from pathlib import Path
from runpy import run_path

root = Path(SPECPATH).parent
source = root / "src/wordkeep_qt"
shared = run_path(str(root.parent / "wordkeep-backend/packaging/build.py"))
macos = sys.platform == "darwin"
signing_identity = (os.environ.get("WORDKEEP_CODESIGN_IDENTITY") or None) if macos else None
version = os.environ.get("WORDKEEP_QT_BUNDLE_VERSION")
if version is None:
    with (root / "pyproject.toml").open("rb") as stream:
        version = tomllib.load(stream)["project"]["version"]
version_file = Path(workpath) / "version.txt"
version_file.write_text(version, encoding="utf-8")

application = Analysis(
    [str(root / "packaging/entry.py")],
    pathex=[str(root / "src"), str(root.parent / "wordkeep-backend/src")],
    binaries=shared["executorch_binaries"](),
    datas=[
        (str(source / "qml"), "wordkeep_qt/qml"),
        (str(source / "assets"), "wordkeep_qt/assets"),
        (str(root.parent / "docs/usage/LLM_USAGE.md"), "wordkeep_qt"),
        (str(version_file), "wordkeep_qt"),
    ],
    hiddenimports=list(shared["EXECUTORCH_IMPORTS"]),
    hooksconfig={"matplotlib": {"backends": ["Agg"]}},
    excludes=["hanlp", "torch", "transformers", "executorch.exir", "tkinter"],
    noarchive=True,
)
executable = EXE(
    PYZ(application.pure),
    application.scripts,
    [],
    exclude_binaries=True,
    name="wordkeep-app",
    console=not (macos or os.name == "nt"),
    icon=str(root / "packaging/icons/icon.ico") if os.name == "nt" else None,
    codesign_identity=signing_identity,
    upx=False,
)
bundle = COLLECT(
    executable, application.binaries, application.datas, upx=False, name="wordkeep-app"
)
if macos:
    app = BUNDLE(
        bundle,
        name="wordkeep-app.app",
        icon=str(root / "packaging/icons/icon.icns"),
        bundle_identifier="com.replica42.wordkeep",
        version=version,
        info_plist={
            "CFBundleName": "拾言 Wordkeep",
            "CFBundleDisplayName": "拾言 Wordkeep",
            "CFBundleVersion": version.split("-", 1)[0],
            "LSMinimumSystemVersion": "26.0",
        },
    )
