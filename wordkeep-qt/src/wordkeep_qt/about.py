"""Product information and bundled documentation for source and packaged installs."""

import sys
import tomllib
from html import escape
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from PySide6.QtCore import QSysInfo, qVersion

PROJECT = "https://github.com/replica-42/wordkeep"
LINKS = {
    "project": ("项目主页", "github.com/replica-42/wordkeep", PROJECT),
    "guide": (
        "使用指南",
        "导入、分析与导出",
        f"{PROJECT}/blob/master/docs/usage/Usage.md",
    ),
    "issues": ("问题反馈", "GitHub Issues", f"{PROJECT}/issues"),
    "releases": ("版本发布", "更新记录与安装包", f"{PROJECT}/releases"),
}


def app_version() -> str:
    module = Path(__file__).resolve()
    bundled = module.with_name("version.txt")
    if bundled.is_file():
        return bundled.read_text(encoding="utf-8").strip()
    project = module.parents[2] / "pyproject.toml"
    if project.is_file():
        with project.open("rb") as stream:
            return tomllib.load(stream)["project"]["version"]
    try:
        return version("wordkeep-qt")
    except PackageNotFoundError:
        return "开发版"


def import_prompt() -> dict[str, str]:
    """Preview and copy the same plain-text block published in the usage guide."""
    module = Path(__file__).resolve()
    path = module.with_name("LLM_USAGE.md")
    if not path.is_file():
        path = module.parents[3] / "docs/usage/LLM_USAGE.md"
    guide = path.read_text(encoding="utf-8")
    _, start, rest = guide.partition("```text\n")
    text, end, _ = rest.partition("\n```")
    if not start or not end or not text.strip():
        raise ValueError("整理指令正文缺失")

    paragraphs = []
    for block in escape(text).split("\n\n"):
        # Multi-line sections start with a heading. Standalone paragraphs do not.
        title, newline, body = block.partition("\n")
        if newline:
            block = f"<b>{title}</b>\n{body}"
        paragraphs.append(
            '<p style="line-height:120%; margin:0 0 16px">'
            + block.replace("\n", "<br>")
            + "</p>"
        )
    return dict(text=text, preview="".join(paragraphs))


def license_files(resources: Path) -> dict[str, Path]:
    if getattr(sys, "frozen", False):
        # macOS places licenses alongside the models, Windows alongside the EXE.
        root = (
            resources.parent
            if sys.platform == "darwin"
            else Path(sys.executable).parent
        )
        folder = root / "licenses"
        mit = folder / "Wordkeep-LICENSE.txt"
        qt = folder / "qt"
        icons = folder / "Remix-Icon-NOTICE.txt"
        notices = folder / "THIRD_PARTY_NOTICES.md"
        model = folder / "CC-BY-NC-SA-4.0.txt"
    else:
        packaging = resources.parent / "wordkeep-qt/packaging"
        mit = resources.parent / "LICENSE"
        qt = packaging / "licenses"
        icons = packaging / "Remix-Icon-NOTICE.txt"
        notices = resources / "packaging/THIRD_PARTY_NOTICES.md"
        model = resources / "packaging/licenses/CC-BY-NC-SA-4.0.txt"
    return {
        "拾言 Wordkeep · MIT": mit,
        "第三方组件与模型声明": notices,
        "Qt for Python": qt / "NOTICE.md",
        "Qt · LGPL 3.0": qt / "LGPL-3.0-only.txt",
        "Qt · GPL 3.0": qt / "GPL-3.0-only.txt",
        "HanLP 模型 · CC BY-NC-SA 4.0": model,
        "Remix Icon": icons,
    }


def product_info(resources: Path) -> dict:
    system = {"darwin": "macOS", "win32": "Windows"}.get(sys.platform, "Linux")
    cpu = QSysInfo.currentCpuArchitecture()
    files = license_files(resources)
    return dict(
        version=app_version(),
        platform=f"{system} ({cpu})",
        qt=qVersion(),
        links=[
            dict(key=key, label=label, title=title, url=url)
            for key, (label, title, url) in LINKS.items()
        ],
        licenses=list(files),
        markdown=[name for name, path in files.items() if path.suffix == ".md"],
    )
