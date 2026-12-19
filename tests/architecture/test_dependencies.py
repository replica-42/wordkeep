"""静态检查 import 方向，覆盖函数内的延迟导入和仅供类型检查的导入。"""

import ast
from collections.abc import Iterator
from graphlib import TopologicalSorter
from importlib import import_module
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = ROOT / "src/wordkeep"


# 整层可以使用的下层接口。引擎按各自所需资源单独授权。
LAYERS = {
    "qt": {"application", "domain", "engines", "infrastructure", "agent"},
    "agent": {"application", "domain", "infrastructure"},
    "application": {"domain", "engines", "infrastructure"},
    "domain": {"engines"},
    "engines": set(),
    "infrastructure": set(),
}

# 同层协作和引擎的资源依赖。其余子包各自独立。
PACKAGES = {
    "qt.bootstrap": {"qt.shell"},
    "agent.connection": {"agent.tools", "agent.access"},
    "agent.tools": {"agent.access"},
    "qt.shell": {"qt.viewmodels", "qt.adapters"},
    "qt.viewmodels": {"qt.adapters"},
    "application.workbench": {
        "application.analysis",
        "application.cloud",
        "application.settings",
        "application.sources",
        "application.tasks",
    },
    "application.analysis": {"application.settings", "application.tasks"},
    "application.cloud": {"application.tasks"},
    "application.sources": {"application.tasks"},
    "domain.workspace": {
        "domain.analysis",
        "domain.cloud",
        "domain.sources",
        "domain.wordlists",
    },
    "domain.analysis": {"domain.sources", "domain.wordlists"},
    "engines.analysis": {"infrastructure.models", "infrastructure.system"},
    "infrastructure.storage": {"infrastructure.system"},
}


def _project_imports(path: Path) -> Iterator[tuple[int, str]]:
    """检查绝对导入，按行号返回项目内的依赖。"""
    relative = path.relative_to(ROOT)
    desktop = path.is_relative_to(PACKAGE / "qt")
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            parts = node.value.replace("\\", "/").split("/")
            assert {"archive", "wordkeep-backend", "wordkeep-qt"}.isdisjoint(parts), (
                f"{relative}:{node.lineno} 依赖已退出的源码目录"
            )
        if isinstance(node, ast.Import):
            names = [item.name for item in node.names]
        elif isinstance(node, ast.ImportFrom):
            assert not node.level, f"{relative}:{node.lineno} 请使用绝对导入"
            names = [f"{node.module}.{item.name}" for item in node.names]
        else:
            continue
        for name in names:
            module = name.partition(".")[0]
            assert module not in {"archive", "wordkeep_backend", "wordkeep_qt"}, (
                f"{relative}:{node.lineno} 引用旧包 {name}"
            )
            if not desktop:
                assert module not in {"PySide6", "shiboken6"}, (
                    f"{relative}:{node.lineno} Qt 依赖应放在桌面层"
                )
            if path.is_relative_to(PACKAGE):
                assert module != "tools", f"{relative}:{node.lineno} 引用开发脚本"
            if name == "wordkeep" or name.startswith("wordkeep."):
                yield node.lineno, name.removeprefix("wordkeep.")


def _capabilities() -> Iterator[str]:
    """从各层目录发现能力包，新增包自动接受相同检查。"""
    for layer in LAYERS:
        for init in sorted((PACKAGE / layer).glob("*/__init__.py")):
            yield f"{layer}.{init.parent.name}"


def test_packages_define_public_interfaces():
    """层入口只做导航和导出，每个能力包明确说明并导出自己的公开接口。"""
    for layer in LAYERS:
        root = PACKAGE / layer
        entries = {root / "__init__.py"}
        if layer == "qt":
            entries.add(root / "bootstrap.py")
        assert set(root.glob("*.py")) == entries
        for path in root.glob("*/**/*.py"):
            package = root / path.relative_to(root).parts[0]
            assert (package / "__init__.py").is_file(), path
    for name in [*_capabilities(), "application"]:
        module = import_module(f"wordkeep.{name}")
        assert module.__doc__ and module.__all__, name
        for symbol in module.__all__:
            assert hasattr(module, symbol), f"{name}.{symbol}"


def _allowed(source: str, target: str) -> bool:
    """层入口可以汇总下属能力。其余依赖按层和具体能力检查。"""
    layer = source.split(".")[0]
    target_layer = target.split(".")[0]
    return (
        source == target_layer
        or target_layer in LAYERS[layer]
        or target in PACKAGES.get(source, set())
    )


def test_dependencies_use_public_interfaces_and_follow_boundaries():
    """跨能力调用仅可引用目标包或它导出的名称，包内实现可以直接协作。"""
    public = {}
    for name in [*_capabilities(), "application"]:
        public[name] = name
        for symbol in import_module(f"wordkeep.{name}").__all__:
            public[f"{name}.{symbol}"] = name

    dependencies = TopologicalSorter()
    violations = []
    for layer in LAYERS:
        for path in sorted((PACKAGE / layer).rglob("*.py")):
            relative = path.relative_to(PACKAGE)
            source = ".".join(relative.parent.parts[:2])
            if relative.as_posix() == "qt/bootstrap.py":
                source = "qt.bootstrap"
            for line, name in _project_imports(path):
                if source != layer and name.startswith(source + "."):
                    continue
                target = public.get(name)
                if not target:
                    violations.append(f"{relative}:{line} 未公开的入口 {name}")
                elif not _allowed(source, target):
                    violations.append(
                        f"{relative}:{line} 越层或反向依赖 {source} -> {target}"
                    )
                else:
                    dependencies.add(source, target)
    assert not violations, "\n".join(violations)
    # 即使扩展了允许的依赖方向，实际引用关系仍须保持无环。
    dependencies.prepare()


def test_entrypoint_and_packaging_only_use_public_runtime_interfaces():
    """桌面入口只调用启动函数，导出与打包脚本通过公开接口获取资源。"""
    assert not list(_project_imports(PACKAGE / "__init__.py"))
    assert [name for _, name in _project_imports(PACKAGE / "__main__.py")] == [
        "qt.bootstrap.main"
    ]
    tools = ROOT / "tools"
    public = import_module("wordkeep.infrastructure.models").__all__
    allowed = {f"infrastructure.models.{name}" for name in public}
    for path in [*sorted(tools.rglob("*.py")), tools / "bundle/wordkeep.spec"]:
        for line, name in _project_imports(path):
            assert name in allowed, f"{path}:{line} 引用未开放的实现 {name}"


def test_workflows_use_the_root_project():
    """检查部署配置中的目录，发行物文件名沿用原有前缀。"""
    for path in [ROOT / ".pre-commit-config.yaml", *(ROOT / ".github").rglob("*.yml")]:
        content = path.read_text(encoding="utf-8")
        for legacy in ("wordkeep-backend", "wordkeep-qt/", "archive/"):
            assert legacy not in content, path
