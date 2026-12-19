"""在整表编辑和两份文件的共同提交之间处理确认与冲突。"""

from collections.abc import Callable
from dataclasses import dataclass, replace
from enum import StrEnum

from wordkeep.application.settings.inputs import sync_inputs
from wordkeep.application.settings.preferences import Preferences
from wordkeep.application.settings.store import WordListChanged
from wordkeep.domain.analysis import AnalysisInputs
from wordkeep.domain.wordlists import Membership, WordListSnapshot
from wordkeep.domain.workspace import Workspace


class Decision(StrEnum):
    """整表保存时尚待用户确认的事项。"""

    MOVE = "move"
    CLEAN = "clean"


@dataclass(frozen=True, slots=True)
class Review:
    """整表编辑时需要确认的跨表移动和历史重复词。"""

    decision: Decision
    moves: frozenset[str]
    duplicates: frozenset[str]


class WordListEditor:
    """维护当前整表草稿，只有明确重新加载或保存成功才替换草稿。"""

    def __init__(
        self,
        workspace: Workspace,
        preferences: Preferences,
        kind: Membership,
        *,
        changed: Callable[[], None] | None = None,
    ) -> None:
        """读取两张表，展示去除历史冲突后的目标表。"""
        self._workspace = workspace
        self._changed = changed
        self._preferences = preferences
        self.kind = Membership(kind)
        self.review: Review | None = None
        self.reload()

    def reload(self) -> None:
        """放弃当前草稿并载入最新磁盘内容。"""
        self._install(self._sync())

    def _sync(self, lists: WordListSnapshot | None = None) -> WordListSnapshot:
        """同步分析条件，工作区版本变化时通知宿主刷新结果。"""
        before = self._workspace.revision
        try:
            return sync_inputs(self._workspace, self._preferences, lists).lists
        finally:
            if self._changed and before != self._workspace.revision:
                self._changed()

    def _install(self, base: WordListSnapshot) -> None:
        """保留原始快照供保存时检测冲突，用清理后的词表重置草稿与确认。"""
        self._text = base.cleaned.text(self.kind)
        self._base = base
        self.review = None

    @property
    def text(self) -> str:
        """返回编辑中的正文。"""
        return self._text

    @text.setter
    def text(self, value: str) -> None:
        """正文有变动时撤销针对上一份草稿的确认请求。"""
        if self._text != value:
            self.cancel()
            self._text = value

    @property
    def duplicate_count(self) -> int:
        """当前编辑基准中，保存时可一并清理的跨表重复词数。"""
        return len(self._base.duplicates)

    @property
    def dirty(self) -> bool:
        """判断编辑内容是否偏离打开时的有效词表。"""
        return self._text != self._base.cleaned.text(self.kind)

    def cancel(self) -> None:
        """取消本次确认，保留原始基准和草稿。"""
        self.review = None

    def save(self, *, confirm: bool = False) -> WordListSnapshot | None:
        """尝试保存整表，需要确认时返回 None 并设置 review。

        确认只允许移动词语或清理重复词。文件已改变时抛出 WordListChanged，
        保留本地编辑内容，调用 reload() 后按新的文件内容重新编辑。

        >>> from pathlib import Path
        >>> from tempfile import TemporaryDirectory
        >>> with TemporaryDirectory() as folder:
        ...     prefs, work = Preferences(Path(folder)), Workspace()
        ...     words = WordListEditor(work, prefs, Membership.DICTIONARY)
        ...     words.text = "拾言"
        ...     _ = words.save()
        ...     stop = WordListEditor(work, prefs, Membership.STOPWORDS)
        ...     stop.text = "拾言"
        ...     stop.save() is None
        ...     stop.review.decision is Decision.MOVE
        ...     result = stop.save(confirm=True)
        ...     result.dictionary, result.stopwords
        True
        True
        ('', '拾言')
        """
        if confirm and self.review is None:
            raise ValueError("没有待确认的修改")
        base = self._base
        after, moves = base.replace_list(self.kind, self.text)
        if not confirm and (moves or base.duplicates):
            self.review = Review(
                Decision.MOVE if moves else Decision.CLEAN, moves, base.duplicates
            )
            return None
        self.review = None
        try:
            self._preferences.word_lists.save(base, after)
        except WordListChanged as conflict:
            self._sync(conflict.current)
            raise
        self._install(after)
        self._sync(after)
        return after


def save_word_lists(
    workspace: Workspace,
    preferences: Preferences,
    before: AnalysisInputs,
    after: WordListSnapshot,
) -> None:
    """以工作区生效的分析条件为基准，一次提交全局词表或词频行的改动。"""
    if workspace.inputs != before:
        raise ValueError("请先分析当前内容。")
    # 先复核分析参数，两份词表由存储层在同一把锁内核对原文。
    if sync_inputs(workspace, preferences, before.lists) != before:
        raise ValueError("分析设置已更新，请重新分析。")
    try:
        preferences.word_lists.save(before.lists, after)
    except WordListChanged as conflict:
        sync_inputs(workspace, preferences, conflict.current)
        raise
    workspace.configure(replace(before, lists=after))
