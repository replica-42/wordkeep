"""在整表编辑和两份文件的共同提交之间处理确认与冲突。"""

from dataclasses import dataclass
from enum import StrEnum

from wordkeep.domain.wordlists import Membership, WordListSnapshot
from wordkeep.domain.workspace import Workspace
from wordkeep.infrastructure.preferences import Preferences
from wordkeep.infrastructure.wordlists import WordListChanged

from .workspace import sync_inputs


class Decision(StrEnum):
    """整表保存时尚待用户确认的事项。"""

    OVERWRITE = "overwrite"
    MOVE = "move"
    CLEAN = "clean"


@dataclass(frozen=True, slots=True)
class Review:
    """一次确认所对应的文件快照和将受影响的词语。"""

    decision: Decision
    base: WordListSnapshot
    moves: frozenset[str] = frozenset()


class WordListEditor:
    """维护当前整表草稿，只有明确重新加载或保存成功才替换草稿。"""

    def __init__(
        self, workspace: Workspace, preferences: Preferences, kind: Membership
    ) -> None:
        """读取两张表，展示去除历史冲突后的目标表。"""
        self._workspace = workspace
        self._preferences = preferences
        self.kind = Membership(kind)
        self.review: Review | None = None
        self.reload()

    def reload(self) -> None:
        """放弃当前草稿并载入最新磁盘内容。"""
        self._install(sync_inputs(self._workspace, self._preferences).lists)

    def _install(self, base: WordListSnapshot) -> None:
        self._text = base.cleaned.text(self.kind)
        self._base = base
        self.review = None

    @property
    def text(self) -> str:
        """返回编辑中的正文。"""
        return self._text

    @text.setter
    def text(self, value: str) -> None:
        if self._text != value:
            self.cancel()
            self._text = value

    @property
    def dirty(self) -> bool:
        """判断编辑内容是否偏离打开时的有效词表。"""
        return self._text != self._base.cleaned.text(self.kind)

    def cancel(self) -> None:
        """取消本次确认，保留原始基准和草稿。"""
        self.review = None

    def save(self, *, confirm: bool = False) -> WordListSnapshot | None:
        """尝试保存整表，需要确认时返回 None 并设置 review。

        一次确认只对当前提示有效。覆盖磁盘版本后若还需移动词语，
        先返回新的移动提示。最终写入仍在锁内重新核对两份文件。
        """
        review = self.review
        if confirm and review is None:
            raise ValueError("没有待确认的修改")
        if review is not None and not confirm:
            return None
        base = review.base if review else self._base
        after, moves = base.replace_list(self.kind, self.text)
        if (moves or base.duplicates) and (
            not review or review.decision == Decision.OVERWRITE
        ):
            self.review = Review(
                Decision.MOVE if moves else Decision.CLEAN, base, moves
            )
            return None
        try:
            self._preferences.word_lists.save(base, after)
        except WordListChanged as conflict:
            self.review = Review(Decision.OVERWRITE, conflict.current)
            sync_inputs(self._workspace, self._preferences, conflict.current)
            return None
        self._install(after)
        sync_inputs(self._workspace, self._preferences, after)
        return after


def save_edits(workspace: Workspace, preferences: Preferences) -> WordListSnapshot:
    """提交词频表草稿，冲突时更新分析条件并保留草稿以便重算后再次确认。"""
    edits = workspace.edits
    before, after = edits.prepare()
    # 确认时以分析使用的词表为基准，词表本身仍交给锁内比较。
    inputs = workspace.inputs
    if inputs is None:
        raise ValueError("请先读取分析设置")
    current = sync_inputs(workspace, preferences, inputs.lists)
    display = workspace.display
    original = display.request.inputs if display else inputs
    if (current.config, current.batch_size) != (original.config, original.batch_size):
        raise ValueError("分析设置已更新，请重新分析后再确认。")
    try:
        preferences.word_lists.save(before, after)
    except WordListChanged as conflict:
        sync_inputs(workspace, preferences, conflict.current)
        raise
    edits.discard()
    edits.rebase(after)
    sync_inputs(workspace, preferences, after)
    return after
