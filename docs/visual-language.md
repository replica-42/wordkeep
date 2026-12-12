# 拾言桌面端视觉语言规约

拾言沿用[年度回顾](usage/images/05-annual-review.png)的宋体标题、深绿重点和浅灰绿底色。工作台以查词、读原文和成图为主，表格保持紧凑，长文留出行距，作品保留自己的字体和配色。

本规约用于 Qt Quick 界面的开发、评审和回归检查。共用值由 [Theme.qml](../wordkeep-qt/src/wordkeep_qt/qml/Theme.qml) 统一定义。下表省略 `Theme.` 前缀，尺寸使用 Qt 逻辑像素，导出图片使用实际像素。

## 布局与层次

- [工作台](usage/images/01-analysis.png)默认 1440 × 1000，最小 900 × 660。左栏初始占可用宽度的 43%，负责筛选、词频和原文。右栏负责预览、排版和年度回顾。保留用户调整后的分栏比例。
- 用标题、间距和 1 px 分隔线划分区域。相邻控件通常间隔 8 px，紧密关联的控件用 4 px。预览区用浅灰绿衬底和白色画布，画布按实际宽高比居中。
- 工具栏高 44 px（`toolbarHeight`），常规控件高 32 px（`controlHeight`），圆角 4 px（`controlRadius`），按钮图标 16 px。词频行高 31 px，表头与内容按列对齐、垂直居中。批量操作区与表头之间保留间距和分隔线。
- 右栏宽度 ≤ 620 px 时，把最多词数和导出倍率收进「更多排版」。博文列表宽度 < 420 px 时，日期移到正文上方。原文阅读始终采用上下排布。
- 每组操作突出一个下一步。用 [ActionButton.qml](../wordkeep-qt/src/wordkeep_qt/qml/ActionButton.qml) 的 `primary` 切换主次。成图前突出「生成词云」，成图后突出「导出 PNG…」，「换个布局」降为次要操作。按钮键盘焦点用 2 px 描边，图标按钮保留可访问名称。

## 字体与字号

操作控件继承 Qt 系统界面字体，便于扫读数字、表格和菜单。标题、例句、博文和年度叙述使用阅读字体。QML 绑定 `readingFamily`，Python 绘制时使用 [annual.py](../wordkeep-qt/src/wordkeep_qt/annual.py) 的 `reading_font()`。按顺序选用 Songti SC、Noto Serif CJK SC、SimSun、Georgia，最后回退到 `serif`。

| 用途 | 字号 | 样式 |
| --- | --- | --- |
| 日期、表头、辅助信息、底部状态 | `metaSize` 12 | 系统字体，常规字重 |
| 按钮、输入、词频行、菜单 | `textSize` 13 | 系统字体，主按钮半粗体 |
| 博文列表和例句 | `bodySize` 14 | 阅读字体，行高 132% |
| 原文阅读 | `readingSize` 16、`readingTitleSize` 24 | 正文行高 140%，标题加粗 |
| 设置分组、预览与排版标题 | `sectionSize` 16、`titleSize` 20 | 阅读字体，深绿 |
| 年度回顾 | `annualSectionSize` 23 | 章节标题加粗。年份标题随窗口宽度取 30–46 px，叙述取 18–25 px，行高 170% |

首屏提问在 22–40 px 之间随栏宽调整。长文保留换行。原文命中词用浅绿底、深绿字和 600 字重标出，具体富文本样式见 [review.py](../wordkeep-qt/src/wordkeep_qt/review.py)。

## 界面配色

颜色按用途取用。六位色值采用 `#RRGGBB`，八位色值采用 Qt 的 `#AARRGGBB`，前两位是透明度通道。

| 用途 | 主题属性和色值 | 用法 |
| --- | --- | --- |
| 工作区 | `surface` #f8f9f6、`paper` #ffffff、`mat` #e8ede7 | 窗口底色、输入区与画布、预览衬底 |
| 文字 | `ink` #232d29、`muted` #606e65 | 正文、日期与辅助信息 |
| 品牌与操作 | `green` #28573f、`darkGreen` #1c432e | 标题、主按钮、当前页签。深色用于主按钮悬停及重点文字 |
| 边界 | `border` #9dad9f、`line` #d3ddd6、`faint` #e3e9e3 | 控件轮廓、区域分隔、列表行线 |
| 交互 | `hover` #e8efeb、`selection` #e0eee2、`disabled` #e9eeeb | 悬停、选中、禁用 |
| 分析需更新 | `notice` #f0f2e8、`noticeInk` #5f6342 | 左栏原因提示的底色与文字 |
| 暖色强调 | `warm` #92522d | 待更新的预览、主按钮焦点、年度关键词的局部强调 |
| 错误与危险操作 | `error` #963d35、`errorSurface` #f9ede9、`errorBorder` #bb8078 | 错误文字、提示底色、边框 |
| 弹层 | `modalScrim` #60152b21、`dropOverlay` #f0f4f8f3、`menuShadow` #0c163827 | 模态遮罩、拖入文件覆盖层、菜单阴影 |
| 年度图表 | `hourBar` #7b9581、`hourEmpty` #b7c7bd、`monthDisabled` #a2b1a9 | 有博文的时段、空时段、不可选月份 |

