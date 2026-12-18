"""Results of workbench commands. Handles live only as long as their callers."""

from enum import StrEnum

from PySide6.QtCore import QObject, Signal


class Status(StrEnum):
    SUCCEEDED = "succeeded"
    RUNNING = "running"
    CANCELLING = "cancelling"
    CANCELLED = "cancelled"
    WAITING = "waiting"
    BLOCKED = "blocked"
    FAILED = "failed"


class Reason(StrEnum):
    CLOSING = "closing"
    BUSY = "busy"
    SETTINGS = "settings"
    DIALOG = "dialog"
    EDITING = "editing"
    IMPORT_REVIEW = "import_review"
    CONFIRM_REPLACE = "confirm_replace"
    CONFIRM_WORDS = "confirm_words"
    CONFIRM_SETTINGS = "confirm_settings"
    NO_SOURCE = "no_source"
    INVALID_PERIOD = "invalid_period"
    EMPTY_SCOPE = "empty_scope"
    NO_ANALYSIS = "no_analysis"
    STALE_ANALYSIS = "stale_analysis"
    NO_TERMS = "no_terms"
    NO_FONT = "no_font"
    NO_OUTPUT = "no_output"
    STALE_OUTPUT = "stale_output"
    REVISION_CHANGED = "revision_changed"
    INVALID_ARGUMENT = "invalid_argument"
    NOT_CANCELLABLE = "not_cancellable"


class Operation(QObject):
    """One command, including asynchronous work and any import confirmation."""

    changed = Signal()

    def __init__(
        self,
        status: Status = Status.SUCCEEDED,
        *,
        task_id: int | None = None,
        kind: str = "",
        reason: Reason | None = None,
        error: str = "",
    ) -> None:
        super().__init__()
        self.task_id = task_id
        self.kind = kind
        self.status = status
        self.reason = reason
        self.error = error

    @classmethod
    def blocked(cls, reason: Reason) -> Operation:
        return cls(Status.BLOCKED, reason=reason)

    @classmethod
    def failed(cls, message: str) -> Operation:
        return cls(Status.FAILED, error=message)

    @property
    def done(self) -> bool:
        return self.status not in (Status.RUNNING, Status.CANCELLING, Status.WAITING)

    def _update(
        self, status: Status, reason: Reason | None = None, error: str = ""
    ) -> None:
        self.status, self.reason, self.error = status, reason, error
        self.changed.emit()
