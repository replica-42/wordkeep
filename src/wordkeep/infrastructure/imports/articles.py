"""按来源扫描文章，在内存中读取压缩包和不同格式的正文。"""

import re
import stat
from collections import Counter
from collections.abc import Iterator, Sequence
from concurrent.futures import CancelledError
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path, PurePosixPath
from threading import Event
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile, ZipInfo

from wordkeep.infrastructure.imports.dates import SourceTime, filename_time, parse_time

FORMATS = {".txt", ".md", ".doc", ".docx"}
MAX_BYTES = 16 * 1024 * 1024

_FRONT_MATTER = re.compile(
    r"\A---[ \t]*\n(.*?)^(?:---|\.\.\.)[ \t]*(?:\n|\Z)", re.MULTILINE | re.DOTALL
)


def _markdown_time(header: str) -> SourceTime | None:
    """仅采用顶层 date，保留 YAML 标量的原文精度和时区。"""
    # 无日期的旧文档头可能包含自由文本，沿用跳过整段元数据的读取方式。
    if not re.search(r"\bdate\b", header):
        return None
    import yaml  # type: ignore[import-untyped]

    try:
        root = yaml.compose(header, Loader=yaml.BaseLoader)
    except yaml.YAMLError as error:
        raise ValueError("Markdown 头部格式无效，请检查 YAML 元数据。") from error
    if not isinstance(root, yaml.MappingNode):
        return None
    values = [
        value
        for key, value in root.value
        if isinstance(key, yaml.ScalarNode) and key.value == "date"
    ]
    if not values:
        return None
    if len(values) > 1:
        raise ValueError("Markdown 头部有多个 date，请只保留一个。")
    try:
        return parse_time(values[0].value)
    except ValueError as error:
        raise ValueError(
            "Markdown 头部的 date 无效，请使用 YYYY-MM-DD 或 ISO 日期时间。"
        ) from error


def _markdown(text: str) -> str:
    """保留段落和表格的可见文本，跳过图片、代码与裸链接。"""
    from markdown_it import MarkdownIt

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
    """检查 ZIP 成员的加密标记与展开大小，按字节上限多读一字节。"""
    if info.flag_bits & 1:
        raise ValueError("文件已加密")
    if info.file_size > MAX_BYTES:
        raise ValueError("展开后超过 16 MiB")
    with archive.open(info) as stream:
        return stream.read(MAX_BYTES + 1)


def _docx(data: bytes) -> str:
    """从 Word 主文档提取段落正文，识别加密文档和格式错误。"""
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
        """按文档顺序保留文本、段落和制表符，跳过删除的内容与嵌入对象。"""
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
    """根据后缀提取可见正文，排除 Markdown 文档头。"""
    return _extract_fields(suffix, data)[0]


def _extract_fields(suffix: str, data: bytes) -> tuple[str, SourceTime | None]:
    """一次解码取得正文及文档内明确标注的日期。"""
    stamp = None
    if len(data) > MAX_BYTES:
        raise ValueError("文件超过 16 MiB")
    if suffix in (".md", ".txt"):
        try:
            text = data.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
        except UnicodeError as exc:
            raise ValueError("请使用 UTF-8 编码") from exc
        if suffix == ".md":
            if header := _FRONT_MATTER.match(text):
                stamp = _markdown_time(header[1])
                text = text[header.end() :]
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
    return text, stamp


@dataclass(frozen=True, slots=True)
class DocumentFile:
    """待提取的普通文件或 ZIP 成员，目录扫描错误保留在 error 字段。"""

    path: Path
    location: str
    info: ZipInfo | None = None
    error: str = ""

    @property
    def source(self) -> tuple[Path, str]:
        """用实际路径和 ZIP 成员名标识来源，保留原路径供界面展示。"""
        return self.path.resolve(), self.info.filename if self.info else ""

    @property
    def name(self) -> str:
        """返回展示用的文件名。"""
        return PurePosixPath(self.info.filename).name if self.info else self.path.name


def _reason(path: PurePosixPath) -> str:
    """返回跳过候选文件的原因，可读取的文档返回空字符串。"""
    if any(part.startswith((".", "~$")) or part == "__MACOSX" for part in path.parts):
        return "隐藏或临时文件"
    if path.suffix.lower() == ".zip":
        return "内嵌 ZIP"
    return "" if path.suffix.lower() in FORMATS else "其他格式"


def _scan(path: Path, skipped: Counter[str], cancel: Event) -> Iterator[DocumentFile]:
    """按来源遍历文件、目录或 ZIP，累计跳过原因并响应取消请求。"""
    if path.is_symlink():
        skipped["符号链接"] += 1
    elif path.is_dir():
        errors: list[OSError] = []
        for folder, dirs, files in path.walk(on_error=errors.append):
            if cancel.is_set():
                raise CancelledError
            visible = sorted(
                d
                for d in dirs
                if not d.startswith(".")
                and d != "__MACOSX"
                and not (folder / d).is_junction()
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
                    yield DocumentFile(item, folder.relative_to(path.parent).as_posix())
        for error in errors:
            yield DocumentFile(
                Path(error.filename or path), str(path), error="无法读取目录"
            )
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
                        yield DocumentFile(
                            path, str(PurePosixPath(path.name) / member.parent), info
                        )
        except OSError, BadZipFile, ValueError:
            yield DocumentFile(path, str(path.parent), error="无法读取 ZIP")
    else:
        yield DocumentFile(path, str(path.parent))


def scan_files(
    paths: Sequence[Path], cancel: Event
) -> tuple[list[DocumentFile], dict[str, int]]:
    """按路径顺序扫描文件，返回待提取项及非零的跳过原因统计。"""
    skipped: Counter[str] = Counter()
    files: list[DocumentFile] = []
    for path in paths:
        if cancel.is_set():
            raise CancelledError
        files.extend(_scan(path, skipped, cancel))
    return files, {k: v for k, v in skipped.items() if v}


class DocumentReader:
    """在一次扫描中复用当前 ZIP 句柄，累计已读取的字节数。"""

    def __init__(self) -> None:
        """从第一个 ZIP 成员开始打开压缩包。"""
        self._archive: ZipFile | None = None
        self.bytes_read = 0

    def close(self) -> None:
        """释放当前压缩包，可用 contextlib.closing 在离开批次时调用。"""
        if self._archive is not None:
            self._archive.close()
            self._archive = None

    def read(self, entry: DocumentFile) -> str:
        """只读取单篇正文。需要同时导入日期时调用 read_fields。"""
        return self.read_fields(entry)[0]

    def read_fields(self, entry: DocumentFile) -> tuple[str, SourceTime | None]:
        """优先读取 Markdown 日期，其余文章按文件名或 ZIP 成员的文件名取日期。"""
        if entry.error:
            raise ValueError(entry.error)
        try:
            if entry.info is None:
                with entry.path.open("rb") as stream:
                    data = stream.read(MAX_BYTES + 1)
            else:
                if self._archive is None or self._archive.filename != str(entry.path):
                    self.close()
                    self._archive = ZipFile(entry.path)
                data = _read_member(self._archive, entry.info)
            self.bytes_read += len(data)
            text, stamp = _extract_fields(Path(entry.name).suffix.lower(), data)
            return text, stamp or filename_time(entry.name)
        except ValueError:
            raise
        except OSError as error:
            raise ValueError("文件无法读取") from error
        except Exception as error:
            # 文档解析库可能针对损坏的文件抛出不同类型的异常。
            raise ValueError("文档损坏或格式不符") from error
