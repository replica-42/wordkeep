"""校验本地 HanLP 资源，按需导出编码和标注两个推理图。"""

import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

from wordkeep.infrastructure.runtime.model import MODEL_DIRECTORY, REQUIRED_RESOURCES

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "resources/model-manifest.json"
EXPORT = ROOT / "scripts/export_models.py"
BUILD = ROOT / "build"


def digest(path: Path) -> str:
    """计算文件内容的 SHA-256，返回与资源清单同格式的十六进制摘要。"""
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def checked_path(root: Path, name: str) -> Path:
    """拼接资源路径，解析符号链接后若目标超出 root 则抛出 ValueError。"""
    target = root / name
    if not target.resolve().is_relative_to(root.resolve()):
        raise ValueError(f"resource escapes its directory: {name}")
    return target


def download(url: str, sha: str, archive: Path) -> None:
    """优先复用摘要匹配的压缩包，新下载内容通过校验后再替换本地文件。"""
    if archive.is_file() and digest(archive) == sha:
        return
    archive.parent.mkdir(parents=True, exist_ok=True)
    partial = archive.with_suffix(".partial")
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "Wordkeep-build"})
        with (
            urllib.request.urlopen(request, timeout=120) as response,
            partial.open("wb") as target,
        ):
            shutil.copyfileobj(response, target)
        if digest(partial) != sha:
            raise ValueError(f"download checksum failed for {archive.name}")
        partial.replace(archive)
    finally:
        partial.unlink(missing_ok=True)


def prepare_sources(manifest: Path, home: Path, downloads: Path) -> None:
    """按清单逐包检查模型源文件，仅在文件缺失或摘要不符时重新解压。"""
    for resource in json.loads(manifest.read_text(encoding="utf-8")):
        files = resource["files"]
        targets = {name: checked_path(home, name) for name in files}
        if all(
            path.is_file() and digest(path) == files[name]
            for name, path in targets.items()
        ):
            continue
        archive = downloads / Path(resource["resource"]).name
        download(resource["url"], resource["sha256"], archive)
        # 上游压缩包的目录前缀不同。只解压清单列出的文件，整包校验后再替换。
        with (
            tempfile.TemporaryDirectory(dir=downloads) as temporary,
            zipfile.ZipFile(archive) as compressed,
        ):
            for name, sha in files.items():
                variants = [name]
                for _ in range(2):
                    variants.append(variants[-1].split("/", 1)[-1])
                entry = next((p for p in variants if p in compressed.namelist()), None)
                if entry is None:
                    raise ValueError(f"missing archive entry: {name}")
                staged = checked_path(Path(temporary), name)
                staged.parent.mkdir(parents=True, exist_ok=True)
                with compressed.open(entry) as source, staged.open("wb") as output:
                    shutil.copyfileobj(source, output)
                if digest(staged) != sha:
                    raise ValueError(f"model file checksum failed: {name}")
            for name, target in targets.items():
                target.parent.mkdir(parents=True, exist_ok=True)
                (Path(temporary) / name).replace(target)


def fingerprint() -> str:
    """根据平台、图尺寸、导出脚本、资源清单和锁定的导出环境生成缓存指纹。"""
    from wordkeep.engines.analysis.hanlp import (
        MODEL_BATCH_SIZE,
        TAG_WINDOW_SIZE,
        WINDOW_SIZE,
    )

    options = (
        sys.platform,
        platform.machine(),
        MODEL_BATCH_SIZE,
        WINDOW_SIZE,
        TAG_WINDOW_SIZE,
    )
    state = hashlib.sha256(json.dumps(options).encode())
    for path in (ROOT / ".python-version", MANIFEST, EXPORT):
        state.update(bytes.fromhex(digest(path)))
    state.update(
        subprocess.check_output(
            [
                "uv",
                "export",
                "--locked",
                "--only-group",
                "model-export",
                "--no-header",
                "--no-annotate",
                "--no-hashes",
            ],
            cwd=ROOT,
        )
    )
    return state.hexdigest()


def export(home: Path, destination: Path) -> None:
    """在独立的 uv 环境运行导出脚本，使用锁文件中的模型导出依赖。"""
    env = os.environ.copy()
    env.pop("VIRTUAL_ENV", None)
    env.update(
        UV_PROJECT_ENVIRONMENT=str(BUILD / "model-export-venv"),
        PYTHONPATH=str(ROOT / "src"),
        PYTHONNOUSERSITE="1",
    )
    subprocess.run(
        [
            "uv",
            "run",
            "--locked",
            "--only-group",
            "model-export",
            "python",
            str(EXPORT),
            str(home),
            str(destination),
        ],
        env=env,
        cwd=ROOT,
        check=True,
    )


def prepare(home: Path) -> Path:
    """返回已校验的推理资源目录，指纹变化或文件损坏时重新导出。

    复用前逐项核对文件摘要。需要导出时，在同一文件系统的临时目录
    生成全部资源并记录摘要，再将结果移入运行目录。
    """
    target = home / MODEL_DIRECTORY
    stamp = target / "export-manifest.json"
    signature = fingerprint()
    try:
        previous = json.loads(stamp.read_text(encoding="utf-8"))
        if previous["fingerprint"] == signature and all(
            digest(target / name) == previous["files"][name]
            for name in REQUIRED_RESOURCES
        ):
            return target
    except OSError, ValueError, KeyError, TypeError:
        pass

    prepare_sources(MANIFEST, home, BUILD / "downloads")
    with tempfile.TemporaryDirectory(dir=home) as temporary:
        staging = Path(temporary)
        export(home, staging)
        manifest = {
            "fingerprint": signature,
            "files": {name: digest(staging / name) for name in REQUIRED_RESOURCES},
        }
        (staging / stamp.name).write_text(json.dumps(manifest) + "\n", encoding="utf-8")
        target.mkdir(exist_ok=True)
        # 最后替换清单。若中途停止，下次运行仍会按旧清单检查这批文件。
        for name in (*REQUIRED_RESOURCES, stamp.name):
            (staging / name).replace(target / name)
    return target


if __name__ == "__main__":
    print(prepare(ROOT / "resources/hanlp"))
