"""把本地配置和词表同步到工作区的分析条件。"""

from wordkeep.application.settings.preferences import Preferences
from wordkeep.domain.analysis import AnalysisInputs
from wordkeep.domain.wordlists import WordListSnapshot
from wordkeep.domain.workspace import Workspace


def sync_inputs(
    workspace: Workspace,
    preferences: Preferences,
    lists: WordListSnapshot | None = None,
) -> AnalysisInputs:
    """载入当前分析条件，读取失败时使旧结果失效并向调用方报告原始错误。"""
    try:
        inputs = preferences.inputs(lists)
    except OSError, ValueError:
        workspace.configure(None)
        raise
    workspace.configure(inputs)
    return inputs
