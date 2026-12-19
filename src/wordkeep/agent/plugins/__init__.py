"""为本机 Agent 提供拾言技能和插件。

Package(kind).build(version, url=...) 按应用版本生成 ZIP 字节，kind 为 agent-plugins、
claude 或 skill。插件共用 skills/wordkeep/SKILL.md，省略 url 时使用模板中的默认地址。
install_prompt(url) 返回供本机助手安装独立技能、配置连接的指令。
两种操作都只读应用资源。
"""

from wordkeep.agent.plugins.packages import Package, install_prompt

__all__ = ["Package", "install_prompt"]
