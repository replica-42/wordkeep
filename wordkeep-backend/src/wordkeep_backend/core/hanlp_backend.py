"""Run the exported HanLP ELECTRA Small model with NumPy and ExecuTorch."""

import json
import os
from collections.abc import Sequence
from typing import Any

import numpy as np
from numpy.typing import NDArray
from tokenizers import Tokenizer

from wordkeep_backend.core.analysis import AnnotatedSentence, Entity, Token
from wordkeep_backend.core.config import AnalysisConfig

MODEL_DIRECTORY = "executorch"
WINDOW_SIZE = 512
MODEL_BATCH_SIZE = 8
TAG_WINDOW_SIZE = 4096
REQUIRED_RESOURCES = (
    "encode.pte",
    "tag.pte",
    "tokenizer.json",
    "characters.json",
    "labels.json",
)

Span = tuple[int, int]


def _word_spans(offsets: list[Span], tags: list[str]) -> list[Span]:
    # A normalized character can occupy multiple WordPieces at the same offset.
    end = -1
    for i, (start, stop) in enumerate(offsets):
        if start < end:
            tag = tags[i - 1]
            if tag == "S":
                tags[i - 1] = "B"
            elif tag == "E":
                tags[i - 1] = "M"
            tags[i] = "M"
        end = stop
    bounds = [0, *(i for i in range(1, len(tags)) if tags[i] in ("B", "S")), len(tags)]
    return list(zip(bounds[:-1], bounds[1:], strict=True))


class _Dictionary:
    def __init__(self, entries: frozenset[str]) -> None:
        self.words = set[str]()
        self.phrases = set[tuple[str, ...]]()
        for entry in entries:
            parts = tuple(entry.split())
            if len(parts) > 1:
                self.phrases.add(parts)
            elif parts:
                self.words.add(entry)
        self.word_prefixes = {
            word[:i] for word in self.words for i in range(1, len(word) + 1)
        }
        self.phrase_prefixes = {
            phrase[:i] for phrase in self.phrases for i in range(1, len(phrase) + 1)
        }

    def merge(self, text: str, offsets: list[Span], spans: list[Span]) -> list[Span]:
        if not (self.words or self.phrases):
            return spans
        words = [text[offsets[a][0] : offsets[b - 1][1]] for a, b in spans]
        result = []
        start = 0
        while start < len(words):
            joined = ""
            longest = start + 1
            for end in range(start + 1, len(words) + 1):
                joined += words[end - 1]
                parts = tuple(words[start:end]) if self.phrases else ()
                if joined in self.words or parts in self.phrases:
                    longest = end
                if (
                    joined not in self.word_prefixes
                    and parts not in self.phrase_prefixes
                ):
                    break
            result.append((spans[start][0], spans[longest - 1][1]))
            start = longest
        return result


def _entities(words: Sequence[Token], tags: Sequence[str]) -> tuple[Entity, ...]:
    # IOBES can contain incomplete chunks. A label or boundary change closes them.
    entities = []
    start = 0
    previous, label = "O", ""
    for i, tag in enumerate((*tags, "O")):
        boundary, _, current_label = tag.partition("-")
        if previous != "O" and (
            previous in ("E", "S")
            or boundary in ("B", "S", "O")
            or label != current_label
        ):
            entities.append(
                Entity("".join(word.text for word in words[start:i]), label, start, i)
            )
        if boundary != "O" and (
            boundary in ("B", "S")
            or previous in ("O", "E", "S")
            or label != current_label
        ):
            start = i
        previous, label = boundary, current_label
    return tuple(entities)


def _wordpiece_windows(ids: list[int]) -> list[list[int]]:
    # Match the checkpoint's 50% overlap, retaining CLS/SEP around every window.
    width = WINDOW_SIZE - 2
    stride = width // 2
    pieces = ids[1:-1]
    windows = [
        [ids[0], *pieces[i : i + width], ids[-1]] for i in range(0, len(pieces), stride)
    ]
    tail = windows[-1][1:]
    if windows[-2][-len(tail) :] == tail:
        windows.pop()
    return windows


