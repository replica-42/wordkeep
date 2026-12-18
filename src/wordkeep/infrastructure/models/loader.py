"""加载 HanLP 模型的 ExecuTorch 推理图、分词器和标签。"""

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol

from wordkeep.infrastructure.models.files import checked_model_directory

if TYPE_CHECKING:
    from collections.abc import Sequence

    from numpy.typing import NDArray
    from tokenizers import Tokenizer


class ModelMethod(Protocol):
    """定义编码和标注所需的最小模型调用接口。"""

    def execute(self, inputs: list[NDArray[Any]]) -> Sequence[Any]:
        """按推理图声明的顺序接收输入数组，返回各输出张量。"""
        ...


@dataclass(frozen=True, slots=True)
class ModelResources:
    """一套只读模型资源，包含推理方法、词元映射和标注图的批次与窗口上限。"""

    encoder: ModelMethod
    tagger: ModelMethod
    tokenizer: Tokenizer
    characters: dict[int, str]
    labels: dict[str, list[str]]
    unk: int
    pad: int
    tag_batch_size: int
    tag_window_size: int


def load_model(home: Path | None = None) -> ModelResources:
    """从 home 下的 executorch 目录加载资源，省略时使用工程自带的模型目录。

    在初始化运行库之前检查全部资源。缺文件时抛出 FileNotFoundError，
    分词器缺少 [UNK] 或 [PAD] 时抛出 ValueError。由调用方管理实例复用。
    """
    model = checked_model_directory(home)

    from tokenizers import Tokenizer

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
    return ModelResources(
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
