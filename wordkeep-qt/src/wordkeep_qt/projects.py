"""Self-contained Wordkeep documents. Only named data entries are read from the ZIP."""

import json
from copy import copy
from dataclasses import asdict, dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import TYPE_CHECKING
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile

from PySide6.QtGui import QImageReader
from wordkeep_backend import (
    AnalysisResult,
    Term,
    TextMaskGlyph,
    WordCloudResult,
    load_word_list,
)
from wordkeep_backend.core.cloud import Placement
from wordkeep_backend.core.workspace import WorkspaceStore

from .analysis import AnalysisInputs
from .annual import Summary
from .cloud import MaskImage
from .posts import read_posts
from .settings import MAX_SAFE_INTEGER, WORD_LISTS
from .timeline import Timeline

if TYPE_CHECKING:
    from .studio import CloudStudio


@dataclass
class Project:
    timeline: Timeline
    review_year: int
    workspace: dict
    result: AnalysisResult
    mask: MaskImage | None
    output: WordCloudResult | None

    @classmethod
    def capture(
        cls,
        timeline: Timeline,
        review_year: int,
        result: AnalysisResult,
        studio: CloudStudio,
    ) -> Project:
        """Freeze the settings that match this analysis before the background save."""
        return cls(
            copy(timeline),
            review_year,
            studio.project_settings(),
            result,
            studio.options.mask,
            studio.output if studio.export_png else None,
        )

    def save(self, path: Path, inputs: AnalysisInputs) -> None:
        timeline = self.timeline
        meta: dict = dict(
            version=1,
            batch=inputs.config.batch_size,
            minimum=inputs.config.min_occurrences,
            selection=timeline.selection.key if timeline.selection else "",
            workspace=dict(
                self.workspace,
                review_year=f"{self.review_year:04d}",
                analysis_range={"from": timeline.start, "to": timeline.end},
            ),
            sentences=self.result.sentence_count,
            terms=[
                dict(
                    text=t.text,
                    occurrences=t.occurrences,
                    documents=t.document_count,
                    sources=sorted(t.sources),
                    examples=t.examples,
                    example_ids=t.example_post_ids,
                    ids=sorted(t.post_ids),
                )
                for t in self.result.terms
            ],
        )
        with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            pending = Path(stream.name)
        try:
            with ZipFile(pending, "w", compression=ZIP_DEFLATED) as z:
                with z.open("posts.jsonl", "w") as f:
                    for post in timeline.posts:
                        row = dict(
                            id=post.post.id,
                            text=post.post.text,
                            created_at=post.created_at,
                        )
                        f.write((json.dumps(row, ensure_ascii=False) + "\n").encode())
                z.writestr(
                    "dictionary.txt",
                    "".join(w + "\n" for w in sorted(inputs.dictionary)),
                )
                z.writestr(
                    "stopwords.txt", "".join(w + "\n" for w in sorted(inputs.stopwords))
                )
                if self.mask:
                    z.writestr("mask", self.mask.read_bytes())
                    meta["glyphs"] = []
                    for i, g in enumerate(self.mask.glyphs):
                        meta["glyphs"].append([g.text, g.x, g.y])
                        z.writestr(f"glyphs/{i}.png", g.png)
                if self.output:
                    z.writestr("cloud.png", self.output.png)
                    meta["layout"] = [asdict(p) for p in self.output.layout]
                z.writestr("project.json", json.dumps(meta, ensure_ascii=False))
            pending.replace(path)
        finally:
            pending.unlink(missing_ok=True)

    @classmethod
    def open(cls, path: Path, folder: Path) -> Project:
        try:
            with ZipFile(path) as z:
                return cls._decode(z, folder)
        except (
            BadZipFile,
            KeyError,
            TypeError,
            IndexError,
            ValueError,
            AttributeError,
            RuntimeError,
            OverflowError,
        ) as error:
            raise ValueError(f"作品文件无效或版本不受支持。{error}") from error

    @classmethod
    def _decode(cls, z: ZipFile, folder: Path) -> Project:
        meta = json.loads(z.read("project.json"))
        if meta["version"] != 1:
            raise ValueError("请使用版本 1 的拾言作品。")
        _restore_analysis(z, folder, meta)
        ws = meta["workspace"]
        mask = _restore_mask(z, folder, meta)
        store = WorkspaceStore(folder)
        store.save(ws)
        ws = dict(store.read())
        year = int(str(ws["review_year"]))
        timeline = _restore_timeline(z, folder, ws, year, meta["selection"])
        result = _restore_result(meta, timeline)
        output = _restore_cloud(z, folder, ws["cloud"], mask, meta)
        return cls(timeline, year, ws, result, mask, output)


