"""读取版本、整理指令和本地许可。"""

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
    """读取安装包版本或项目版本。"""
    module = Path(__file__).resolve()
    bundled = module.with_name("version.txt")
    if bundled.is_file():
        return bundled.read_text(encoding="utf-8").strip()
    project = module.parents[4] / "pyproject.toml"
    if project.is_file():
        with project.open("rb") as stream:
            return str(tomllib.load(stream)["project"]["version"])
    try:
        return version("wordkeep")
    except PackageNotFoundError:
        return "开发版"


def import_prompt() -> dict[str, str]:
    """从使用指南中读取同一份指令供预览和复制。"""
    module = Path(__file__).resolve()
    path = module.with_name("LLM_USAGE.md")
    if not path.is_file():
        path = module.parents[4] / "docs/usage/LLM_USAGE.md"
    guide = path.read_text(encoding="utf-8")
    _, start, rest = guide.partition("```text\n")
    text, end, _ = rest.partition("\n```")
    if not start or not end or not text.strip():
        raise ValueError("整理指令正文缺失")

    paragraphs = []
    for block in escape(text).split("\n\n"):
        # 多行段落的第一行是小标题。
        title, newline, body = block.partition("\n")
        if newline:
            block = f"<b>{title}</b>\n{body}"
        paragraphs.append(
            '<p style="line-height:120%; margin:0 0 16px">'
            + block.replace("\n", "<br>")
            + "</p>"
        )
    return dict(text=text, preview="".join(paragraphs))


def license_files() -> dict[str, Path]:
    """返回关于页可查看的许可名称与本地路径。"""
    if getattr(sys, "frozen", False):
        # macOS 将许可放在应用资源目录，Windows 放在程序旁。
        root = Path(sys.executable).resolve().parent
        if sys.platform == "darwin":
            root = root.parent / "Resources"
        folder = root / "licenses"
        mit = folder / "Wordkeep-LICENSE.txt"
    else:
        resources = Path(__file__).resolve().parents[4] / "resources"
        folder = resources / "licenses"
        mit = resources.parent / "LICENSE"
    qt = folder / "qt"
    icons = folder / "Remix-Icon-NOTICE.txt"
    notices = folder / "THIRD_PARTY_NOTICES.md"
    model = folder / "CC-BY-NC-SA-4.0.txt"
    return {
        "拾言 Wordkeep · MIT": mit,
        "第三方组件与模型声明": notices,
        "Qt for Python": qt / "NOTICE.md",
        "Qt · LGPL 3.0": qt / "LGPL-3.0-only.txt",
        "Qt · GPL 3.0": qt / "GPL-3.0-only.txt",
        "HanLP 模型 · CC BY-NC-SA 4.0": model,
        "Remix Icon": icons,
    }


def product_info() -> dict[str, object]:
    """返回应用、Qt 与系统版本以及支持链接和本地许可索引。"""
    system = {"darwin": "macOS", "win32": "Windows"}.get(sys.platform, "Linux")
    cpu = QSysInfo.currentCpuArchitecture()
    files = license_files()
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
