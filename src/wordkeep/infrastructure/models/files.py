"""定位 HanLP 资源，供准备脚本和模型加载器共用同一份文件清单。"""

import sys
from pathlib import Path

# 推理图的上限由导出脚本和推理端共用。编码窗口包含首尾两个特殊标记。
MODEL_BATCH_SIZE = 8
WINDOW_SIZE = 512
TAG_WINDOW_SIZE = 4096

MODEL_DIRECTORY = "executorch"
REQUIRED_RESOURCES = (
    "encode.pte",
    "tag.pte",
    "tokenizer.json",
    "characters.json",
    "labels.json",
)


def model_home() -> Path:
    """定位开发环境或 PyInstaller 资源根目录下的 HanLP 模型。"""
    bundle = getattr(sys, "_MEIPASS", None)
    root = Path(bundle) if bundle else Path(__file__).resolve().parents[4]
    return root / "resources" / "hanlp"


def checked_model_directory(home: Path | None) -> Path:
    """确认所有必需文件就绪，返回可交给运行库的绝对目录。"""
    if home is None:
        home = model_home()
    if not isinstance(home, Path) or not home.is_absolute():
        raise ValueError("home must be an absolute Path")
    model = home / MODEL_DIRECTORY
    for name in REQUIRED_RESOURCES:
        if not (model / name).is_file():
            raise FileNotFoundError(f"model resource is missing: {model / name}")
    return model
