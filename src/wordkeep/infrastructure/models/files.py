"""定位 HanLP 资源，供准备脚本和模型加载器共用同一份文件清单。"""

from pathlib import Path

MODEL_DIRECTORY = "executorch"
REQUIRED_RESOURCES = (
    "encode.pte",
    "tag.pte",
    "tokenizer.json",
    "characters.json",
    "labels.json",
)


def model_home() -> Path:
    """返回源码工程中的 HanLP 资源目录，路径与进程的当前工作目录无关。"""
    return Path(__file__).resolve().parents[4] / "resources" / "hanlp"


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
