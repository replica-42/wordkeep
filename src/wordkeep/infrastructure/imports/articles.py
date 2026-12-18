"""按来源扫描文章，在内存中读取压缩包和不同格式的正文。"""

import re
import stat
from collections import Counter
from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import CancelledError
from contextlib import ExitStack
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path, PurePosixPath
from threading import Event
from uuid import uuid4
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile, ZipInfo

from wordkeep.domain.articles import (
    MAX_FILES,
    MAX_TEXT,
    Article,
    ArticleIndex,
    Batch,
    Candidate,
    ImportKind,
    normalize,
)
from wordkeep.engines.analysis import Post

FORMATS = {".txt", ".md", ".doc", ".docx"}
MAX_BYTES = 16 * 1024 * 1024
MAX_BATCH = 128 * 1024 * 1024


def _markdown(text: str) -> str:
    """保留段落和表格的可见文本，跳过元数据、图片、代码与裸链接。"""
    from markdown_it import MarkdownIt

    text = re.sub(
        r"\A---[ \t]*\n.*?\n(?:---|\.\.\.)[ \t]*(?:\n|$)", "", text, count=1, flags=re.S
    )
    paragraphs = []
    for token in MarkdownIt().enable("table").parse(text):
        if token.type != "inline":
            continue
        parts = []
        autolink = False
        for child in token.children or ():
            if child.type == "link_open":
                autolink = child.markup == "autolink"
            elif child.type == "link_close":
                autolink = False
            elif child.type == "text" and not autolink:
                parts.append(child.content)
            elif child.type in ("softbreak", "hardbreak"):
                parts.append("\n")
            elif child.type in ("code_inline", "image"):
                parts.append(" ")
        paragraphs.append("".join(parts))
    return "\n".join(paragraphs)


def _read_member(archive: ZipFile, info: ZipInfo) -> bytes:
    if info.flag_bits & 1:
        raise ValueError("文件已加密")
    if info.file_size > MAX_BYTES:
        raise ValueError("展开后超过 16 MiB")
    with archive.open(info) as stream:
        return stream.read(MAX_BYTES + 1)


def _docx(data: bytes) -> str:
    if data.startswith(b"\xd0\xcf\x11\xe0"):
        if "EncryptedPackage".encode("utf-16-le") in data:
            raise ValueError("文档已加密")
        raise ValueError("请检查 Word 文件格式")
    with ZipFile(BytesIO(data)) as doc:
        xml = _read_member(doc, doc.getinfo("word/document.xml"))
    # 只按正文节点顺序取文本，包含表格单元格，跳过删除记录和嵌入对象。
    root = ElementTree.fromstring(xml)
    body = root.find("{*}body")
    if body is None:
        raise ValueError("缺少 Word 正文")
    ns = body.tag.removesuffix("body")
    out = []

    def collect(node: ElementTree.Element) -> None:
        if node.tag in {
            ns + "del",
            ns + "drawing",
            ns + "pict",
            ns + "object",
            ns + "moveFrom",
        }:
            return
        if node.tag == ns + "t":
            out.append(node.text or "")
        elif node.tag in {ns + "br", ns + "cr"}:
            out.append("\n")
        elif node.tag == ns + "tab":
            out.append("\t")
        for child in node:
            collect(child)
        if node.tag == ns + "p":
            out.append("\n")

    collect(body)
    return "".join(out).removesuffix("\n")


def extract(suffix: str, data: bytes) -> str:
    """根据后缀提取单篇可见正文，统一换行并校验单篇容量。"""
    if len(data) > MAX_BYTES:
        raise ValueError("文件超过 16 MiB")
    if suffix in (".md", ".txt"):
        try:
            text = data.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
        except UnicodeError as exc:
            raise ValueError("请使用 UTF-8 编码") from exc
        if suffix == ".md":
            text = _markdown(text)
    elif suffix == ".docx":
        text = _docx(data)
    elif suffix == ".doc":
        from legacy_doc import LegacyDocError, extract_text  # type: ignore[import-untyped]

        try:
            text = extract_text(data).text
        except LegacyDocError as exc:
            if "encrypted" in str(exc).lower():
                raise ValueError("文档已加密") from exc
            raise ValueError("无法读取，请使用 Word 97–2003 文档") from exc
    else:
        raise ValueError("格式不支持")
    return normalize(text)


@dataclass(frozen=True, slots=True)
class _File:
    path: Path
    location: str
    info: ZipInfo | None = None
    error: str = ""

    @property
    def name(self) -> str:
        return PurePosixPath(self.info.filename).name if self.info else self.path.name


