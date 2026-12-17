"""Help > Check for updates."""

import subprocess
import sys

from PySide6.QtCore import QObject, Qt, QThread, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QMessageBox, QProgressDialog

from datum import __version__, update


class _Job(QThread):
    """Runs one slow thing without freezing the window."""

    worked = Signal(object)
    failed = Signal(str)

    def __init__(self, job, parent):
        super().__init__(parent)
        self._job = job

    def run(self):
        try:
            self.worked.emit(self._job())
        except update.Cancelled:
            pass
        except update.UpdateError as error:
            self.failed.emit(str(error))
        except Exception as error:
            self.failed.emit(f"Something unexpected went wrong: {error}")


class Updater(QObject):
    progressed = Signal(int, int)

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self._job = None
        self._box = None
        self._stop = False
        self.progressed.connect(self._show_progress)

    def _start(self, job, done, message) -> None:
        self._stop = False
        self._box = QProgressDialog(message, "Cancel", 0, 0, self.window)
        self._box.setWindowTitle("Datum")
        self._box.setWindowModality(Qt.WindowModality.WindowModal)
        self._box.setAutoClose(False)
        self._box.setAutoReset(False)
        self._box.canceled.connect(self._cancel)
        self._job = _Job(job, self)
        self._job.worked.connect(lambda result: self._finish(done, result))
        self._job.failed.connect(lambda text: self._finish(self._say, text))
        self._box.show()
        self._job.start()

    def _cancel(self) -> None:
        self._stop = True

    def _finish(self, then, result) -> None:
        stopped = self._stop
        self._job.wait()
        self._box.canceled.disconnect()
        self._box.close()
        self._box.deleteLater()
        if not stopped:
            then(result)

    def stop(self) -> None:
        """Called when Datum closes."""
        self._stop = True
        if self._job is not None and self._job.isRunning():
            self._job.wait(25000)

    def _say(self, text) -> None:
        QMessageBox.information(self.window, "Datum", text)

    def _show_progress(self, done, total) -> None:
        if self._stop or not total:
            return
        self._box.setMaximum(1000)
        self._box.setValue(int(done * 1000 / total))

    def check(self) -> None:
        if self._job is not None and self._job.isRunning():
            return
        self._start(lambda: update.find_newer(__version__), self._found, "Looking for updates...")

    def _found(self, release) -> None:
        if release is None:
            self._say(f"You have the newest version, Datum {__version__}.")
            return
        box = QMessageBox(self.window)
        box.setWindowTitle("Datum")
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(f"Datum {release.version} is ready. You have {__version__}.")
        box.setInformativeText(release.notes[:1500])
        # Only the installed Windows program can replace itself.
        can_install = sys.platform == "win32" and getattr(sys, "frozen", False)
        yes = box.addButton(
            "Update now" if can_install else "Open the download page",
            QMessageBox.ButtonRole.AcceptRole,
        )
        box.addButton("Later", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is not yes:
            return
        if not can_install:
            QDesktopServices.openUrl(QUrl(update.PAGE))
            return
        self._start(
            lambda: update.download(release, self.progressed.emit, lambda: self._stop),
            self._install,
            f"Downloading Datum {release.version}...",
        )

    def _install(self, installer) -> None:
        # Closing offers to save the design first. Cancel there means don't update.
        if not self.window.close():
            return
        subprocess.Popen([str(installer), "/SILENT", "/NORESTART", "/UPDATE"])
