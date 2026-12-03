"""Cloud parameters and image options shared by the controller and QML."""

from pathlib import Path

from PySide6.QtGui import QImageReader
from wordkeep_backend import SystemFont, WordCloudConfig

CHINESE_FONT_NAMES = (
    "pingfang",
    "noto sans cjk",
    "yahei",
    "hiragino sans gb",
    "微软雅黑",
)


class CloudOptions:
    def __init__(self) -> None:
        self.fonts: list[dict[str, str]] = []
        self.colormaps = ["ocean"]
        self.font = ""
        self.colormap = "ocean"
        self.width = 1920
        self.height = 1080
        self.words = 400
        self.scale = 1.0
        self.mask: Path | None = None
        self.mask_size = (0, 0)

    def load_resources(
        self, fonts: tuple[SystemFont, ...], colormaps: tuple[str, ...]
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
        self.colormaps = list(colormaps)
        if self.colormap not in self.colormaps and self.colormaps:
            self.colormap = self.colormaps[0]

    def add_font(self, name: str, path: Path) -> None:
        if not any(entry["path"] == str(path) for entry in self.fonts):
            self.fonts.append(dict(name=name, path=str(path)))

    def set_mask(self, path: Path) -> None:
        size = QImageReader(str(path)).size()
        if size.isEmpty() or max(size.width(), size.height()) > 65_535:
            raise ValueError(
                "无法读取蒙版尺寸，请选择有效的 PNG、JPEG、BMP 或 WebP 图片。"
            )
        self.mask, self.mask_size = path, (size.width(), size.height())

    def canvas(self) -> tuple[int, int]:
        return self.mask_size if self.mask is not None else (self.width, self.height)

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
            background_color="white",
            prefer_horizontal=1,
        )
