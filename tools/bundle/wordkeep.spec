"""为 PyInstaller 指定拾言桌面入口、平台资源和应用元数据。"""

import os
import sys
import tomllib
from pathlib import Path

bundle_dir = Path(SPECPATH).resolve()
root = bundle_dir.parents[1]
sys.path.insert(0, str(root))
from tools.bundle.resources import application_data, executorch_binaries

macos = sys.platform == "darwin"
signing_identity = (
    (os.environ.get("WORDKEEP_CODESIGN_IDENTITY") or None) if macos else None
)
version = os.environ.get("WORDKEEP_QT_BUNDLE_VERSION")
if version is None:
    with (root / "pyproject.toml").open("rb") as stream:
        version = tomllib.load(stream)["project"]["version"]
version_file = Path(workpath) / "version.txt"
version_file.write_text(version, encoding="utf-8")

application = Analysis(
    [str(root / "src/wordkeep/__main__.py")],
    pathex=[str(root / "src")],
    binaries=executorch_binaries(),
    datas=application_data(version_file),
    hiddenimports=[
        "executorch.extension.pybindings._C",
        "executorch.extension.pybindings.data_loader",
    ],
    hooksconfig={"matplotlib": {"backends": ["Agg"]}},
    excludes=["hanlp", "torch", "transformers", "executorch.exir", "tkinter", "mypy"],
    noarchive=True,
)
executable = EXE(
    PYZ(application.pure),
    application.scripts,
    [],
    exclude_binaries=True,
    name="wordkeep-app",
    console=not (macos or os.name == "nt"),
    icon=str(bundle_dir / "icons/icon.ico") if os.name == "nt" else None,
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
        icon=str(bundle_dir / "icons/icon.icns"),
        bundle_identifier="com.replica42.wordkeep",
        version=version,
        info_plist={
            "CFBundleName": "拾言 Wordkeep",
            "CFBundleDisplayName": "拾言 Wordkeep",
            "CFBundleVersion": version.split("-", 1)[0],
            "LSMinimumSystemVersion": "26.0",
        },
    )
