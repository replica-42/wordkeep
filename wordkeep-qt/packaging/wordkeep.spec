import os
from pathlib import Path
from runpy import run_path

root = Path(SPECPATH).parent
source = root / "src/wordkeep_qt"
shared = run_path(str(root.parent / "wordkeep-backend/packaging/build.py"))

application = Analysis(
    [str(root / "packaging/entry.py")],
    pathex=[str(root / "src"), str(root.parent / "wordkeep-backend/src")],
    binaries=shared["executorch_binaries"](),
    datas=[
        (str(source / "qml"), "wordkeep_qt/qml"),
        (str(source / "assets"), "wordkeep_qt/assets"),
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
    console=os.name != "nt",
    icon=str(root.parent / "wordkeep-app/resources/icon.ico") if os.name == "nt" else None,
    upx=False,
)
bundle = COLLECT(
    executable, application.binaries, application.datas, upx=False, name="wordkeep-app"
)
