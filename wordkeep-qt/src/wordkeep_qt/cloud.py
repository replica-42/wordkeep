"""Cloud parameters and image options shared by the controller and QML."""

from dataclasses import dataclass
from pathlib import Path

from PySide6.QtGui import QImageReader
from wordkeep_backend import SystemFont, TextMaskGlyph, WordCloudConfig

CHINESE_FONT_NAMES = (
    "pingfang",
    "noto sans cjk",
    "yahei",
    "hiragino sans gb",
    "微软雅黑",
)


@dataclass(frozen=True, slots=True)
class MaskImage:
    name: str
    width: int
    height: int
    source: Path | bytes
    glyphs: tuple[TextMaskGlyph, ...] = ()

    @classmethod
    def from_file(cls, path: Path) -> MaskImage:
        size = QImageReader(str(path)).size()
        if size.isEmpty() or max(size.width(), size.height()) > 65_535:
            raise ValueError(
                "无法读取蒙版尺寸，请选择有效的 PNG、JPEG、BMP 或 WebP 图片。"
            )
        return cls(path.name, size.width(), size.height(), path)

    def read_bytes(self) -> bytes:
        return (
            self.source.read_bytes() if isinstance(self.source, Path) else self.source
        )

    @property
    def is_text(self) -> bool:
        return isinstance(self.source, bytes)


class CloudOptions:
    def __init__(self) -> None:
        self.fonts: list[dict[str, str]] = []
        self.colormaps: dict[str, list[str]] = {"ocean": []}
        self.font = ""
        self.colormap = "ocean"
        self.width = 1920
        self.height = 1080
        self.words = 400
        self.scale = 1.0
        self.mask: MaskImage | None = None

    def load_resources(
        self, fonts: tuple[SystemFont, ...], colormaps: dict[str, list[str]]
    ) -> None:
        for font in fonts:
            self.add_font(font.name, font.path)
        if not self.font:
            self.font = next(
                (
                    entry["path"]
                    for entry in self.fonts
                    if any(
                        name in entry["name"].casefold() for name in CHINESE_FONT_NAMES
                    )
                ),
                "",
            )
        self.colormaps = colormaps
        if self.colormap not in self.colormaps and self.colormaps:
            self.colormap = next(iter(self.colormaps))

    def add_font(self, name: str, path: Path) -> None:
        if not any(entry["path"] == str(path) for entry in self.fonts):
            self.fonts.append(dict(name=name, path=str(path)))

    def set_mask(self, path: Path) -> None:
        self.mask = MaskImage.from_file(path)

    def restore(self, settings: dict) -> None:
        self.width = settings["width"]
        self.height = settings["height"]
        self.words = settings["max_words"]
        self.scale = settings["scale"]
        self.colormap = settings["colormap"]
        path = Path(settings["font_path"])
        if path.is_file():
            self.font = str(path)
            self.add_font(path.stem, path)

    def remembered(self) -> dict:
        return dict(
            width=self.width,
            height=self.height,
            max_words=self.words,
            scale=self.scale,
            colormap=self.colormap,
            font_path=self.font,
        )

    def canvas(self) -> tuple[int, int]:
        return (
            (self.mask.width, self.mask.height)
            if self.mask
            else (self.width, self.height)
        )

    def config(self) -> WordCloudConfig:
        if not self.font:
            raise ValueError("请选择字体。")
        width, height = self.canvas()
        return WordCloudConfig(
            font_path=Path(self.font).resolve(),
            width=width,
            height=height,
            max_words=self.words,
            colormap=self.colormap,
            scale=self.scale,
            background_color=None if self.mask and self.mask.is_text else "white",
            prefer_horizontal=1,
        )
