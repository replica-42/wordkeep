"""静态检查 import 方向，覆盖函数内的延迟导入和仅供类型检查的导入。"""

import ast
from collections.abc import Iterator
from importlib import import_module
from importlib.util import resolve_name
from pathlib import Path

import pytest

PACKAGE = Path(__file__).resolve().parents[2] / "src/wordkeep"


def _project_imports(path: Path) -> Iterator[tuple[int, str]]:
    """把绝对、相对导入统一为带包名的路径，保留源文件行号。"""
    package = ".".join(path.parent.relative_to(PACKAGE.parent).parts)
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names = [item.name for item in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = resolve_name("." * node.level + (node.module or ""), package)
            names = [f"{base}.{item.name}" for item in node.names]
        else:
            continue
        for name in names:
            if name == "wordkeep" or name.startswith("wordkeep."):
                yield node.lineno, name


@pytest.mark.parametrize(
    ("directory", "allowed"),
    [
        ("infrastructure", ("wordkeep.infrastructure.",)),
        (
            "engines/analysis",
            (
                "wordkeep.engines.analysis.",
                "wordkeep.infrastructure.models.",
                "wordkeep.infrastructure.system.",
            ),
        ),
        ("engines/cloud", ("wordkeep.engines.cloud.",)),
        ("domain", ("wordkeep.domain.", "wordkeep.engines.")),
        (
            "application",
            (
                "wordkeep.application.",
                "wordkeep.domain.",
                "wordkeep.engines.",
                "wordkeep.infrastructure.",
            ),
        ),
    ],
)
def test_project_dependencies_follow_layer_boundaries(directory, allowed):
    violations = [
        f"{path.relative_to(PACKAGE)}:{line} -> {name}"
        for path in sorted((PACKAGE / directory).rglob("*.py"))
        for line, name in _project_imports(path)
        if not name.startswith(allowed)
    ]
    assert not violations, violations


def test_infrastructure_cross_package_imports_use_public_names():
    """跨包调用只走公开入口，基础设施内部仅字体缓存需要查询系统资源。"""
    infra = PACKAGE / "infrastructure"
    assert set(infra.glob("*.py")) == {infra / "__init__.py"}
    public = set()
    for init in infra.glob("*/__init__.py"):
        package = f"wordkeep.infrastructure.{init.parent.name}"
        module = import_module(package)
        public.add(package)
        public.update(f"{package}.{name}" for name in module.__all__)

    violations = []
    for path in sorted(PACKAGE.rglob("*.py")):
        source = (
            path.relative_to(infra).parts[0] if path.is_relative_to(infra) else None
        )
        for line, name in _project_imports(path):
            if not name.startswith("wordkeep.infrastructure."):
                continue
            target = name.split(".")[2]
            if source == target:
                continue
            allowed = source is None or (source, target) == ("storage", "system")
            if not allowed or name not in public:
                violations.append(f"{path.relative_to(PACKAGE)}:{line} -> {name}")
    assert not violations, violations
