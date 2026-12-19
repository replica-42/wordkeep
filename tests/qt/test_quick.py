"""让 pytest 独立收集各个 Qt Quick Test 文件并保留原始断言信息。"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests.qt.ui import ARTIFACTS

CASES = sorted(Path(__file__).with_name("qml").glob("tst_*.qml"))


@pytest.mark.parametrize("source", CASES, ids=lambda path: path.stem)
def test_qml(source, tmp_path):
    """Qt Quick Test 管理自己的应用实例和事件循环。"""
    output = ARTIFACTS / source.stem
    output.mkdir(parents=True, exist_ok=True)
    for screenshot in output.glob("failure-*.png"):
        screenshot.unlink()
    env = {
        **os.environ,
        "QT_QUICK_BACKEND": "software",
        "QT_QUICK_CONTROLS_STYLE": "Fusion",
    }
    if env.get("WORDKEEP_E2E_VISIBLE") != "1":
        env["QT_QPA_PLATFORM"] = "offscreen"
    log = output / "run.log"
    log.unlink(missing_ok=True)
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "tests.qt.quick",
            str(tmp_path),
            str(output),
            str(source),
        ],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        timeout=90,
    )
    report = log.read_bytes() if log.is_file() else b""
    if result.stdout:
        with log.open("ab") as stream:
            stream.write(result.stdout)
    if result.returncode or not report.strip():
        reason = (
            f"Qt Quick Test 退出码 {result.returncode}"
            if result.returncode
            else "Qt Quick Test 未生成报告"
        )
        details = (report + result.stdout).decode("utf-8", errors="replace")
        pytest.fail(f"{reason}\n{details}", pytrace=False)
