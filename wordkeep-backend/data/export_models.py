"""Export the three Wordkeep tasks from the verified HanLP checkpoint."""

import argparse
import json
import os
import shutil
from importlib.metadata import distribution
from pathlib import Path

import torch
from torch import Tensor, nn

from wordkeep_backend.core.hanlp_backend import (
    MODEL_BATCH_SIZE,
    TAG_WINDOW_SIZE,
    WINDOW_SIZE,
)

CHECKPOINT = "mtl/close_tok_pos_ner_srl_dep_sdp_con_electra_small_20220626_175100"
CHARACTERS = "utils/char_table_20210602_202632.json"
TASKS = {"tok": "tok/coarse", "pos": "pos/ctb", "ner": "ner/ontonotes"}


class Encoder(nn.Module):
    def __init__(self, model):
        super().__init__()
        self.electra = model.encoder.transformer
        self.classifier = model.decoders[TASKS["tok"]].classifier

    def forward(self, ids: Tensor) -> tuple[Tensor, Tensor]:
        hidden = self.electra(ids, ids.ne(0), None)[0]
        return hidden, self.classifier(hidden)


class Tagger(nn.Module):
    def __init__(self, model):
        super().__init__()
        self.pos = model.decoders[TASKS["pos"]]
        self.ner = model.decoders[TASKS["ner"]]

    def forward(self, hidden: Tensor, mask: Tensor) -> tuple[Tensor, Tensor]:
        return self.pos(hidden, {}, mask), self.ner(hidden, {}, mask)


def export(source: Path, destination: Path) -> None:
    os.environ["HANLP_HOME"] = str(source)
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    if os.name == "nt":
        # ExecuTorch 1.6 looks for a resource named flatc on every platform.
        flatc = distribution("executorch").locate_file("executorch/data/bin/flatc.exe")
        os.environ.setdefault("FLATC_EXECUTABLE", str(flatc))
    import hanlp
    from executorch.backends.xnnpack.partition.xnnpack_partitioner import (
        XnnpackPartitioner,
    )
    from executorch.exir import to_edge_transform_and_lower
    from hanlp.layers.transformers.pt_imports import AutoTokenizer_
    from hanlp.layers.transformers.relative_transformer import (
        RelativeSinusoidalPositionalEmbedding,
    )

    torch.set_num_threads(2)
    component = hanlp.load(str(source / CHECKPOINT), devices=-1, verbose=False)
    model = component.model.eval()
    examples = torch.tensor([[101, 2769, 3221, 102], [101, 1962, 102, 0]])
    batch = torch.export.Dim("batch", min=1, max=MODEL_BATCH_SIZE)
    sequence = torch.export.Dim("sequence", min=2, max=WINDOW_SIZE)
    words = torch.export.Dim("words", min=1, max=TAG_WINDOW_SIZE)
    tag_shape = {1: words}
    destination.mkdir(parents=True, exist_ok=True)
    with torch.no_grad():
        encoder = Encoder(model).eval()
        program = torch.export.export(
            encoder, (examples,), dynamic_shapes=({0: batch, 1: sequence},)
        )
        pte = to_edge_transform_and_lower(
            program, partitioner=[XnnpackPartitioner()]
        ).to_executorch()
        (destination / "encode.pte").write_bytes(pte.buffer)
        features = encoder(examples[:1])[0][:, 1:3].contiguous()
        mask = torch.ones(features.shape[:2], dtype=torch.bool)
        tagger = Tagger(model).eval()
        # Reserve positions for the entire range before tracing; HanLP normally
        # grows these buffers lazily. Keep the center just beyond the longest input.
        for embedding in tagger.modules():
            if (
                isinstance(embedding, RelativeSinusoidalPositionalEmbedding)
                and embedding.origin_shift <= TAG_WINDOW_SIZE
            ):
                weights = embedding.get_embedding(
                    2 * (TAG_WINDOW_SIZE + 1),
                    embedding.embedding_dim,
                    embedding.padding_idx,
                )
                embedding.weights = weights
                embedding.origin_shift = weights.size(0) // 2
        program = torch.export.export(
            tagger, (features, mask), dynamic_shapes=(tag_shape, tag_shape)
        )
        # The relative-attention head needs the portable kernels for variable lengths.
        pte = to_edge_transform_and_lower(program).to_executorch()
        (destination / "tag.pte").write_bytes(pte.buffer)
    tokenizer = AutoTokenizer_.from_pretrained(component.config.encoder.transformer)
    tokenizer.backend_tokenizer.save(str(destination / "tokenizer.json"))
    shutil.copyfile(source / CHARACTERS, destination / "characters.json")
    labels = {
        key: component[task].vocabs["tag"].idx_to_token for key, task in TASKS.items()
    }
    (destination / "labels.json").write_text(
        json.dumps(labels, ensure_ascii=False) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    export(args.source.resolve(), args.destination.resolve())
