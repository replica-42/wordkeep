"""组织工作台操作，协调计算引擎、领域状态和本地资源。

导入
    imports.import_kind(paths) 判断输入是带日期的记录还是普通文章。
    read_records(path) 按行号补齐标识，返回按时间倒序排列的 Record 元组。
    read_articles(paths, current, cancel, progress) 对照已有文章返回 Batch。
    进度用当前文件序号和总数表示。调用方确认后通过 Batch.merge 合并选中项。

工作区
    preferences.Preferences(profile=None) 默认使用系统用户目录，可显式指定
    其他目录。inputs() 组合筛选参数和词表，返回 AnalysisInputs。
    workspace.open_workspace(preferences) 从用户配置、词表和排版偏好恢复
    一个独立的 Workspace。sync_inputs 刷新分析条件，apply_resources 在字体
    与配色列表就绪后补齐默认选项。
    layout.SavedLayout.capture(workspace) 截取可持久化的排版设置。
    WorkspaceStore.read() 和 save() 按分区读取和保存，read_mask(path)
    将图片原始字节与尺寸组装为本次会话的蒙版。

词表
    wordlists.WordListEditor 保存整表草稿。save() 返回已保存的词表快照，
    需要确认时返回 None 并设置 review。save_edits 提交词频表中的批量修改。
    wordlist_store.WordListStore 在原文与 WordListSnapshot 之间转换，
    保存基准过期时通过 WordListChanged.current 返回最新快照。

蒙版预览
    mask_preview.preview_mask 接收蒙版字节、首选字体、候选字体和调色盘，
    返回 PNG 字节，无法排版时返回 None。每个工作台持有一个独立的
    layout_cache.MaskLayoutCache。只改变配色时复用上一次预览布局。

示例
    在临时目录中打开工作区，读取文件并按默认选择导入。

    >>> from pathlib import Path
    >>> from tempfile import TemporaryDirectory
    >>> from threading import Event
    >>> from wordkeep.application.imports import read_articles
    >>> from wordkeep.application.preferences import Preferences
    >>> from wordkeep.application.workspace import open_workspace
    >>> with TemporaryDirectory() as folder:
    ...     path = Path(folder) / "随笔.txt"
    ...     _ = path.write_text("清晨读书。", encoding="utf-8")
    ...     work = open_workspace(Preferences(Path(folder) / "profile"))
    ...     batch = read_articles([path], work.articles, Event(), print)
    ...     work.replace_articles(batch.merge((), batch.selected))
    ...     work.request().posts[0].text
    1 1
    '清晨读书。'
"""
