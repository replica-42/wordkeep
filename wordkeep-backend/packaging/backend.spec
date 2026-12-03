# PyInstaller configuration: installed files are already expanded.
import os
from pathlib import Path
from runpy import run_path

root = Path(SPECPATH).parent
shared = run_path(str(root / 'packaging/build.py'))
hidden = [
    *shared['EXECUTORCH_IMPORTS'],
    'uvicorn.loops.asyncio',
    'uvicorn.protocols.http.h11_impl',
    'uvicorn.lifespan.off',
]
a = Analysis(
    [str(root / 'packaging' / 'backend_entry.py')],
    pathex=[],
    binaries=shared['executorch_binaries'](),
    datas=[],
    hiddenimports=hidden,
    hookspath=[],
    hooksconfig={'matplotlib': {'backends': ['Agg']}},
    excludes=[
        'tensorflow', 'tkinter', 'PyQt5', 'PyQt6', 'PySide2', 'PySide6',
        # Exclude development tools, including pytest's internal and legacy imports.
        'pytest', '_pytest', 'py', 'mypy', 'ruff', 'pre_commit',
        # ExecuTorch can run without its export APIs and their PyTorch imports.
        'hanlp', 'torch', 'transformers', 'executorch.exir',
    ],
    noarchive=True,
    optimize=0,
)
# Fonts are supplied by the user; wordcloud's stopwords remain import-time data.
a.datas = [
    entry for entry in a.datas
    if Path(entry[0]).as_posix() != 'wordcloud/DroidSansMono.ttf'
]

# The bootloader uses an empty PYZ header; modules are external pyc/py files.
assert not a.pure, 'Runtime modules must not be stored in a compressed PYZ'
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name='wordkeep-backend',
    console=os.name != 'nt',
    contents_directory='_internal',
    cdict={},  # Store bootstrap scripts uncompressed.
    upx=False,
    strip=False,
    codesign_identity=os.environ.get('WORDKEEP_CODESIGN_IDENTITY'),
    entitlements_file=str(root / 'packaging' / 'backend-entitlements.plist') if os.name != 'nt' else None,
)
collection = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name='wordkeep-backend')
