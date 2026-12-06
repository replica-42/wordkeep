"""Application-supplied settings and resource path resolution."""

import json
import math
from collections.abc import Mapping
from dataclasses import dataclass, fields
from pathlib import Path


def _resource_path(value: object, name: str, base_dir: Path) -> Path:
    if not isinstance(value, (str, Path)) or not str(value).strip():
        raise ValueError(f"{name} must be a nonempty file-system path")
    path = Path(value).expanduser()
    return (path if path.is_absolute() else base_dir / path).resolve()


@dataclass(frozen=True, slots=True)
class AnalysisConfig:
    """Resolved resources and inference settings for one Python worker."""

    hanlp_home: Path
    stopwords_path: Path
    dictionary_path: Path
    batch_size: int
    min_word_length: int
    min_occurrences: int
    max_examples: int

    def __post_init__(self) -> None:
        for name in ("hanlp_home", "stopwords_path", "dictionary_path"):
            path = getattr(self, name)
            if not isinstance(path, Path) or not path.is_absolute():
                raise ValueError(f"{name} must be an absolute Path")
        for name in ("batch_size", "min_word_length", "min_occurrences"):
            _positive_integer(getattr(self, name), name)
        _nonnegative_integer(self.max_examples, "max_examples")

    @classmethod
    def from_mapping(
        cls, values: Mapping[str, object], *, base_dir: Path
    ) -> AnalysisConfig:
        """Resolve an application's decoded JSON section against its resource root."""
        if not isinstance(values, Mapping):
            raise ValueError("analysis configuration must be an object")
        if not base_dir.is_absolute():
            raise ValueError("base_dir must be an absolute Path")
        required = {field.name for field in fields(cls)}
        unknown = values.keys() - required
        if unknown:
            raise ValueError(f"unknown analysis settings: {', '.join(sorted(unknown))}")
        missing = required - values.keys()
        if missing:
            raise ValueError(f"missing analysis settings: {', '.join(sorted(missing))}")
        return cls(
            hanlp_home=_resource_path(values["hanlp_home"], "hanlp_home", base_dir),
            stopwords_path=_resource_path(
                values["stopwords_path"], "stopwords_path", base_dir
            ),
            dictionary_path=_resource_path(
                values["dictionary_path"], "dictionary_path", base_dir
            ),
            batch_size=_positive_integer(values["batch_size"], "batch_size"),
            min_word_length=_positive_integer(
                values["min_word_length"], "min_word_length"
            ),
            min_occurrences=_positive_integer(
                values["min_occurrences"], "min_occurrences"
            ),
            max_examples=_nonnegative_integer(values["max_examples"], "max_examples"),
        )


def _positive_integer(value: object, name: str) -> int:
    if type(value) is not int or value < 1:
        raise ValueError(f"{name} must be a positive integer")
    return value


def _nonnegative_integer(value: object, name: str) -> int:
    if type(value) is not int or value < 0:
        raise ValueError(f"{name} must be a nonnegative integer")
    return value


def _nonempty_string(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a nonempty string")
    return value


def _validate_scale(value: object) -> float:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise ValueError("scale must be a finite number greater than or equal to 1")
    scale = float(value)
    if not math.isfinite(scale) or scale < 1:
        raise ValueError("scale must be a finite number greater than or equal to 1")
    return scale


def _validate_orientation(value: object) -> float:
    if (
        not isinstance(value, (int, float))
        or isinstance(value, bool)
        or not 0 <= value <= 1
    ):
        raise ValueError("prefer_horizontal must be a number between 0 and 1")
    return float(value)


@dataclass(frozen=True, slots=True)
class WordCloudConfig:
    """Font and layout settings; dimensions are multiplied by scale on export."""

    font_path: Path
    width: int
    height: int
    max_words: int
    colormap: str
    scale: float
    background_color: str | None
    prefer_horizontal: float

    def __post_init__(self) -> None:
        if not isinstance(self.font_path, Path) or not self.font_path.is_absolute():
            raise ValueError("font_path must be an absolute Path")
        for name in ("width", "height", "max_words"):
            _positive_integer(getattr(self, name), name)
        _validate_scale(self.scale)
        _nonempty_string(self.colormap, "colormap")
        if self.background_color is not None:
            _nonempty_string(self.background_color, "background_color")
        _validate_orientation(self.prefer_horizontal)

    @classmethod
    def from_mapping(
        cls, values: Mapping[str, object], *, base_dir: Path
    ) -> WordCloudConfig:
        """Resolve a selected system font or custom font against the resource root."""
        if not isinstance(values, Mapping):
            raise ValueError("wordcloud configuration must be an object")
        if not base_dir.is_absolute():
            raise ValueError("base_dir must be an absolute Path")
        required = {field.name for field in fields(cls)}
        unknown = values.keys() - required
        if unknown:
            raise ValueError(
                f"unknown wordcloud settings: {', '.join(sorted(unknown))}"
            )
        missing = required - values.keys()
        if missing:
            raise ValueError(
                f"missing wordcloud settings: {', '.join(sorted(missing))}"
            )
        background = values["background_color"]
        return cls(
            font_path=_resource_path(values["font_path"], "font_path", base_dir),
            width=_positive_integer(values["width"], "width"),
            height=_positive_integer(values["height"], "height"),
            max_words=_positive_integer(values["max_words"], "max_words"),
            colormap=_nonempty_string(values["colormap"], "colormap"),
            scale=_validate_scale(values["scale"]),
            background_color=None
            if background is None
            else _nonempty_string(background, "background_color"),
            prefer_horizontal=_validate_orientation(values["prefer_horizontal"]),
        )


def _load_section(path: str | Path, name: str) -> tuple[dict[str, object], Path]:
    config_path = Path(path).expanduser().resolve()
    with config_path.open(encoding="utf-8-sig") as stream:
        payload = json.load(stream)
    if not isinstance(payload, dict) or not isinstance(payload.get(name), dict):
        raise ValueError(f"configuration must contain a {name} object")
    return payload[name], config_path.parent


def load_config(path: str | Path) -> AnalysisConfig:
    """Read the analysis section of an application JSON configuration file."""
    values, base_dir = _load_section(path, "analysis")
    return AnalysisConfig.from_mapping(values, base_dir=base_dir)


def load_wordcloud_config(path: str | Path) -> WordCloudConfig:
    """Read the wordcloud section of the same application configuration file."""
    values, base_dir = _load_section(path, "wordcloud")
    return WordCloudConfig.from_mapping(values, base_dir=base_dir)
