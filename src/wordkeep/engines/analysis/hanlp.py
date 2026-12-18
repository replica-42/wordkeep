"""使用 ELECTRA 编码器和标注图执行分词、词性标注与实体识别。"""

from collections.abc import Sequence
from functools import cached_property
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

from wordkeep.engines.analysis.types import AnnotatedSentence, Entity, Token
from wordkeep.infrastructure.models import ModelResources, load_model

# 编码窗口按子词计数，包含首尾两个特殊标记。标注窗口按合并后的词计数。
WINDOW_SIZE = 512
MODEL_BATCH_SIZE = 8
TAG_WINDOW_SIZE = 4096
Span = tuple[int, int]


def _word_spans(offsets: list[Span], tags: list[str]) -> list[Span]:
    """修正重叠子词的分词标签，返回每个词覆盖的子词区间。"""
    # 同一字符经规范化后可能对应多个子词，原地调整 tags 以保持字符完整。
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
    """在词性标注前合并词条。带空格的词条按指定的分词边界匹配。"""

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
        """从左到右取最长匹配，合并后保留原有的子词坐标。"""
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
    """将 IOBES 标签还原为词序列中的实体区间。

    >>> words = [Token("上海", "NR"), Token("图书馆", "NN")]
    >>> _entities(words, ["B-ORG", "E-ORG"])
    (Entity(text='上海图书馆', label='ORG', start=0, end=2),)
    """
    # 遇到新边界或类别变化时，收束前一个实体。末尾追加 O 以处理缺失的结束标签。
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
    """拆分超长输入，使相邻窗口重叠一半，每个窗口都保留 CLS 和 SEP。"""
    width = WINDOW_SIZE - 2
    stride = width // 2
    pieces = ids[1:-1]
    windows = [
        [ids[0], *pieces[i : i + width], ids[-1]] for i in range(0, len(pieces), stride)
    ]
    tail = windows[-1][1:]
    # 若上一个窗口已覆盖完整尾部，就无需再对相同的结尾编码。
    if windows[-2][-len(tail) :] == tail:
        windows.pop()
    return windows


def _restore_windows(windows: list[NDArray[np.float32]]) -> NDArray[np.float32]:
    """拼接各窗口的中间部分，只在整句首尾保留边缘位置。"""
    margin = (WINDOW_SIZE - 2) // 4 + 1
    center_end = margin + (WINDOW_SIZE - 2) // 2
    center = [window[margin:center_end] for window in windows]
    tail = windows[-1][center_end:]
    return np.concatenate([windows[0][:margin], *center, tail])


class HanLPAnnotator:
    """按需加载一套 HanLP 资源，完成分词、词性标注和实体识别。

    默认从工程资源目录读取模型。迁移资源或单独测试时，model_home 可指定
    包含 executorch 子目录的绝对路径。每个实例独立持有自己的推理资源。
    """

    def __init__(self, model_home: Path | None = None) -> None:
        """记下资源位置，将实际加载推迟到第一条待标注的句子。"""
        self._home = model_home

    @cached_property
    def _model(self) -> ModelResources:
        """在执行推理的进程内复用资源，实例释放时一并释放模型。"""
        return load_model(self._home)

    def _wordpieces(self, text: str) -> tuple[list[int], list[Span]]:
        """返回带首尾特殊标记的编号序列和正文子词的字符区间。"""
        normalized = text.translate(self._model.characters)
        encoding = self._model.tokenizer.encode(normalized)
        ids = [encoding.ids[0]]
        offsets: list[Span] = []
        end = 0
        for idx, (start, stop) in zip(
            encoding.ids[1:-1], encoding.offsets[1:-1], strict=True
        ):
            if start > end and not normalized[end:start].isspace():
                # 用未知词补齐分词器跳过的非空白片段，保留原句中的字符位置。
                ids.append(self._model.unk)
                offsets.append((end, start))
            if stop == end and offsets and offsets[-1][0] < start:
                offsets[-1] = (offsets[-1][0], start)
            ids.append(idx)
            offsets.append((start, stop))
            end = stop
        if normalized and not offsets and not normalized.isspace():
            ids.append(self._model.unk)
            offsets.append((0, len(normalized)))
        ids.append(encoding.ids[-1])
        return ids, offsets

    def _encode_batch(
        self, inputs: Sequence[list[int]]
    ) -> tuple[NDArray[np.float32], NDArray[np.float32]]:
        """将同批子词序列补齐到等长，返回隐藏向量和分词得分。"""
        ids = np.full(
            (len(inputs), max(map(len, inputs))), self._model.pad, dtype=np.int64
        )
        for row, values in zip(ids, inputs, strict=True):
            row[: len(values)] = values
        hidden, scores = self._model.encoder.execute([ids])
        return np.asarray(hidden), np.asarray(scores)

    def _encode_long(
        self, ids: list[int]
    ) -> tuple[NDArray[np.float32], NDArray[np.float32]]:
        """分窗口编码长句，移除补齐位置并按原始子词顺序拼接两组输出。"""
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
        """将词向量补齐并标记有效位置，分别返回词性序列和实体标签序列。"""
        width = max(map(len, inputs))
        hidden = np.zeros((len(inputs), width, inputs[0].shape[-1]), dtype=np.float32)
        mask = np.zeros((len(inputs), width), dtype=np.bool_)
        for i, features in enumerate(inputs):
            hidden[i, : len(features)] = features
            mask[i, : len(features)] = True
        pos, ner = self._model.tagger.execute([hidden, mask])
        return self._decode(pos, "pos", inputs), self._decode(ner, "ner", inputs)

    def _decode(
        self, scores: Any, task: str, inputs: Sequence[NDArray[np.float32]]
    ) -> list[list[str]]:
        """在每个有效位置选取得分最高的标签，按各句的实际词数截断。"""
        labels = self._model.labels[task]
        return [
            [labels[index] for index in row[: len(features)]]
            for row, features in zip(np.asarray(scores).argmax(-1), inputs, strict=True)
        ]

    def annotate(
        self, sentences: Sequence[str], dictionary: frozenset[str]
    ) -> list[AnnotatedSentence]:
        """先按词表合并分词结果，再标注词性和实体，按输入顺序返回。"""
        lexicon = _Dictionary(dictionary)
        encoded = [self._wordpieces(sentence) for sentence in sentences]
        results = [AnnotatedSentence(text, ()) for text in sentences]
        # 按长度组批可减少补齐开销。结果写回原索引，空句也保留自己的位置。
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
                    self._model.labels["tok"][label]
                    for label in logits[1 : len(offsets) + 1].argmax(-1)
                ]
                spans = lexicon.merge(sentences[i], offsets, _word_spans(offsets, tags))
                word_offsets.append(
                    [(offsets[a][0], offsets[b - 1][1]) for a, b in spans]
                )
                # 编码结果的第 0 位是 CLS，子词区间平移一位后取均值得到词向量。
                word_features.append(
                    np.stack([hidden[a + 1 : b + 1].mean(axis=0) for a, b in spans])
                )

            # 仅在超过标注图的窗口上限时拆句，尽量保留完整上下文。
            chunks = [
                features[start : start + self._model.tag_window_size]
                for features in word_features
                for start in range(0, len(features), self._model.tag_window_size)
            ]
            tagged_pos: list[list[str]] = []
            tagged_ner: list[list[str]] = []
            for start in range(0, len(chunks), self._model.tag_batch_size):
                pos, ner = self._tag_batch(
                    chunks[start : start + self._model.tag_batch_size]
                )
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
