"""Read plain articles locally. File names and archive paths stay in the Qt client."""

import re
import stat
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import CancelledError
from contextlib import ExitStack
from dataclasses import dataclass, replace
from io import BytesIO
from pathlib import Path, PurePosixPath
from threading import Event
from uuid import uuid4
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile, ZipInfo

from wordkeep_backend import Post

FORMATS = {".txt", ".md", ".doc", ".docx"}
MAX_FILES = 2_000
MAX_BYTES = 16 * 1024 * 1024
MAX_BATCH = 128 * 1024 * 1024
MAX_TEXT = 8_000_000
MAX_ARTICLE = 1_000_000


@dataclass(frozen=True, slots=True)
class Article:
    post: Post
    title: str
    location: str
    source: tuple[Path, str] | None = None
    custom_title: str = ""

    @property
    def label(self) -> str:
        return f"{self.location} / {self.title}" if self.source else self.title


@dataclass(frozen=True, slots=True)
class Candidate:
    title: str
    location: str
    article: Article | None
    note: str = ""
    update: bool = False


@dataclass(frozen=True, slots=True)
class Batch:
    rows: tuple[Candidate, ...]
    skipped: dict[str, int]

    def merge(
        self, current: tuple[Article, ...], selected: set[int]
    ) -> tuple[Article, ...]:
        changes = (
            row.article
            for i, row in enumerate(self.rows)
            if i in selected and row.article
        )
        return merge_articles(current, changes)


def merge_articles(
    current: tuple[Article, ...], changes: Iterable[Article]
) -> tuple[Article, ...]:
    """Replacing an existing ID keeps its position. New IDs go at the end."""
    items = {item.post.id: item for item in current}
    items.update((item.post.id, item) for item in changes)
    result = tuple(items.values())
    if len(result) > MAX_FILES or sum(len(a.post.text) for a in result) > MAX_TEXT:
        raise ValueError("工作区最多容纳 2,000 篇、共 800 万字，请减少选择。")
    return result


def normalize(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if not text.strip():
        raise ValueError("正文为空")
    if "\x00" in text:
        raise ValueError("正文包含二进制数据")
    if len(text) > MAX_ARTICLE:
        raise ValueError("单篇正文超过 100 万字")
    return text


def pasted(title: str, text: str, original: Article | None = None) -> Article:
    text = normalize(text)
    title = title.strip()
    name = title or text.lstrip().split("\n", 1)[0][:80].strip()
    key = original.post.id if original else uuid4().hex
    return Article(Post(key, text), name, "粘贴的文章", custom_title=title)


def _markdown(text: str) -> str:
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
    # Read only the document body, in XML order (including table cells).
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
        from legacy_doc import LegacyDocError, extract_text

        try:
            text = extract_text(data).text
        except LegacyDocError as exc:
            if "encrypted" in str(exc).lower():
                raise ValueError("文档已加密") from exc
            raise ValueError("无法读取，请使用 Word 97–2003 文档") from exc
    else:
        raise ValueError("格式不支持")
    return normalize(text)


def _classify(
    article: Article,
    by_source: dict[tuple[Path, str], Article],
    by_text: dict[str, Article],
) -> Candidate:
    assert article.source is not None
    note = ""
    update = False
    original = by_source.get(article.source)
    if original:
        if original.post.text == article.post.text:
            return Candidate(article.title, article.location, None, "已加入")
        note, update = "内容已修改 · 更新原文", True
        article = replace(article, post=Post(original.post.id, article.post.text))
    elif match := by_text.get(article.post.text):
        note = f"与「{match.title}」重复"
    by_text.setdefault(article.post.text, article)
    return Candidate(article.title, article.location, article, note, update)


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


def _scan(path: Path, skipped: Counter, cancel: Event) -> Iterator[_File]:
    if path.is_symlink():
        skipped["符号链接"] += 1
    elif path.is_dir():
        errors = []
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
    paths: list[Path],
    current: tuple[Article, ...],
    cancel: Event,
    progress: Callable[[int, int], None],
) -> Batch:
    skipped: Counter[str] = Counter()
    files = []
    for path in paths:
        if cancel.is_set():
            raise CancelledError
        for entry in _scan(path, skipped, cancel):
            if len(files) >= MAX_FILES:
                raise ValueError("每次最多读取 2,000 个文件，请分批导入。")
            files.append(entry)
    by_source = {a.source: a for a in current if a.source}
    by_text = {a.post.text: a for a in current}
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
                rows.append(_classify(article, by_source, by_text))
                seen.add(key)
            except ValueError as error:
                rows.append(Candidate(entry.name, entry.location, None, str(error)))
            except OSError:
                rows.append(Candidate(entry.name, entry.location, None, "文件无法读取"))
            except Exception:
                # A damaged document must not discard other members of the batch.
                rows.append(
                    Candidate(entry.name, entry.location, None, "文档损坏或格式不符")
                )
            if size > MAX_BATCH or chars > MAX_TEXT:
                raise ValueError("本次读取超过 128 MiB 或 800 万字，请分批导入。")
    return Batch(tuple(rows), {k: v for k, v in skipped.items() if v})