def _restore_analysis(z: ZipFile, folder: Path, meta: dict) -> None:
    words = folder / "wordlists"
    words.mkdir()
    for key, filename in WORD_LISTS.items():
        target = words / filename
        target.write_bytes(z.read(key + ".txt"))
        load_word_list(target)
    if any(
        type(meta[k]) is not int or not 1 <= meta[k] <= MAX_SAFE_INTEGER
        for k in ("batch", "minimum")
    ):
        raise ValueError("分析参数无效。")
    config = dict(
        analysis=dict(batch_size=meta["batch"], min_occurrences=meta["minimum"])
    )
    (folder / "config.json").write_text(json.dumps(config), encoding="utf-8")


def _restore_mask(z: ZipFile, folder: Path, meta: dict) -> MaskImage | None:
    ws = meta["workspace"]
    mask = None
    if ws.get("mask"):
        raw = z.read("mask")
        source = folder / "mask"
        source.write_bytes(raw)
        reader = QImageReader(str(source))
        reader.setDecideFormatFromContent(True)
        size = reader.size()
        if size.isEmpty() or max(size.width(), size.height()) > 65535:
            raise ValueError("蒙版尺寸无效。")
        if ws["mask"]["kind"] == "file":
            ws["mask"]["path"] = str(source)
            mask = MaskImage("作品蒙版", size.width(), size.height(), source)
        else:
            glyphs = tuple(
                TextMaskGlyph(t, x, y, z.read(f"glyphs/{i}.png"))
                for i, (t, x, y) in enumerate(meta["glyphs"])
            )
            mask = MaskImage("文字蒙版", size.width(), size.height(), raw, glyphs)
    return mask


def _restore_timeline(
    z: ZipFile, folder: Path, ws: dict, year: int, key: str
) -> Timeline:
    data = folder / "posts.jsonl"
    data.write_bytes(z.read("posts.jsonl"))
    timeline = Timeline()
    timeline.load(read_posts(data), ws["analysis_range"])
    if str(year).zfill(4) not in timeline.years or not timeline.visible:
        raise ValueError("作品的博文范围无效。")
    if key:
        kind = "hour" if key.startswith("hour:") else "day" if "-" in key else "month"
        selected_year = int(timeline.start[:4])
        summary = Summary(
            tuple(p for p in timeline.posts if p.day.year == selected_year)
        )
        selection = summary.select_period(
            selected_year, kind, key.removeprefix("hour:")
        )
        if not selection:
            raise ValueError("作品的筛选条件无效。")
        timeline.toggle(selection)

    return timeline


def _restore_result(meta: dict, timeline: Timeline) -> AnalysisResult:
    terms = tuple(
        Term(
            t["text"],
            t["occurrences"],
            t["documents"],
            frozenset(t["sources"]),
            tuple(t["examples"]),
            tuple(t["example_ids"]),
            frozenset(t["ids"]),
        )
        for t in meta["terms"]
    )
    ids = {entry.post.id for entry in timeline.visible}
    if any(
        not isinstance(t.text, str)
        or not t.post_ids.issubset(ids)
        or any(not isinstance(post_id, str) for post_id in t.example_post_ids)
        or not t.text.strip()
        or not isinstance(t.occurrences, int)
        or not isinstance(t.document_count, int)
        or any(not isinstance(example, str) for example in t.examples)
        for t in terms
    ):
        raise ValueError("作品的词频数据无效。")
    return AnalysisResult(terms, len(timeline.visible), meta["sentences"])


def _restore_cloud(
    z: ZipFile, folder: Path, cloud: object, mask: MaskImage | None, meta: dict
) -> WordCloudResult | None:
    output = None
    if "layout" in meta:
        layout = tuple(Placement(**item) for item in meta["layout"])
        if not isinstance(cloud, dict):
            raise ValueError("作品缺少词云设置。")
        width, height = (
            (mask.width, mask.height) if mask else (cloud["width"], cloud["height"])
        )
        if any(
            not isinstance(p.word, str)
            or any(type(n) is not int for n in (p.size, p.row, p.column))
            or not isinstance(p.weight, (int, float))
            or not 0 < p.weight <= 1
            or not 0 < p.size <= max(width, height)
            or not 0 <= p.row < height
            or not 0 <= p.column < width
            or p.rotation not in (None, 2)
            for p in layout
        ):
            raise ValueError("词云布局无效。")
        png = z.read("cloud.png")
        preview = folder / "cloud.png"
        preview.write_bytes(png)
        size = QImageReader(str(preview)).size()
        if (
            size.isEmpty()
            or size.width() != int(width * cloud["scale"])
            or size.height() != int(height * cloud["scale"])
        ):
            raise ValueError("成图尺寸与排版不一致。")
        output = WordCloudResult(
            png, size.width(), size.height(), tuple(p.word for p in layout), layout
        )
    return output
