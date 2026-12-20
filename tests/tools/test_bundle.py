"""检查发行文件布局、安装包标识和随包许可。"""

import importlib.metadata
import json
import sys
from pathlib import Path, PurePosixPath
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from tools import ROOT, digest
from tools.bundle import __main__ as bundle
from tools.bundle import licenses, resources
from wordkeep.infrastructure.models import (
    MODEL_DIRECTORY,
    REQUIRED_RESOURCES,
    model_home,
)
from wordkeep.qt.adapters import license_files


def test_release_copies_only_runtime_model_and_desktop_data(tmp_path, monkeypatch):
    """用含训练数据和缓存指纹的目录验证打包白名单和运行时地址一致。"""
    model = tmp_path / "model"
    model.mkdir()
    for name in (*REQUIRED_RESOURCES, "model.pt", "export-manifest.json"):
        (model / name).touch()
    monkeypatch.setattr(resources, "prepare", lambda _: model)
    version = tmp_path / "version.txt"
    version.write_text("0.5.1", encoding="utf-8")
    frozen = tmp_path / "_internal"
    monkeypatch.setattr(sys, "_MEIPASS", str(frozen), raising=False)
    data = resources.application_data(version)
    assert all(Path(source).exists() for source, _ in data)
    assets = next(Path(source) for source, dest in data if dest == "wordkeep/qt/assets")
    assert (assets / "fonts/SourceHanSerifCN-VF.ttf").is_file()
    # PyInstaller 将目录内容直接放到目标，单个文件则保留其文件名。
    targets = {
        frozen / folder / (Path(source).name if Path(source).is_file() else "")
        for source, folder in data
    }
    assert targets == {
        frozen / "wordkeep/qt/qml",
        frozen / "wordkeep/qt/assets",
        frozen / "wordkeep/agent/plugins/skills",
        frozen / "wordkeep/agent/plugins/templates",
        frozen / "wordkeep/qt/adapters/version.txt",
        frozen / "resources/model-manifest.json",
        *(model_home() / MODEL_DIRECTORY / name for name in REQUIRED_RESOURCES),
    }


@pytest.mark.parametrize("platform", ["win32", "darwin"])
def test_about_licenses_match_the_installed_files(tmp_path, monkeypatch, platform):
    """模拟两个平台的程序位置，确认关于页的每一项都对应发行文件。"""
    app = tmp_path / "app"
    app.mkdir()
    monkeypatch.setattr(licenses, "bundled_distributions", lambda _: [])
    licenses.collect_licenses(app)
    if platform == "darwin":
        app.rename(tmp_path / "Resources")
        executable = tmp_path / "MacOS/wordkeep-app"
    else:
        executable = app / "wordkeep-app.exe"
    monkeypatch.setattr(sys, "executable", str(executable))
    monkeypatch.setattr(sys, "platform", platform)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert (
        license_files()["思源宋体 CN · SIL OFL 1.1"].name == "SourceHanSerifCN-OFL.txt"
    )
    assert all(
        p.is_relative_to(tmp_path) and p.stat().st_size
        for p in license_files().values()
    )


def test_license_text_matches_manifest():
    directory = ROOT / "resources/licenses"
    for item in json.loads((directory / "sources.json").read_bytes()):
        assert digest(directory / item["file"]) == item["sha256"]


