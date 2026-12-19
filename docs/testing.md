# 测试指南

先按[从源码运行](../README.md#从源码运行)准备根目录环境、ExecuTorch 和本地模型。真实窗口流程使用系统中文字体和临时用户目录。以下命令均在仓库根目录运行。

## 提交前检查

```sh
uv run --no-sync ruff check .
uv run --no-sync ruff format --check .
uv run --no-sync mypy src
uv run --no-sync python -m pytest -q -ra
```

首次执行 `uv run --no-sync pre-commit install` 可启用提交检查。pytest 默认收集 `tests/` 下的测试和 `src/wordkeep/`、`tools/` 下的 doctest。模型导出脚本 `tools/models/export.py` 依赖独立环境中的 PyTorch，默认跳过该文件。

按改动范围选择其中一组时，在 `uv run --no-sync python -m pytest -q` 后追加对应参数。

| 参数 | 验证范围 |
| --- | --- |
| `-m "not integration"` | 无需真实分词模型的用例 |
| `tests/architecture src/wordkeep tools` | 公开接口、依赖方向、独立导入和文档示例 |
| `tests/engines tests/infrastructure` | 计算引擎、推理资源、文件解析和存储 |
| `tests/domain tests/application` | 业务规则、状态、任务与工作台命令 |
| `tests/agent` | 插件和技能 ZIP 布局、技能样例导入、MCP 客户端握手、19 个工具、原文检索与续读、逐篇和整份移除、分析设置与空结果提示、绝对路径与旧配置兼容、冲突、断线重连与取消 |
| `tests/qt tests/e2e` | 桌面启动、窗口、文件管理、原文阅读、词表检索与编辑、成图、年度回顾与设置 |
| `tests/tools` | 模型准备、打包文件清单、安装标识与许可 |

## 验证本机 MCP 连接

使用真实助手时，按[江边手记试用步骤](../agent-eval/README.md)逐条发送提示。三个素材文件可验证全文切换、词频单选与多选、词表预查、时间筛选、蒙版和换色后导出。另有[结果核对表](../agent-eval/expected.md)。

`uv run --no-sync python -m pytest -q tests/agent tests/e2e/test_agent.py` 使用临时配置目录和系统分配的本机端口，需要允许绑定 `127.0.0.1`。测试通过 MCP Python SDK 发起真实 HTTP 请求。[窗口测试](../tests/e2e/test_agent.py)验证服务默认启动和手动关闭后的选择保留，核对安装包导出、复制指令、端口冲突时继续导入、切换端口后重新连接、设置双向同步、最后一篇文章的移除确认、日期编辑和生成期间的操作限制、真实分词、手动换色后的版本冲突、导出图像字节和重开窗口后的状态。

## 查看窗口操作

[窗口流程](../tests/e2e/test_workflows.py)使用[测试驱动](../tests/e2e/ui.py)打开正式 QML 工作台，默认离屏渲染。每条流程单独创建配置和输入文件，复用系统字体扫描结果。可见模式默认每次操作前停留 350 毫秒。

```sh
WORDKEEP_E2E_VISIBLE=1 WORDKEEP_E2E_DELAY_MS=500 uv run --no-sync python -m pytest -v tests/e2e
WORDKEEP_E2E_SCREENSHOTS=1 uv run --no-sync python -m pytest -v tests/e2e -k recolor
```

PowerShell 可先运行 `$env:WORDKEEP_E2E_VISIBLE = "1"`，再执行测试命令。常用筛选词有 `docx`、`text_mask`、`review`、`restart` 和 `about`。重启用例从旧版配置和两份词表开始，在窗口修改分析设置，启动新进程后核对分析参数、词表与日志级别。

失败时查看 `build/e2e/<用例名>/failure.log` 中的操作、状态和异常，以及 `failure.png` 中的窗口现场。`WORDKEEP_E2E_ARTIFACTS` 可指定输出目录。[测试工作流](../.github/workflows/test.yml)在 macOS 上分开运行核心测试和窗口测试。窗口测试失败后上传 `build/e2e/` 下的日志和截图，保留 7 天。

## 安装包验收

按[开发指南](development.md#构建桌面应用)生成当前平台的安装包。使用独立的测试用户目录，先记录已有配置与词表内容。

1. macOS 校验 DMG，复制应用并检查签名。Windows 首次安装到自选目录，再次运行安装程序，检查沿用原目录、配置与词表。
2. 启动安装后的应用，在「设置 → 关于」核对版本和本地许可，从首页导出插件、复制安装指令，在「设置 → Agent 连接」检查服务状态。
3. 导入含重复词语的文章，执行分析并导出 PNG。更改分析设置后重启，确认配置与词表可用。
4. 在测试账户中验证卸载。Windows 构建工作流自动执行两次安装、配置和词典比对、资源检查与卸载。

```sh
hdiutil verify dist/installer/*.dmg
codesign --verify --deep --strict dist/wordkeep-app.app
```