def _restore_windows(windows: list[NDArray[np.float32]]) -> NDArray[np.float32]:
    margin = (WINDOW_SIZE - 2) // 4 + 1
    center_end = margin + (WINDOW_SIZE - 2) // 2
    center = [window[margin:center_end] for window in windows]
    tail = windows[-1][center_end:]
    return np.concatenate([windows[0][:margin], *center, tail])


class HanLPAnnotator:
    def __init__(self, config: AnalysisConfig) -> None:
        model = config.hanlp_home / MODEL_DIRECTORY
        for name in REQUIRED_RESOURCES:
            if not (model / name).is_file():
                raise FileNotFoundError(f"model resource is missing: {model / name}")

        os.environ.setdefault("EXECUTORCH_PYBINDINGS_TENSOR_OUTPUT", "executorch")
        from executorch.runtime import Runtime  # type: ignore

        runtime = Runtime.get()
        self._encode = runtime.load_program(model / "encode.pte").load_method("forward")
        self._tag = runtime.load_program(model / "tag.pte").load_method("forward")
        # Respect the loaded artifact's bounds, including older exports.
        self._tag_batch_size, self._tag_window_size, _ = (
            self._tag.metadata.input_tensor_meta(0).sizes()
        )
        self._tokenizer = Tokenizer.from_file(str(model / "tokenizer.json"))
        unk = self._tokenizer.token_to_id("[UNK]")
        pad = self._tokenizer.token_to_id("[PAD]")
        if unk is None or pad is None:
            raise ValueError("the model tokenizer must provide [UNK] and [PAD]")
        self._unk = unk
        self._pad = pad
        self._characters = str.maketrans(
            json.loads((model / "characters.json").read_text(encoding="utf-8"))
        )
        self._labels: dict[str, list[str]] = json.loads(
            (model / "labels.json").read_text(encoding="utf-8")
        )

    def _wordpieces(self, text: str) -> tuple[list[int], list[Span]]:
        normalized = text.translate(self._characters)
        encoding = self._tokenizer.encode(normalized)
        ids = [encoding.ids[0]]
        offsets: list[Span] = []
        end = 0
        for idx, (start, stop) in zip(
            encoding.ids[1:-1], encoding.offsets[1:-1], strict=True
        ):
            if start > end and not normalized[end:start].isspace():
                ids.append(self._unk)
                offsets.append((end, start))
            if stop == end and offsets and offsets[-1][0] < start:
                offsets[-1] = (offsets[-1][0], start)
            ids.append(idx)
            offsets.append((start, stop))
            end = stop
        if normalized and not offsets and not normalized.isspace():
            ids.append(self._unk)
            offsets.append((0, len(normalized)))
        ids.append(encoding.ids[-1])
        return ids, offsets

    def _encode_batch(
        self, inputs: Sequence[list[int]]
    ) -> tuple[NDArray[np.float32], NDArray[np.float32]]:
        ids = np.full((len(inputs), max(map(len, inputs))), self._pad, dtype=np.int64)
        for row, values in zip(ids, inputs, strict=True):
            row[: len(values)] = values
        hidden, scores = self._encode.execute([ids])
        return np.asarray(hidden), np.asarray(scores)

    def _encode_long(
        self, ids: list[int]
    ) -> tuple[NDArray[np.float32], NDArray[np.float32]]:
        windows = _wordpiece_windows(ids)
        features: list[NDArray[np.float32]] = []
        scores: list[NDArray[np.float32]] = []
        for start in range(0, len(windows), MODEL_BATCH_SIZE):
            batch = windows[start : start + MODEL_BATCH_SIZE]
            hidden, logits = self._encode_batch(batch)
            features.extend(
                row[: len(window)] for row, window in zip(hidden, batch, strict=True)
            )
            scores.extend(
                row[: len(window)] for row, window in zip(logits, batch, strict=True)
            )
        return _restore_windows(features), _restore_windows(scores)

    def _tag_batch(
        self, inputs: Sequence[NDArray[np.float32]]
    ) -> tuple[list[list[str]], list[list[str]]]:
        width = max(map(len, inputs))
        hidden = np.zeros((len(inputs), width, inputs[0].shape[-1]), dtype=np.float32)
        mask = np.zeros((len(inputs), width), dtype=np.bool_)
        for i, features in enumerate(inputs):
            hidden[i, : len(features)] = features
            mask[i, : len(features)] = True
        pos, ner = self._tag.execute([hidden, mask])
        return self._decode(pos, "pos", inputs), self._decode(ner, "ner", inputs)

    def _decode(
        self, scores: Any, task: str, inputs: Sequence[NDArray[np.float32]]
    ) -> list[list[str]]:
        labels = self._labels[task]
        return [
            [labels[index] for index in row[: len(features)]]
            for row, features in zip(np.asarray(scores).argmax(-1), inputs, strict=True)
        ]

    def annotate(
        self, sentences: Sequence[str], dictionary: frozenset[str]
    ) -> list[AnnotatedSentence]:
        lexicon = _Dictionary(dictionary)
        encoded = [self._wordpieces(sentence) for sentence in sentences]
        results = [AnnotatedSentence(text, ()) for text in sentences]
        indices = sorted(
            (i for i, (_, offsets) in enumerate(encoded) if offsets),
            key=lambda i: len(encoded[i][0]),
        )
        for begin in range(0, len(indices), MODEL_BATCH_SIZE):
            batch = indices[begin : begin + MODEL_BATCH_SIZE]
            short = [i for i in batch if len(encoded[i][0]) <= WINDOW_SIZE]
            features: dict[int, tuple[NDArray[np.float32], NDArray[np.float32]]] = {}
            if short:
                hidden, scores = self._encode_batch([encoded[i][0] for i in short])
                features.update(
                    zip(short, zip(hidden, scores, strict=True), strict=True)
                )
            features.update(
                (i, self._encode_long(encoded[i][0]))
                for i in batch
                if i not in features
            )

            word_offsets = []
            word_features = []
            for i in batch:
                hidden, logits = features[i]
                offsets = encoded[i][1]
                tags = [
                    self._labels["tok"][label]
                    for label in logits[1 : len(offsets) + 1].argmax(-1)
                ]
                spans = lexicon.merge(sentences[i], offsets, _word_spans(offsets, tags))
                word_offsets.append(
                    [(offsets[a][0], offsets[b - 1][1]) for a, b in spans]
                )
                word_features.append(
                    np.stack([hidden[a + 1 : b + 1].mean(axis=0) for a, b in spans])
                )

            # Keep sentences whole whenever they fit and split only at the graph limit.
            chunks = [
                features[start : start + self._tag_window_size]
                for features in word_features
                for start in range(0, len(features), self._tag_window_size)
            ]
            tagged_pos: list[list[str]] = []
            tagged_ner: list[list[str]] = []
            for start in range(0, len(chunks), self._tag_batch_size):
                pos, ner = self._tag_batch(chunks[start : start + self._tag_batch_size])
                tagged_pos.extend(pos)
                tagged_ner.extend(ner)
            pos_tags = iter(tag for chunk in tagged_pos for tag in chunk)
            ner_tags = iter(tag for chunk in tagged_ner for tag in chunk)
            for i, offsets in zip(batch, word_offsets, strict=True):
                text = sentences[i]
                tokens = tuple(
                    Token(text[a:b], next(pos_tags), a, b) for a, b in offsets
                )
                results[i] = AnnotatedSentence(
                    text, tokens, _entities(tokens, [next(ner_tags) for _ in tokens])
                )
        return results
