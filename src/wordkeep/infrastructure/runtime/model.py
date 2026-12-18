"""从指定的资源目录加载完整的 ExecuTorch 分词模型。"""

import json
import os
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from wordkeep.engines.analysis.hanlp import HanLPAnnotator

MODEL_DIRECTORY = "executorch"
REQUIRED_RESOURCES = (
    "encode.pte",
    "tag.pte",
    "tokenizer.json",
    "characters.json",
    "labels.json",
)


def load_model(home: Path) -> HanLPAnnotator:
    """从 home 下的 executorch 目录加载一套完整标注器。

    在初始化运行库之前检查全部资源。缺文件时抛出 FileNotFoundError，
    分词器缺少 [UNK] 或 [PAD] 时抛出 ValueError。由调用方管理实例复用。
    """
    model = home / MODEL_DIRECTORY
    for name in REQUIRED_RESOURCES:
        if not (model / name).is_file():
            raise FileNotFoundError(f"model resource is missing: {model / name}")

    from tokenizers import Tokenizer

    from wordkeep.engines.analysis.hanlp import HanLPAnnotator

    tokenizer = Tokenizer.from_file(str(model / "tokenizer.json"))
    unk, pad = tokenizer.token_to_id("[UNK]"), tokenizer.token_to_id("[PAD]")
    if unk is None or pad is None:
        raise ValueError("the model tokenizer must provide [UNK] and [PAD]")
    characters = str.maketrans(
        json.loads((model / "characters.json").read_text(encoding="utf-8"))
    )
    labels = json.loads((model / "labels.json").read_text(encoding="utf-8"))
    os.environ.setdefault("EXECUTORCH_PYBINDINGS_TENSOR_OUTPUT", "executorch")
    from executorch.runtime import Runtime  # type: ignore

    runtime = Runtime.get()
    encoder = runtime.load_program(model / "encode.pte").load_method("forward")
    tagger = runtime.load_program(model / "tag.pte").load_method("forward")
    # 各版导出图的批量和词数上限不同，以当前模型的输入元数据为准。
    batch_size, window_size, _ = tagger.metadata.input_tensor_meta(0).sizes()
    return HanLPAnnotator(
        encoder,
        tagger,
        tokenizer,
        characters,
        labels,
        unk,
        pad,
        batch_size,
        window_size,
    )
