"""JSON-RPC dispatch and wire-data conversion for a sequential Python worker."""

import base64
import inspect
import logging
import math
from collections.abc import Callable, Iterator
from concurrent.futures import CancelledError
from pathlib import Path
from threading import Event

from wordkeep_backend.core import (
    AnalysisConfig,
    AnalysisRunner,
    Post,
    SystemFont,
    TextAnalyzer,
    TextMaskGlyph,
    WordCloudConfig,
    export_glyph_zip,
    generate_text_mask,
    generate_wordcloud,
    list_colormaps,
    list_system_fonts,
)
from wordkeep_backend.core.cloud import colormap_samples
from wordkeep_backend.core.config import _validate_scale
from wordkeep_backend.core.font_catalog import cached_system_fonts
from wordkeep_backend.core.mask_preview import MaskCloudPreview
from wordkeep_backend.core.workspace import WorkspaceStore

logger = logging.getLogger(__name__)


class RpcError(Exception):
    def __init__(self, code: int, message: str, data: object = None) -> None:
        super().__init__(message)
        self.code = code
        self.data = data


def error_response(
    request_id: object, code: int, message: str, data: object = None
) -> dict[str, object]:
    error: dict[str, object] = {"code": code, "message": message}
    if data is not None:
        error["data"] = data
    return {"jsonrpc": "2.0", "id": request_id, "error": error}


def _object(value: object, name: str) -> dict[str, object]:
    if not isinstance(value, dict) or any(not isinstance(key, str) for key in value):
        raise ValueError(f"{name} must be an object with string keys")
    return value


def _valid_id(value: object) -> bool:
    return (
        value is None
        or type(value) in (str, int)
        or (type(value) is float and math.isfinite(value))
    )