### 内容与成品

- 日历热力图从少到多依次用 #e7eeeb、#d2ddc8、#aec6a8、#72957a、#386348。图例和日期格共用 `annual.py` 的 `HEAT_COLORS`。点选日期或时段时，同时显示所选范围的文字。
- [词云](usage/images/02-word-cloud.png)使用所选字体和 Matplotlib 原始调色盘，默认 `ocean`。字号依据出现次数，单独换色保留字词位置、方向和字号。预览缩放只改变查看比例，导出倍率决定输出像素。
- [分享卡](usage/images/06-share-card.png)按 900 × 1350 px 绘制。纸纹、插画和暖色摘句装饰留在成品内，编辑区沿用工作台控件。标题 64 px、叙述 39 px、摘句 31 px，预览与导出共用 `annual.py` 的 `render_card()`。

## 文案与状态

一个信息只在最有用的位置显示。文件栏的「共 212 篇」指整个文件，按钮的「分析 148 篇」指本次范围。词频表统一使用「出现次数」「博文数」。点博文数进入原文，右栏保留画布。预览标题旁显示实际成图尺寸，目标尺寸与画布和成图都不同时才单列。

普通文章使用相同的双栏和词频表。单篇保留「出现次数」，多篇增加「文章数」。文件名和相对路径分两行显示，路径用辅助字号。批量导入清单临时占用左栏，右栏保留当前预览。追加、更新正文或移除后，左栏提示本次变更和待分析篇数，旧图用「上次成图 · N 篇」标明来源。

- 写清操作的对象与范围。[改词确认](usage/images/07-word-edits.png)用「撤销此项」和「全部撤销」。设置先列「最少出现次数」，再列「每批处理句数」。
- 保留影响判断的信息。蒙版用「配色示例 · 内置样例词」标明来源，生成按钮指出将使用自己的词。年度回顾保留再点同一时段回到全年的说明。
- [文字蒙版](usage/images/03-text-mask.png)采用手动预览。首次打开显示「在此预览文字轮廓」。预览中或预览后修改字形，清空旧图并禁用应用，提示「字形已更改，请重新预览」。新预览成功后恢复应用。

### 状态栏的判定顺序

[TaskRunner](../wordkeep-qt/src/wordkeep_qt/tasks.py) 按下表从上到下取第一个满足条件的状态。[工作台](../wordkeep-qt/src/wordkeep_qt/controller.py)传入当前页适用的提示，QML 读取 `statusKind` 和 `status`。仅短时反馈使用计时器。

| 状态 | 触发条件 | 显示与退出 |
| --- | --- | --- |
| `cancelling` | 任务已收到取消请求 | 等待任务结束，停止刷新进度并隐藏取消按钮 |
| `running` | 前台任务正在执行 | 显示当前阶段和可用进度。新任务清除上次短时反馈 |
| `error` | 有待处理错误 | 错误条承载详情，底栏留空。关闭后重新判断当前状态 |
| `notice` | 操作产生短时反馈 | 一般反馈 3 秒，同一批博文重算后的词频变化 8 秒。新反馈替换旧反馈并重新计时 |
| `stale` | 词云页的分析有效，成图与当前排版不匹配 | 说明变更并提示重新生成。恢复原参数或生成新图后解除 |
| `idle` | 以上均不满足 | 底栏留空，保持工作区高度稳定 |

切换时段、结果页、进入设置或修改排版时清除之前的短时反馈。分析过期的原因显示在左栏。成图过期提示、PNG 和按字 ZIP 的导出条件共用 [CloudStudio.output_status](../wordkeep-qt/src/wordkeep_qt/studio.py)。只改变倍率时写出目标倍率，例如「导出倍率已改为 2 倍，请重新生成词云。」

## 变更与验收

1. 先复用主题属性和现有控件。新增共用色值、字号或尺寸时，在同一次改动中更新 `Theme.qml`、本规约和相关组件。修改阅读字体或绿色时，一并检查 Python 生成的富文本、图表与分享卡。
2. 在 900 × 660 和 1440 × 1000 下检查表头、长文件名、分栏、键盘焦点和主操作。用中文和中英文混排博文核对换行、日期与命中高亮。
3. 验证分析后手动成图、改倍率再恢复、蒙版修改后重新预览、错误关闭和取消任务。检查提示、预览与导出按钮同步。使用指南涉及的界面变化同步更新[截图](usage/Usage.md)。
4. 在 `wordkeep-qt` 目录运行 `uv run --no-sync python -m unittest discover -s tests`。状态规则见 [test_analysis.py](../wordkeep-qt/tests/test_analysis.py)，实际控件和交互见 [test_qml.py](../wordkeep-qt/tests/test_qml.py)。
