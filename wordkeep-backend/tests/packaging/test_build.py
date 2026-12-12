"""Build-resource checks using temporary fixtures."""

import hashlib
import importlib.metadata
import importlib.util
import json
import zipfile
from pathlib import Path, PurePosixPath
from types import SimpleNamespace

import pytest

from wordkeep_backend.core.hanlp_backend import REQUIRED_RESOURCES


@pytest.fixture
def builder(tmp_path, monkeypatch, project_root):
    spec = importlib.util.spec_from_file_location(
        "wordkeep_release_build", project_root / "packaging/build.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "ROOT", tmp_path)
    monkeypatch.setattr(module, "BUILD", tmp_path / "build")
    monkeypatch.setattr(module, "DIST", tmp_path / "dist")
    module.BUILD.mkdir()
    (tmp_path / "LICENSE").write_text("MIT", encoding="utf-8")
    (tmp_path / "data").mkdir()
    return module


def checksum(data):
    return hashlib.sha256(data).hexdigest()


def test_release_copies_only_inference_resources(builder, monkeypatch):
    exported = builder.ROOT / "executorch"
    exported.mkdir()
    for name in (*REQUIRED_RESOURCES, "export-manifest.json", "model.pt"):
        (exported / name).write_bytes(b"test resource")
    (builder.ROOT / "data/model-manifest.json").write_text("[]", encoding="utf-8")
    monkeypatch.setattr(builder, "prepare_inference_models", lambda: exported)
    builder.prepare_models(builder.DIST / "wordkeep-app")
    bundled = builder.DIST / "wordkeep-app" / "data/hanlp/executorch"
    assert {path.name for path in bundled.iterdir()} == set(REQUIRED_RESOURCES)


def test_build_extracts_only_pinned_files_and_verifies_contents(builder):
    downloads = builder.BUILD / "downloads"
    downloads.mkdir()
    archive = downloads / "model.zip"
    data = b"uncompressed runtime weights"
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as compressed:
        compressed.writestr("model/weights.pt", data)
        compressed.writestr("model/train.log", "unused")
        compressed.writestr("../../escape.txt", "must not extract")
    manifest = [
        {
            "resource": "mtl/model.zip",
            "url": "https://invalid.example/model.zip",
            "sha256": builder.digest(archive),
            "files": {"mtl/model/weights.pt": checksum(data)},
        }
    ]
    (builder.ROOT / "data/model-manifest.json").write_text(
        json.dumps(manifest), encoding="utf-8"
    )
    destination = builder.ROOT / "data/hanlp"
    builder.prepare_source_models(destination)
    model = destination / "mtl/model/weights.pt"
    assert model.read_bytes() == data
    assert sorted(p.name for p in model.parent.iterdir()) == ["weights.pt"]
    assert not (builder.ROOT / "escape.txt").exists()


def test_invalid_extracted_model_aborts_build(builder):
    downloads = builder.BUILD / "downloads"
    downloads.mkdir()
    archive = downloads / "model.zip"
    with zipfile.ZipFile(archive, "w") as compressed:
        compressed.writestr("model.pt", b"wrong content")
    manifest = [
        {
            "resource": "mtl/model.zip",
            "url": "https://invalid.example/model.zip",
            "sha256": builder.digest(archive),
            "files": {"mtl/model.pt": checksum(b"expected content")},
        }
    ]
    (builder.ROOT / "data/model-manifest.json").write_text(
        json.dumps(manifest), encoding="utf-8"
    )
    with pytest.raises(ValueError, match="model file checksum failed"):
        builder.prepare_source_models(builder.ROOT / "data/hanlp")


def test_resource_cannot_escape_staging_directory(builder):
    with pytest.raises(ValueError, match="escapes"):
        builder.checked_path(builder.DIST / "wordkeep-app", "../outside")


def test_wordcloud_copyright_and_full_license_are_collected(builder, monkeypatch):
    dist = importlib.metadata.distribution("wordcloud")
    (builder.ROOT / "packaging/licenses").mkdir(parents=True)
    (builder.ROOT / "packaging/THIRD_PARTY_NOTICES.md").write_text(
        "Notices", encoding="utf-8"
    )
    monkeypatch.setattr(builder, "bundled_distributions", lambda _: [dist])
    monkeypatch.setattr(builder.sys, "base_prefix", str(builder.ROOT / "python"))
    monkeypatch.setattr(
        builder.sysconfig, "get_path", lambda name: str(builder.ROOT / "python/lib")
    )

    builder.collect_licenses(builder.DIST / "wordkeep-app")

    target = builder.DIST / "wordkeep-app" / "licenses"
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


def test_license_selection_uses_frozen_files_not_development_environment(
    builder, monkeypatch
):
    bundle = builder.DIST / "wordkeep-app" / "_internal"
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
        builder.importlib.metadata, "distributions", lambda: distributions
    )
    selected = {
        dist.metadata["Name"]
        for dist in builder.bundled_distributions(builder.DIST / "wordkeep-app")
    }
    assert selected == {"runtime", "native", "metadata-only", "PyInstaller"}


def test_license_selection_requires_a_frozen_app(builder):
    with pytest.raises(RuntimeError, match="Freeze the Qt app"):
        builder.bundled_distributions(builder.DIST / "wordkeep-app")


def test_export_environment_and_inference_runtime_are_separate(builder, monkeypatch):
    (builder.ROOT / ".python-version").write_text("3.14.10\n", encoding="utf-8")
    monkeypatch.setenv("VIRTUAL_ENV", str(builder.ROOT / ".venv"))
    monkeypatch.setattr(builder.shutil, "which", lambda command: "/tools/uv")
    calls = []
    monkeypatch.setattr(
        builder.subprocess, "run", lambda command, **kw: calls.append((command, kw))
    )
    python = builder.model_export_environment()
    builder.install_runtime(builder.ROOT / ".venv/bin/python")
    command, options = calls[0]
    assert "--locked" in command and "--managed-python" in command
    assert "--no-editable" in command
    assert command[command.index("--only-group") + 1] == "model-export"
    assert command[command.index("--python") + 1] == "3.14.10"
    assert options["env"]["UV_PROJECT_ENVIRONMENT"] == str(
        builder.BUILD / "model-export-venv"
    )
    assert "VIRTUAL_ENV" not in options["env"]
    assert python.is_relative_to(builder.BUILD / "model-export-venv")
    runtime, _ = calls[1]
    assert "--no-deps" in runtime
    assert runtime[-1] == f"executorch=={builder.EXECUTORCH_VERSION}"


@pytest.mark.parametrize("all_outputs", [False, True])
def test_clean_preserves_development_environment_and_source_models(
    builder, all_outputs
):
    keep = [".venv/marker", "data/hanlp/model.pt", "src/wordkeep_backend/module.py"]
    caches = [
        "build/downloads/model.zip",
        "build/model-export-venv/marker",
        "build/uv-cache/cache",
        ".pytest_cache/cache",
        "src/wordkeep_backend/__pycache__/module.pyc",
    ]
    outputs = [
        "build/marker",
        "dist/package.whl",
    ]
    for name in keep + caches + outputs:
        path = builder.ROOT / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("keep", encoding="utf-8")
    builder.main(["clean", "--all"] if all_outputs else ["clean"])
    assert all((builder.ROOT / name).is_file() for name in keep)
    assert all(not (builder.ROOT / name).exists() for name in caches)
    assert all((builder.ROOT / name).exists() != all_outputs for name in outputs)
