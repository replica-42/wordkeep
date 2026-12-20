# 测试指南

先按[从源码运行](../README.md#从源码运行)准备根目录环境、ExecuTorch 和本地模型。真实窗口流程在临时用户目录运行，阅读区使用内置思源宋体 CN，词云与文字蒙版使用系统字体或指定的字体文件。以下命令均在仓库根目录运行。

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
| `tests/qt/test_quick.py` | Qt Quick 组件交互、弹窗、鼠标与键盘操作 |
| `tests/qt` | 上述组件及桌面启动、窗口与工作台同步、文档、词表、设置和 MCP 连接 |
| `tests/e2e` | 从用户入口验证原文检索、分析成图、任务取消、持久化和 MCP 协作等主流程 |
| `tests/tools` | 模型准备、打包文件清单、安装标识与许可 |

## 验证本机 MCP 连接

使用真实助手时，按[江边手记试用步骤](../agent-eval/README.md)逐条发送提示。三个素材文件可验证全文切换、词频单选与多选、词表预查、时间筛选、蒙版和换色后导出。另有[结果核对表](../agent-eval/expected.md)。

`uv run --no-sync python -m pytest -q tests/agent tests/qt/test_agent.py tests/e2e/test_agent.py` 使用临时配置目录和系统分配的本机端口，需要允许绑定 `127.0.0.1`。测试通过 MCP Python SDK 发起真实 HTTP 请求。[窗口集成测试](../tests/qt/test_agent.py)检查服务启停、端口冲突与切换、安装包导出、复制指令、设置和文档的双向同步。[端到端测试](../tests/e2e/test_agent.py)通过客户端导入、分析、生成词云，在窗口换色后核对版本冲突和导出图像，重开窗口再核对版本。

## 选择桌面测试层次

- **组件交互**放在 [tests/qt/qml](../tests/qt/qml/)。`tst_*.qml` 由 pytest 按文件收集，每个文件在独立进程中使用 Qt Quick Test，加载正式组件和临时工作台。用 `mouseClick`、`keyClick` 操作，用 `SignalSpy` 检查实际收到的信号及参数，用 `tryCompare` 检查属性变化。布局影响点击位置时，先用 `waitForPolish` 确认布局已更新。
- **窗口集成**放在 [tests/qt](../tests/qt/)。通过工作台命令准备前置状态，验证 Qt 与命令、持久化或 MCP 的联动。pytest-qt 和 [测试驱动](../tests/qt/ui.py) 共用一个 `QGuiApplication`。发起异步操作前先订阅对应信号。对跨对象状态使用 `ui.wait`，`ui.ready()` 等待工作台退出忙碌状态并交付当前预览。[蒙版预览测试](../tests/qt/test_mask_previews.py)用事件控制结果返回顺序，用 `studio.previews.drained` 和子进程号核对回收情况。
- **完整工作流**放在 [tests/e2e](../tests/e2e/)。覆盖原文查找与逐处跳转、词云生成换色与导出、追加与移除、改词重算、文字蒙版与字形导出、年度回顾与分享、取消生成与关窗、设置跨进程恢复，以及 MCP 与界面交替操作。

超时只给未完成的操作设置退出上限。用例按信号、状态或输出内容判断结果。[同步规则检查](../tests/architecture/test_qt_waits.py)会报告 Python 和 QML 桌面测试中的固定延时调用。

以「关于 → 开源许可」为例，先单独核对本地许可文件和支持链接，再在紧凑、宽屏两种尺寸下验证按钮完整显示、鼠标点击、弹窗打开、正文切换和关闭。紧凑窗口还会模拟 Windows 离屏环境中较宽的版本信息，检查文字能否完整换行。可单独运行以下检查。

```sh
uv run --no-sync python -m pytest -v tests/qt/test_window.py -k 'local_licenses or about'
uv run --no-sync python -m pytest -v tests/qt/test_quick.py -k tst_settings
```

## 查看窗口操作

窗口默认离屏渲染，每条流程单独创建配置和输入文件。可见模式沿用相同的事件和状态条件。

```sh
WORDKEEP_E2E_VISIBLE=1 uv run --no-sync python -m pytest -v tests/e2e
WORDKEEP_E2E_SCREENSHOTS=1 uv run --no-sync python -m pytest -v tests/e2e -k recolor
```

PowerShell 可先运行 `$env:WORDKEEP_E2E_VISIBLE = "1"`，再执行测试命令。重启用例从旧版配置和两份词表开始，在窗口修改分析设置，启动新进程后核对分析参数、词表与日志级别。

## 排查桌面测试失败

`WORDKEEP_E2E_ARTIFACTS` 指定现场目录，默认是 `build/e2e/`。窗口失败时，查看场景目录下 `failure.log` 中的操作、坐标、状态和异常，以及 `failure.png` 中的画面。Qt Quick Test 按 QML 文件建立目录，在 `run.log` 中记录函数名、数据行和断言位置，按函数和数据行分别保存 `failure-*.png`。

[日常测试](../.github/workflows/test.yml)和[安装包构建](../.github/workflows/build.yml)在 Windows、macOS 上共用[桌面测试步骤](../.github/actions/test-desktop/action.yml)。日常测试还在 macOS 运行代码检查、核心测试和 doctest。桌面测试失败后，在 GitHub Actions 下载 `desktop-failures-<系统>-<运行次数>`，其中包括控制台日志 `run.log`、JUnit 报告 `results.xml` 和各场景现场，保留 7 天。

## 安装包验收

按[开发指南](development.md#构建桌面应用)生成当前平台的安装包。使用独立的测试用户目录，先记录已有配置与词表内容。

1. macOS 校验 DMG，复制应用并检查签名。Windows 首次安装到自选目录，再次运行安装程序，检查沿用原目录、配置与词表。
2. 启动安装后的应用，在「设置 → 关于」核对版本和本地许可，从首页导出插件、复制安装指令，在「设置 → Agent 连接」检查服务状态。
3. 导入含重复词语的文章，执行分析并导出 PNG。更改分析设置后重启，确认配置与词表可用。
4. 在测试账户中验证 Windows 卸载。默认保留个人数据。勾选「同时删除个人数据」后，检查确认页列出的用户目录已删除。Windows 构建工作流会在覆盖安装和静默卸载后分别比对分析设置、个人词典、停用词和 Agent 连接设置。

```sh
hdiutil verify dist/installer/*.dmg
codesign --verify --deep --strict dist/wordkeep-app.app
```
