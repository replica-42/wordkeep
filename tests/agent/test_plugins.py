"""核对三种 ZIP 的安装布局以及技能中的原文示例。"""

import json
from io import BytesIO
from zipfile import ZipFile

import pytest
import yaml

from wordkeep.agent.access import PORT
from wordkeep.agent.plugins import Package
from wordkeep.infrastructure.imports import iter_records


def skill_source():
    """从用户拿到的独立技能包读取原文。"""
    with ZipFile(BytesIO(Package.SKILL.build("1.2.3"))) as package:
        assert package.namelist() == ["wordkeep/SKILL.md"]
        return package.read("wordkeep/SKILL.md")


@pytest.mark.parametrize(
    ("kind", "manifest", "mcp", "transport"),
    [
        ("agent-plugins", "plugin.json", "mcp.json", "streamable-http"),
        ("claude", ".claude-plugin/plugin.json", ".mcp.json", "http"),
    ],
)
def test_plugin_layout(kind, manifest, mcp, transport):
    """插件根目录能直接发现清单和共享技能，连接声明仅包含公开地址。"""
    version = "1.2.3-rc.1"
    with ZipFile(BytesIO(Package(kind).build(version))) as package:
        assert set(package.namelist()) == {manifest, mcp, "skills/wordkeep/SKILL.md"}
        assert package.read("skills/wordkeep/SKILL.md") == skill_source()
        info = json.loads(package.read(manifest))
        assert info["name"] == "wordkeep" and info["version"] == version
        config = json.loads(package.read(mcp))
        assert config["mcpServers"] == {
            "wordkeep": {"type": transport, "url": f"http://127.0.0.1:{PORT}/mcp"}
        }
        if kind == "agent-plugins":
            prefix = "https://agent-plugins.org/schemas/1.0.0/"
            assert info["$schema"] == prefix + "plugin.schema.json"
            assert config["$schema"] == prefix + "mcp.schema.json"


def test_skill_examples_are_importable(tmp_path):
    """用应用自己的解析器读取技能给出的混合日期示例。"""
    header, body = skill_source().decode().removeprefix("---\n").split("\n---\n", 1)
    metadata = yaml.safe_load(header)
    assert metadata["name"] == "wordkeep" and metadata["description"]
    example = body.split("```jsonl\n")[1].split("```")[0]
    path = tmp_path / "记录.jsonl"
    path.write_text(example, encoding="utf-8")
    records = list(iter_records(path))
    assert any(record.timestamp is None for record in records)
    assert any(record.timestamp is not None for record in records)
