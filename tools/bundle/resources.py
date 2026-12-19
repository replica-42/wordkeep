"""列出 PyInstaller 需要显式携带的动态库、界面、插件与推理文件。"""

import importlib.metadata
import os
from pathlib import Path

from tools import ROOT
from tools.models.prepare import MANIFEST, prepare
from wordkeep.infrastructure.models import MODEL_DIRECTORY, REQUIRED_RESOURCES


def application_data(version_file: Path) -> list[tuple[str, str]]:
    """返回源路径和包内目标目录，仅携带推理所需的模型文件。"""
    qt = ROOT / "src/wordkeep/qt"
    plugins = "wordkeep/agent/plugins"
    model = prepare(ROOT / "resources/hanlp")
    adapters = "wordkeep/qt/adapters"
    return [
        (str(qt / "qml"), "wordkeep/qt/qml"),
        (str(qt / "assets"), "wordkeep/qt/assets"),
        (str(ROOT / "src" / plugins / "skills"), f"{plugins}/skills"),
        (str(ROOT / "src" / plugins / "templates"), f"{plugins}/templates"),
        (str(ROOT / "docs/usage/LLM_USAGE.md"), adapters),
        (str(version_file), adapters),
        (str(MANIFEST), "resources"),
        *(
            (str(model / name), f"resources/hanlp/{MODEL_DIRECTORY}")
            for name in REQUIRED_RESOURCES
        ),
    ]


def executorch_binaries() -> list[tuple[str, str]]:
    """按当前平台选择 ExecuTorch 运行库，保留其相对加载路径。"""
    runtime = importlib.metadata.distribution("executorch")
    libraries = [
        "executorch",
        "executorch_kernels_optimized",
        "executorch_backend_xnnpack",
        "executorch_threadpool",
        "executorch_etdump",
    ]
    if os.name == "nt":
        libraries += ["executorch_backend_openvino"]
        prefix, suffix = "", ".dll"
    else:
        libraries += ["executorch_backend_coreml", "executorch_backend_mlx"]
        prefix, suffix = "lib", ".dylib"
    return [
        (
            str(runtime.locate_file(f"executorch/lib/{prefix}{name}{suffix}")),
            "executorch/lib",
        )
        for name in libraries
    ]