def _reason(path: PurePosixPath) -> str:
    if any(part.startswith((".", "~$")) or part == "__MACOSX" for part in path.parts):
        return "隐藏或临时文件"
    if path.suffix.lower() == ".zip":
        return "内嵌 ZIP"
    return "" if path.suffix.lower() in FORMATS else "其他格式"


def _scan(path: Path, skipped: Counter[str], cancel: Event) -> Iterator[_File]:
    if path.is_symlink():
        skipped["符号链接"] += 1
    elif path.is_dir():
        errors: list[OSError] = []
        for folder, dirs, files in path.walk(on_error=errors.append):
            if cancel.is_set():
                raise CancelledError
            visible = sorted(
                d for d in dirs if not d.startswith(".") and d != "__MACOSX"
            )
            skipped["隐藏目录"] += len(dirs) - len(visible)
            dirs[:] = visible
            for name in sorted(files):
                if cancel.is_set():
                    raise CancelledError
                item = folder / name
                if item.is_symlink() or not item.is_file():
                    skipped["链接或特殊文件"] += 1
                elif reason := _reason(PurePosixPath(name)):
                    skipped[reason] += 1
                else:
                    yield _File(item, folder.relative_to(path.parent).as_posix())
        for error in errors:
            yield _File(Path(error.filename or path), str(path), error="无法读取目录")
    elif path.suffix.lower() == ".zip":
        try:
            with ZipFile(path) as archive:
                for info in sorted(archive.infolist(), key=lambda i: i.filename):
                    if cancel.is_set():
                        raise CancelledError
                    if info.is_dir():
                        continue
                    member = PurePosixPath(info.filename)
                    if stat.S_ISLNK(info.external_attr >> 16):
                        skipped["符号链接"] += 1
                    elif reason := _reason(member):
                        skipped[reason] += 1
                    else:
                        yield _File(
                            path, str(PurePosixPath(path.name) / member.parent), info
                        )
        except OSError, BadZipFile, ValueError:
            yield _File(path, str(path.parent), error="无法读取 ZIP")
    else:
        yield _File(path, str(path.parent))


def read_articles(
    paths: Sequence[Path],
    current: tuple[Article, ...],
    cancel: Event,
    progress: Callable[[int, int], None],
) -> Batch:
    """递归扫描文件，返回供确认的清单，取消或超限时放弃整次扫描。"""
    skipped: Counter[str] = Counter()
    files: list[_File] = []
    for path in paths:
        if cancel.is_set():
            raise CancelledError
        for entry in _scan(path, skipped, cancel):
            if len(files) >= MAX_FILES:
                raise ValueError("每次最多读取 2,000 个文件，请分批导入。")
            files.append(entry)
    index = ArticleIndex(current)
    seen = set()
    rows = []
    size = chars = 0
    with ExitStack() as opened:
        archive = None
        for i, entry in enumerate(files, 1):
            if cancel.is_set():
                raise CancelledError
            if i == 1 or i == len(files) or i % max(1, len(files) // 100) == 0:
                progress(i, len(files))
                if cancel.is_set():
                    raise CancelledError
            path, info = entry.path, entry.info
            key = (path, info.filename if info else "")
            try:
                if entry.error:
                    raise ValueError(entry.error)
                if key in seen:
                    raise ValueError("本批次已包含")
                if info:
                    if not archive or archive.filename != str(path):
                        opened.close()
                        archive = opened.enter_context(ZipFile(path))
                    data = _read_member(archive, info)
                else:
                    with path.open("rb") as stream:
                        data = stream.read(MAX_BYTES + 1)
                size += len(data)
                body = extract(Path(entry.name).suffix.lower(), data)
                chars += len(body)
                article = Article(
                    Post(uuid4().hex, body), entry.name, entry.location, key
                )
                rows.append(index.classify(article))
                seen.add(key)
            except ValueError as error:
                rows.append(
                    Candidate(
                        entry.name, entry.location, None, ImportKind.ERROR, str(error)
                    )
                )
            except OSError:
                rows.append(
                    Candidate(
                        entry.name,
                        entry.location,
                        None,
                        ImportKind.ERROR,
                        "文件无法读取",
                    )
                )
            except Exception:
                # 单份文档损坏时保留清单中的其他可用文章。
                rows.append(
                    Candidate(
                        entry.name,
                        entry.location,
                        None,
                        ImportKind.ERROR,
                        "文档损坏或格式不符",
                    )
                )
            if size > MAX_BATCH or chars > MAX_TEXT:
                raise ValueError("本次读取超过 128 MiB 或 800 万字，请分批导入。")
    if cancel.is_set():
        raise CancelledError
    return Batch(tuple(rows), {k: v for k, v in skipped.items() if v})