class RpcDispatcher:
    """Manage one analyzer and dispatch application RPC methods."""

    def __init__(
        self, workspace: WorkspaceStore | None = None, *, profile: Path | None = None
    ) -> None:
        self._resource_root: Path | None = None
        self._config: AnalysisConfig | None = None
        self._runner = AnalysisRunner()
        self._cancelled = Event()
        self._analyzer: TextAnalyzer | None = None
        self.analysis_progress: tuple[int, int] | None = None
        self._workspace = workspace
        self._profile = profile
        self._mask_preview = MaskCloudPreview()
        self._system_fonts: tuple[SystemFont, ...] | None = None
        self._methods: dict[str, Callable[..., object]] = {
            "initialize": self._initialize,
            "analysis.analyze": self._analyze,
            "wordcloud.generate": self._generate,
            "wordcloud.text_mask": self._text_mask,
            "wordcloud.export_glyph_zip": self._export_glyph_zip,
            "wordcloud.mask_preview": self._preview_mask,
            "workspace.read": self._read_workspace,
            "workspace.save": self._save_workspace,
            "fonts.list": self._fonts,
            "colormaps.list": self._colormaps,
            "colormaps.samples": self._colormap_samples,
        }

    def stop_analysis(self) -> None:
        self._cancelled.set()

    def close(self) -> None:
        self._runner.clear_cache()

    def _analysis_progress(self, completed: int, total: int) -> None:
        self.analysis_progress = (completed, total)

    def handle(
        self, message: object
    ) -> dict[str, object] | list[dict[str, object]] | None:
        if isinstance(message, list):
            if not message:
                return error_response(None, -32600, "Invalid Request")
            replies = [
                reply for item in message if (reply := self._request(item)) is not None
            ]
            return replies or None
        return self._request(message)

    def _request(self, request: object) -> dict[str, object] | None:
        if (
            not isinstance(request, dict)
            or request.get("jsonrpc") != "2.0"
            or not isinstance(request.get("method"), str)
            or not _valid_id(request.get("id"))
            or not isinstance(request.get("params", {}), (dict, list))
        ):
            return error_response(None, -32600, "Invalid Request")
        request_id = request.get("id")
        method = request["method"]
        params = request.get("params", {})
        try:
            handler = self._methods.get(method)
            if handler is None:
                raise RpcError(-32601, "Method not found")
            try:
                signature = inspect.signature(handler)
                arguments = (
                    signature.bind(**params)
                    if isinstance(params, dict)
                    else signature.bind(*params)
                )
            except TypeError as error:
                raise RpcError(-32602, "Invalid params", str(error)) from error
            result = handler(*arguments.args, **arguments.kwargs)
            response = {"jsonrpc": "2.0", "id": request_id, "result": result}
        except RpcError as error:
            response = error_response(request_id, error.code, str(error), error.data)
        except CancelledError:
            response = error_response(request_id, -32000, "Operation cancelled")
        except (ValueError, OverflowError) as error:
            response = error_response(request_id, -32602, "Invalid params", str(error))
        except (OSError, RuntimeError) as error:
            logger.warning("%s failed: %s", method, error)
            response = error_response(
                request_id,
                -32000,
                "Operation failed",
                {"type": type(error).__name__, "message": str(error)},
            )
        except Exception:
            logger.exception("Unexpected failure in %s", method)
            response = error_response(request_id, -32603, "Internal error")
        # An explicit null ID is a request; an absent ID is a notification.
        return response if "id" in request else None

    def _initialize(self, resource_root: object, analysis: object) -> dict[str, object]:
        if not isinstance(resource_root, str) or not resource_root.strip():
            raise ValueError("resource_root must be an absolute path string")
        root = Path(resource_root).expanduser()
        if not root.is_absolute():
            raise ValueError("resource_root must be an absolute path string")
        root = root.resolve()
        config = AnalysisConfig.from_mapping(
            _object(analysis, "analysis"), base_dir=root
        )
        if self._analyzer is not None:
            if root != self._resource_root or config != self._config:
                raise RpcError(
                    -32002,
                    "Already initialized; restart the worker to change configuration",
                )
        else:
            self._analyzer = self._runner.prepare(config, self._cancelled)
            self._config = config
            self._resource_root = root
        return {"initialized": True}

    def _analyze(self, posts: object) -> dict[str, object]:
        if self._analyzer is None:
            raise RpcError(-32001, "Backend is not initialized")
        if not isinstance(posts, list):
            raise ValueError("posts must be an array")
        parsed = []
        for index, item in enumerate(posts):
            post = _object(item, f"posts[{index}]")
            if post.keys() != {"id", "text"}:
                raise ValueError(f"posts[{index}] must contain only id and text")
            post_id, text = post["id"], post["text"]
            if not isinstance(post_id, str) or not isinstance(text, str):
                raise ValueError(f"posts[{index}].id and text must be strings")
            parsed.append(Post(post_id, text))
        try:
            result = self._analyzer.analyze(parsed, on_progress=self._analysis_progress)
        finally:
            self.analysis_progress = None
        return {
            "frequencies": result.frequencies,
            "terms": [
                {
                    "text": term.text,
                    "occurrences": term.occurrences,
                    "document_count": term.document_count,
                    "sources": sorted(term.sources),
                    "examples": list(term.examples),
                    **(
                        {"example_post_ids": list(term.example_post_ids)}
                        if term.example_post_ids
                        else {}
                    ),
                }
                for term in result.terms
            ],
            "post_count": result.post_count,
            "sentence_count": result.sentence_count,
        }

    def _generate(
        self, frequencies: object, config: object, mask_base64: object = None
    ) -> dict[str, object]:
        if self._resource_root is None:
            raise RpcError(-32001, "Backend is not initialized")
        counts = {}
        for word, count in _object(frequencies, "frequencies").items():
            if type(count) is not int:
                raise ValueError(f"frequency for {word!r} must be a positive integer")
            counts[word] = count
        settings = WordCloudConfig.from_mapping(
            _object(config, "config"), base_dir=self._resource_root
        )
        mask = None
        if mask_base64 is not None:
            if not isinstance(mask_base64, str):
                raise ValueError("mask_base64 must be a base64 string or null")
            try:
                mask = base64.b64decode(mask_base64, validate=True)
            except ValueError as error:
                raise ValueError("mask_base64 must contain valid base64") from error
        result = generate_wordcloud(counts, settings, mask=mask)
        return {
            "png_base64": base64.b64encode(result.png).decode("ascii"),
            "width": result.width,
            "height": result.height,
            "rendered_words": list(result.rendered_words),
        }

    def _text_mask(
        self,
        text: object,
        font_path: object,
        width: object,
        height: object,
        font_size: object = None,
        bold: bool = False,
        italic: bool = False,
    ) -> dict[str, object]:
        if not isinstance(text, str) or not isinstance(font_path, str):
            raise ValueError("蒙版文字和字体路径必须是字符串。")
        if type(width) is not int or type(height) is not int:
            raise ValueError("蒙版宽高必须是整数。")
        if font_size is not None and type(font_size) is not int:
            raise ValueError("字号必须是整数。")
        mask = generate_text_mask(
            text,
            Path(font_path),
            width,
            height,
            font_size=font_size,
            bold=bold,
            italic=italic,
        )
        return {
            "png_base64": base64.b64encode(mask.png).decode("ascii"),
            "width": mask.width,
            "height": mask.height,
            "font_size": mask.font_size,
            "max_font_size": mask.max_font_size,
            "glyphs": [
                {
                    "text": glyph.text,
                    "x": glyph.x,
                    "y": glyph.y,
                    "png_base64": base64.b64encode(glyph.png).decode("ascii"),
                }
                for glyph in mask.glyphs
            ],
        }

    def _export_glyph_zip(
        self, png_base64: object, glyphs: object, scale: object
    ) -> str:
        if not isinstance(png_base64, str) or not isinstance(glyphs, list):
            raise ValueError("词云图片或字形列表无效。")
        parts = []
        for item in glyphs:
            fields = _object(item, "glyph")
            text, x, y, png = (
                fields.get(key) for key in ("text", "x", "y", "png_base64")
            )
            if not (
                isinstance(text, str)
                and len(text) == 1
                and text.isprintable()
                and type(x) is int
                and type(y) is int
                and x >= 0
                and y >= 0
                and isinstance(png, str)
            ):
                raise ValueError("文字蒙版的字形数据无效。")
            parts.append(
                TextMaskGlyph(text, x, y, base64.b64decode(png, validate=True))
            )
        archive = export_glyph_zip(
            base64.b64decode(png_base64, validate=True), parts, _validate_scale(scale)
        )
        return base64.b64encode(archive).decode("ascii")

    def _read_workspace(self) -> dict[str, object]:
        return self._workspace.read() if self._workspace is not None else {}

    def _save_workspace(self, changes: object) -> None:
        if self._workspace is None:
            raise ValueError("当前传输未配置工作区目录。")
        self._workspace.save(_object(changes, "workspace"))

    def _read_system_fonts(self) -> tuple[SystemFont, ...]:
        return (
            cached_system_fonts(self._profile, list_system_fonts)
            if self._profile is not None
            else list_system_fonts()
        )

    def _fonts(self) -> list[dict[str, str]]:
        self._system_fonts = self._read_system_fonts()
        return [
            {"name": font.name, "path": str(font.path)} for font in self._system_fonts
        ]

    def _preview_mask(
        self, mask_base64: object, font_path: object, colormap: object
    ) -> str | None:
        if not (
            isinstance(mask_base64, str)
            and isinstance(font_path, str)
            and isinstance(colormap, str)
        ):
            raise ValueError("蒙版、字体和配色必须是字符串。")

        def fonts() -> Iterator[SystemFont]:
            if self._system_fonts is None:
                self._system_fonts = self._read_system_fonts()
            yield from self._system_fonts

        png = self._mask_preview.render(
            mask_base64,
            lambda: base64.b64decode(mask_base64, validate=True),
            Path(font_path) if font_path else None,
            fonts(),
            colormap,
        )
        return base64.b64encode(png).decode("ascii") if png is not None else None

    def _colormaps(self) -> list[str]:
        return list(list_colormaps())

    def _colormap_samples(self) -> dict[str, list[str]]:
        return colormap_samples(list_colormaps())
