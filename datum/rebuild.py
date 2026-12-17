"""Keeps the part up to date in the background, so the window never freezes."""

import time

from PySide6.QtCore import QCoreApplication, QObject, QThread, Signal, Slot

from datum.build import Result
from datum.engine import Cancelled, Engine


class _Worker(QObject):
    finished = Signal(object, object, object)  # steps, result (None if cancelled), measurements

    def __init__(self, cancelled):
        super().__init__()
        self._cancelled = cancelled
        self.engine = Engine()

    @Slot()
    def warm_up(self) -> None:
        self.engine.start()  # takes a second or two, so do it before it's needed

    @Slot(object)
    def build(self, steps) -> None:
        try:
            result, size = self.engine.build(steps, self._cancelled)
        except Cancelled:
            result, size = None, None
        except Exception as error:
            last = steps[-1].id if steps else None
            result, size = Result(None, last, f"This shape couldn't be made. ({error})"), None
        self.finished.emit(steps, result, size)

    @Slot()
    def stop(self) -> None:
        self.engine.stop()


class Rebuilder(QObject):
    """Always works on the newest steps next, and skips any it has no time for."""

    PATIENCE = 8  # seconds before something newer may interrupt a slow rebuild

    ready = Signal(object, object)  # result, measurements
    _start = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._thread = QThread()
        self._worker = _Worker(self._should_cancel)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.warm_up)
        self._thread.finished.connect(self._worker.stop)
        self._start.connect(self._worker.build)
        self._worker.finished.connect(self._on_finished)
        self._wanted = None
        self._working_on = None
        self._since = 0.0
        self._stopping = False
        self._ignore = False
        self._thread.start()
        QCoreApplication.instance().aboutToQuit.connect(self.stop)

    @property
    def busy(self) -> bool:
        return self._working_on is not None

    def ask(self, steps, new_design=False) -> None:
        """A new design doesn't want to see what the old one is still working on."""
        self._wanted = steps
        self._ignore = self._ignore or (new_design and self.busy)
        if not self.busy:
            self._next()

    def _should_cancel(self) -> bool:
        slow = time.monotonic() - self._since > self.PATIENCE
        return self._stopping or (self._wanted is not None and slow)

    def _next(self) -> None:
        self._since = time.monotonic()
        self._working_on, self._wanted = self._wanted, None
        self._start.emit(self._working_on)

    def _on_finished(self, steps, result, size) -> None:
        self._working_on = None
        if self._stopping:
            return
        show, self._ignore = result is not None and not self._ignore, False
        if self._wanted is not None and (not show or self._wanted != steps):
            self._next()
        self._wanted = None
        # Shown even when something newer is on the way, so the part keeps moving
        # while someone holds down an arrow on a size.
        if show:
            self.ready.emit(result, size)

    def stop(self) -> None:
        self._stopping = True
        self._thread.quit()
        self._thread.wait()
