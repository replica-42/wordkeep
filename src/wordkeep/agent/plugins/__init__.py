"""为本机 Agent 提供拾言技能和插件。

Package(kind).build(version) 按应用版本生成 ZIP 字节，kind 为 agent-plugins、
claude 或 skill。插件共用 skills/wordkeep/SKILL.md，仅携带公开的 MCP 地址。
install_prompt(url) 返回供本机助手安装独立技能、配置连接的指令。
两种操作都只读应用资源，用户的令牌由连接设置单独管理。
"""

from wordkeep.agent.plugins.packages import Package, install_prompt

__all__ = ["Package", "install_prompt"]