@pytest.mark.parametrize("signed", [False, True])
def test_windows_installer_uses_registered_app_and_release_name(
    tmp_path, monkeypatch, signed
):
    """检查 Windows 安装脚本、图标和卸载签名工具在同一目录中。"""
    certificate = tmp_path / "test.p12"
    certificate.touch()
    monkeypatch.setenv("WIN_CSC_LINK", str(certificate) if signed else "")
    sign = Mock()
    monkeypatch.setattr(bundle, "sign_windows", sign)
    monkeypatch.setattr(bundle, "INSTALLERS", tmp_path)

    def compile_installer(args, **kwargs):
        assert args[0] == "makensis"
        assert f"/DAPP_DIR={ROOT / 'dist/wordkeep-app'}" in args
        assert "/DVERSION=1.2.3" in args
        installer = Path(args[-1])
        assert (installer.parent / "icons/icon.ico").is_file()
        assert ("/DSIGN_UNINSTALLER" in args) == signed
        if signed:
            script = Path(kwargs["env"]["WORDKEEP_SIGNING_SCRIPT"])
            assert script.samefile(installer.with_name("signing.py"))
        source = installer.read_text(encoding="utf-8")
        assert 'GUID "aee74126-52a2-56ce-8eb6-37b93746cd5b"' in source
        assert 'UNINSTALLER "Uninstall wordkeep-app.exe"' in source
        output = next(a for a in args if a.startswith("/DINSTALLER="))
        Path(output.split("=", 1)[1]).touch()

    monkeypatch.setattr(bundle.subprocess, "run", compile_installer)
    bundle.build_windows_installer("1.2.3", "makensis")
    assert sign.call_count == (2 if signed else 0)
    assert (tmp_path / "wordkeep-qt-1.2.3-win-x64.exe").exists()


def test_wordcloud_copyright_and_full_license_are_collected(tmp_path, monkeypatch):
    dist = importlib.metadata.distribution("wordcloud")
    monkeypatch.setattr(licenses, "bundled_distributions", lambda _: [dist])
    licenses.collect_licenses(tmp_path)
    target = tmp_path / "licenses"
    packages = json.loads((target / "packages.json").read_text(encoding="utf-8"))
    assert len(packages) == 1
    package = packages[0]
    assert package["name"] == "wordcloud"
    assert package["version"] == dist.version
    assert package["license"] == "MIT"
    source = next(file for file in dist.files if file.name == "LICENSE")
    copied = target / package["license_files"][0]
    assert copied.read_bytes() == Path(dist.locate_file(source)).read_bytes()
    assert "Copyright (c) 2012 Andreas Christian Mueller" in copied.read_text(
        encoding="utf-8"
    )


def test_tokenizer_notice_and_qt_licenses(tmp_path, monkeypatch):
    """核对仅声明 Apache 许可的依赖和使用独立许可文件的 Qt 组件。"""
    packages = [
        importlib.metadata.distribution(name)
        for name in ("tokenizers", "PySide6-Essentials", "shiboken6")
    ]
    monkeypatch.setattr(licenses, "bundled_distributions", lambda _: packages)
    licenses.collect_licenses(tmp_path)
    target = tmp_path / "licenses"
    entries = json.loads((target / "packages.json").read_bytes())
    for entry in entries:
        paths = entry["license_files"]
        assert all((target / name).stat().st_size for name in paths)
        if entry["name"] == "tokenizers":
            assert "Apache-2.0.txt" in paths
        else:
            assert "qt/LGPL-3.0-only.txt" in paths
            assert "qt/GPL-3.0-only.txt" in paths


def test_license_selection_uses_frozen_files_not_development_environment(
    tmp_path, monkeypatch
):
    bundle = tmp_path / "_internal"
    for name in [
        "runtime/__init__.pyc",
        "native/library.dll",
        "metadata_only.dist-info/METADATA",
    ]:
        path = bundle / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"bundled")

    def dist(name, files):
        return SimpleNamespace(
            metadata={"Name": name}, files=[PurePosixPath(p) for p in files]
        )

    distributions = [
        dist("runtime", ["runtime/__init__.py"]),
        dist("native", ["native/library.dll"]),
        dist("metadata-only", ["metadata_only.dist-info/METADATA"]),
        dist("pytest", ["pytest/__init__.py"]),
        dist("ruff", ["../../bin/ruff"]),
        dist("PyInstaller", []),
    ]
    monkeypatch.setattr(
        licenses.importlib.metadata, "distributions", lambda: distributions
    )
    selected = {
        dist.metadata["Name"] for dist in licenses.bundled_distributions(tmp_path)
    }
    assert selected == {"runtime", "native", "metadata-only", "PyInstaller"}


def test_license_selection_requires_a_frozen_app(tmp_path):
    with pytest.raises(RuntimeError, match="请先构建桌面应用"):
        licenses.bundled_distributions(tmp_path)
