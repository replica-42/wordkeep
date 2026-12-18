"""用小型本地压缩包验证资源校验、损坏修复与导出复用。"""

import importlib.util
import json
from pathlib import Path
from unittest.mock import Mock
from zipfile import ZipFile

import pytest


@pytest.fixture
def preparation(tmp_path, monkeypatch):
    path = Path(__file__).resolve().parents[2] / "scripts/prepare_models.py"
    spec = importlib.util.spec_from_file_location("prepare_models", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "BUILD", tmp_path / "build")
    monkeypatch.setattr(module, "MANIFEST", tmp_path / "manifest.json")
    return module


@pytest.fixture
def resource(preparation, tmp_path):
    source = tmp_path / "weights.bin"
    source.write_bytes(b"checkpoint")
    archive = tmp_path / "source.zip"
    with ZipFile(archive, "w") as data:
        data.write(source, "model/weights.bin")
        data.writestr("model/unused", "unused")
        data.writestr("../../other", "unrelated")
    entry = dict(
        resource="mtl/model.zip",
        url=archive.as_uri(),
        sha256=preparation.digest(archive),
        files={"mtl/model/weights.bin": preparation.digest(source)},
    )
    preparation.MANIFEST.write_text(json.dumps([entry]), encoding="utf-8")
    return entry


def test_local_files_and_verified_archive_can_be_reused(
    preparation, resource, tmp_path
):
    home = tmp_path / "models"
    downloads = tmp_path / "downloads"

    def prepare():
        preparation.prepare_sources(preparation.MANIFEST, home, downloads)

    prepare()
    weights = home / "mtl/model/weights.bin"
    assert list(weights.parent.iterdir()) == [weights]
    assert not (tmp_path / "other").exists()
    weights.write_bytes(b"corrupt")
    (downloads / "model.zip").write_bytes(b"corrupt")
    prepare()
    (tmp_path / "source.zip").unlink()
    weights.write_bytes(b"corrupt")
    prepare()
    assert weights.read_bytes() == b"checkpoint"
    (downloads / "model.zip").unlink()
    prepare()
    assert not (downloads / "model.zip").exists()


@pytest.mark.parametrize("failure", ["archive", "member", "path"])
def test_verification_failure_preserves_existing_files(
    preparation, resource, tmp_path, failure
):
    home = tmp_path / "models"
    home.mkdir()
    weights = home / "mtl/model/weights.bin"
    weights.parent.mkdir(parents=True)
    weights.write_bytes(b"original")
    if failure == "archive":
        resource["sha256"] = "0" * 64
    elif failure == "member":
        resource["files"]["mtl/model/weights.bin"] = "0" * 64
    else:
        resource["files"]["../outside"] = "0" * 64
    preparation.MANIFEST.write_text(json.dumps([resource]), encoding="utf-8")
    with pytest.raises(ValueError):
        preparation.prepare_sources(preparation.MANIFEST, home, tmp_path / "downloads")
    assert weights.read_bytes() == b"original"
    assert not (tmp_path / "outside").exists()
    assert not list((tmp_path / "downloads").glob("*.partial"))


def test_reexport_only_for_changed_inputs_or_corrupt_files(
    preparation, resource, tmp_path, monkeypatch
):
    home = tmp_path / "models"

    def build(source, destination):
        for name in preparation.REQUIRED_RESOURCES:
            (destination / name).write_bytes(b"valid")

    export = Mock(side_effect=build)
    key = Mock(return_value="original")
    monkeypatch.setattr(preparation, "fingerprint", key)
    monkeypatch.setattr(preparation, "export", export)
    target = preparation.prepare(home)
    assert preparation.prepare(home) == target
    assert export.call_count == 1
    (target / "tag.pte").write_bytes(b"bad")
    preparation.prepare(home)
    assert export.call_count == 2
    key.return_value = "changed"
    export.side_effect = RuntimeError("interrupted")
    with pytest.raises(RuntimeError):
        preparation.prepare(home)
    assert (target / "tag.pte").read_bytes() == b"valid"
    assert (
        json.loads((target / "export-manifest.json").read_text())["fingerprint"]
        == "original"
    )
    export.side_effect = build
    preparation.prepare(home)
    assert export.call_count == 4


def test_model_export_environment_is_separate(preparation, tmp_path, monkeypatch):
    command = Mock()
    monkeypatch.setenv("VIRTUAL_ENV", str(tmp_path / "developer"))
    monkeypatch.setattr(preparation.subprocess, "run", command)
    preparation.export(tmp_path / "source", tmp_path / "destination")
    args = command.call_args.args[0]
    env = command.call_args.kwargs["env"]
    assert "--locked" in args
    assert args[args.index("--only-group") + 1] == "model-export"
    assert "VIRTUAL_ENV" not in env
    assert (
        Path(env["UV_PROJECT_ENVIRONMENT"]) == preparation.BUILD / "model-export-venv"
    )
