"""从共享技能和两套清单组装客户端可导入的 ZIP。"""

import json
from enum import StrEnum
from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parent
SKILL_FILE = ROOT / "skills/wordkeep/SKILL.md"


class Package(StrEnum):
    """区分两种插件布局和可单独安装的技能。"""

    PORTABLE = "agent-plugins"
    CLAUDE = "claude"
    SKILL = "skill"

    def filename(self, version: str) -> str:
        """按格式和应用版本生成文件名。

        >>> Package.CLAUDE.filename("1.2.3")
        'wordkeep-claude-1.2.3.zip'
        """
        return f"wordkeep-{self.value}-{version}.zip"

    def build(self, version: str, *, url: str | None = None) -> bytes:
        """应用导出时填入当前地址，发布通用插件时保留模板默认值。"""
        content = BytesIO()
        with ZipFile(content, "w", compression=ZIP_DEFLATED) as package:
            skill = "wordkeep/SKILL.md"
            if self is not Package.SKILL:
                skill = f"skills/{skill}"
                template = ROOT / "templates" / self.value
                manifest = json.loads((template / "plugin.json").read_bytes())
                manifest["version"] = version
                claude = self is Package.CLAUDE
                package.writestr(
                    ".claude-plugin/plugin.json" if claude else "plugin.json",
                    json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
                )
                connection = json.loads((template / "mcp.json").read_bytes())
                if url is not None:
                    connection["mcpServers"]["wordkeep"]["url"] = url
                package.writestr(
                    ".mcp.json" if claude else "mcp.json",
                    json.dumps(connection, ensure_ascii=False, indent=2) + "\n",
                )
            package.writestr(skill, SKILL_FILE.read_bytes())
        return content.getvalue()


def install_prompt(url: str) -> str:
    """为能读本机文件的助手提供技能来源和本机连接地址。"""
    return (
        "请为当前客户端安装或更新 wordkeep 技能和本机 MCP 连接。\n"
        f"请将「{SKILL_FILE.parent.resolve()}」复制到客户端的用户技能目录，"
        "保留 wordkeep/SKILL.md 的结构。若插件已提供该技能，请复用。\n"
        f"MCP 服务名为 wordkeep，使用 Streamable HTTP，地址为 {url}。"
        "已有同名连接时更新该连接，保留其他配置。\n"
        "配置完成后调用 get_state 验证连接，告诉我当前篇数和分析范围即可。"
        "若连接失败，请提醒我检查拾言的「设置 → Agent 连接」。"
    )
