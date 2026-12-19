"""桌面测试通过信号和状态同步，防止重新引入固定延时。"""

import ast
import re
from pathlib import Path


def test_desktop_tests_wait_for_events():
    """允许等待事件的超时上限，禁止用固定延时推进交互。"""
    tests = Path(__file__).resolve().parents[1]
    violations = []
    for folder in (tests / "qt", tests / "e2e"):
        for path in folder.rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                name = ast.unparse(node.func)
                if name.split(".")[-1] in {"sleep", "qWait", "qSleep"} or (
                    name.endswith("qtbot.wait")
                ):
                    violations.append(f"{path.name}:{node.lineno} {name}")
        for path in folder.rglob("*.qml"):
            for line, text in enumerate(
                path.read_text(encoding="utf-8").splitlines(), 1
            ):
                if re.search(r"\b(wait|sleep)\s*\(", text):
                    violations.append(f"{path.name}:{line} {text.strip()}")
    assert not violations, "请等待信号或明确的状态变化：\n" + "\n".join(violations)
