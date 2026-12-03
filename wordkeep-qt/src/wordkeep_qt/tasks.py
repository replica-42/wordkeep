"""Run backend work off the GUI thread."""

from collections.abc import Callable
from threading import Event

from PySide6.QtCore import QObject, QRunnable, Signal
from wordkeep_backend.core.inference import check_cancelled


class JobSignals(QObject):
    finished = Signal(object, object)


class Job(QRunnable):
    def __init__(self, action: Callable[[Event], object]) -> None:
        super().__init__()
        self.action = action
        self.cancelled = Event()
        self.signals = JobSignals()

    def run(self) -> None:
        try:
            check_cancelled(self.cancelled)
            result = self.action(self.cancelled)
            check_cancelled(self.cancelled)
        except Exception as error:
            self.signals.finished.emit(None, error)
        else:
            self.signals.finished.emit(result, None)
