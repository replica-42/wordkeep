"""恢复工作区并为其组装独立的任务执行器和各功能命令。"""

import logging
from concurrent.futures import Executor
from dataclasses import replace

from wordkeep.application.analysis import AnalysisCommands
from wordkeep.application.cloud import CloudCommands, WorkspaceStore, render_mask
from wordkeep.application.settings import Preferences, sync_inputs
from wordkeep.application.sources import SourceCommands
from wordkeep.application.tasks import Dispatch, TaskRunner
from wordkeep.domain.cloud import Layout
from wordkeep.domain.workspace import Workspace
from wordkeep.engines.analysis import AnalysisRunner

logger = logging.getLogger(__name__)


def open_workspace(preferences: Preferences) -> Workspace:
    """从原用户目录恢复排版和词表，每个工作区使用独立缓存。"""
    saved = WorkspaceStore(preferences.profile).read()
    settings = saved.cloud
    if settings.font_path and not settings.font_path.is_file():
        settings = replace(settings, font_path=None)
    mask = None
    if saved.mask is not None:
        try:
            mask = render_mask(saved.mask)
        except (ValueError, OSError) as exc:
            logger.warning("无法恢复文字蒙版：%s", exc)
    workspace = Workspace(layout=Layout(settings, mask))
    sync_inputs(workspace, preferences)
    return workspace


class Workbench:
    """把命令绑定到同一个工作区和任务执行器。"""

    def __init__(
        self,
        preferences: Preferences,
        runner: AnalysisRunner | None,
        dispatch: Dispatch | None,
        executor: Executor | None,
    ) -> None:
        """每个工作台各自持有运行器，允许宿主提供执行与线程投递方式。"""
        if runner is None:
            from wordkeep.engines.analysis import HanLPAnnotator

            runner = AnalysisRunner(HanLPAnnotator)
        self.preferences = preferences
        self.workspace = open_workspace(preferences)
        self.jobs = TaskRunner(
            workspace_id=self.workspace.revision.workspace_id,
            dispatch=dispatch,
            executor=executor,
        )
        self.sources = SourceCommands(self.workspace, self.jobs)
        self.analysis = AnalysisCommands(self.workspace, preferences, self.jobs, runner)
        self.cloud = CloudCommands(
            self.workspace, WorkspaceStore(preferences.profile), self.jobs
        )
