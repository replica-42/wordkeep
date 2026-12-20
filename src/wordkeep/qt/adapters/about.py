"""读取版本、支持链接和本地许可。"""

import sys
import tomllib
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from PySide6.QtCore import QSysInfo, qVersion

PROJECT = "https://github.com/replica-42/wordkeep"
FEEDBACK_EMAIL = "replica42@outlook.com"
LINKS = {
    "project": ("项目主页", "github.com/replica-42/wordkeep", PROJECT),
    "guide": (
        "使用指南",
        "导入、分析与导出",
        f"{PROJECT}/blob/master/docs/usage/Usage.md",
    ),
    "issues": ("问题反馈", "GitHub Issues", f"{PROJECT}/issues"),
    "email": ("邮件反馈", FEEDBACK_EMAIL, f"mailto:{FEEDBACK_EMAIL}"),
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
        "思源宋体 CN · SIL OFL 1.1": folder / "SourceHanSerifCN-OFL.txt",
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
