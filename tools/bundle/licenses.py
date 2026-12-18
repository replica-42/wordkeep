"""从冻结应用中识别依赖并收集其许可与版权信息。"""

import importlib.metadata
import json
import shutil
import sys
import sysconfig
from importlib.metadata import Distribution
from pathlib import Path

from tools import ROOT, checked_path


def bundled_distributions(resources: Path) -> list[Distribution]:
    """按冻结目录中的实际文件识别发行依赖，包含引导程序。

    resources 是包含 _internal 的应用目录。返回值为当前构建环境中与成品
    匹配的 Distribution 列表，供后续定位许可文件。

    >>> from tempfile import TemporaryDirectory
    >>> with TemporaryDirectory() as folder:
    ...     bundled_distributions(Path(folder))
    Traceback (most recent call last):
        ...
    RuntimeError: 请先构建桌面应用，再收集许可
    """
    bundle = resources / "_internal"
    if not bundle.is_dir():
        raise RuntimeError("请先构建桌面应用，再收集许可")
    shipped = {
        path.relative_to(bundle).as_posix()
        for path in bundle.rglob("*")
        if path.is_file()
    }

    def included(dist: Distribution) -> bool:
        """匹配发行包持有的资源或编译模块，并计入引导程序的许可。"""
        if dist.metadata["Name"].lower() == "pyinstaller":
            return True  # 可执行文件嵌入了 PyInstaller 引导程序。
        for name in dist.files or []:
            if ".." in name.parts:
                continue
            if name.as_posix() in shipped:
                return True
            # noarchive 模式下，每个模块对应独立的 .pyc 文件。
            if name.suffix == ".py" and name.with_suffix(".pyc").as_posix() in shipped:
                return True
        return False

    return [dist for dist in importlib.metadata.distributions() if included(dist)]


def _notice(dist: Distribution, target: Path) -> list[str]:
    """对仅在包元数据和源码中声明许可的依赖，汇集声明及文件头版权。"""
    name = dist.metadata["Name"]
    headers = []
    for file in dist.files or []:
        if file.suffix != ".py":
            continue
        source = Path(dist.locate_file(file))
        if not source.is_file():
            continue
        lines = []
        for line in source.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith("#") or not line.strip():
                lines.append(line)
            else:
                break
        if any("copyright" in line.lower() for line in lines):
            headers.append(str(file) + "\n" + "\n".join(lines))
    notice = target / "python" / name / "NOTICE.txt"
    notice.parent.mkdir(parents=True, exist_ok=True)
    author = dist.metadata.get("Author") or dist.metadata.get("Author-email", "")
    license_name = dist.metadata.get("License-Expression") or dist.metadata.get(
        "License", ""
    )
    notice.write_text(
        f"{name} {dist.version}\nAuthor: {author}\nLicense: {license_name}\n"
        + "\n".join(headers),
        encoding="utf-8",
    )
    paths = [notice.relative_to(target).as_posix()]
    classifiers = dist.metadata.get_all("Classifier", [])
    if "apache" in " ".join([*classifiers, license_name]).lower():
        paths.append("Apache-2.0.txt")
    elif name.lower() != "nvidia-ml-py":
        raise RuntimeError(f"请在发行前补充 {name} 的上游许可原文")
    return paths


def _package_licenses(dist: Distribution, target: Path) -> list[str]:
    """将许可复制到按发行包划分的目录，返回索引内使用的相对路径。"""
    name = dist.metadata["Name"]
    package = name.lower().replace("_", "-")
    license_paths = []
    if package in {"pyside6-essentials", "shiboken6"}:
        license_paths.extend(["qt/LGPL-3.0-only.txt", "qt/GPL-3.0-only.txt"])
    for file in dist.files or []:
        if not file.name.lower().startswith(
            ("license", "licence", "copying", "notice", "copyright")
        ):
            continue
        source = Path(dist.locate_file(file))
        if not source.is_file():
            continue
        safe_name = str(file).replace("../", "").replace("..\\", "")
        destination = checked_path(target / "python" / name, safe_name)
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, destination)
        license_paths.append(destination.relative_to(target).as_posix())
    return license_paths or _notice(dist, target)


def collect_licenses(resources: Path) -> None:
    """复制项目和随包依赖的许可，生成版本与许可文件索引。"""
    target = resources / "licenses"
    shutil.copytree(ROOT / "resources/licenses", target)
    shutil.copyfile(ROOT / "LICENSE", target / "Wordkeep-LICENSE.txt")
    packages = []
    for dist in sorted(
        bundled_distributions(resources),
        key=lambda item: item.metadata["Name"].lower(),
    ):
        name = dist.metadata["Name"]
        if name.lower() == "wordkeep":
            continue
        packages.append(
            {
                "name": name,
                "version": dist.version,
                "license": dist.metadata.get("License-Expression")
                or dist.metadata.get("License", "See upstream metadata"),
                "license_files": _package_licenses(dist, target),
                "project_urls": dist.metadata.get_all("Project-URL", []),
            }
        )
    (target / "packages.json").write_text(
        json.dumps(packages, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    # 同时收集独立 Python 发行版附带的原生库声明。
    python_license = (target / "CPython-3.14-LICENSE.txt").read_bytes()
    for prefix in {Path(sys.base_prefix), Path(sysconfig.get_path("stdlib"))}:
        for source in prefix.glob("*LICENSE*"):
            if source.is_file() and source.read_bytes() != python_license:
                shutil.copyfile(source, target / f"CPython-{source.name}")
        if (prefix / "licenses").is_dir():
            shutil.copytree(
                prefix / "licenses", target / "cpython-libraries", dirs_exist_ok=True
            )
