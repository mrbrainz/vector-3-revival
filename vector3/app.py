"""Starts the app:  .venv/bin/python -m vector3.app"""
import fcntl
import os
import signal
import sys
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QMessageBox

from . import bed_height, preferences, style
from .bed_height import HeightProblem
from .window import MainWindow
from .worker import PrinterWorker

IMPROVED = ("The app has better settings for PrusaSlicer. Your bed height in them is the same. To use them, "
            "open Set up PrusaSlicer, under Settings.")
# The packed app has no folder of its own to write in: see tools/make_download.py.
LOGS = Path(os.environ.get("VECTOR3_LOGS") or Path(__file__).resolve().parents[1] / "logs")


def lock_file():
    # One per person, not per copy of the code: two copies must not use one printer.
    return Path.home() / "Library" / "Application Support" / "Vector 3" / "app.lock"


def only_copy(path):
    """An open file to hold on to, or None if the app is already running.

    The Mac releases the lock by itself when the app ends, even in a crash.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    held = open(path, "w")
    try:
        fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        held.close()
        return None
    return held


def opened():
    """Vector 3.app hears that a window is there, or was: see tools/make_mac_app.py."""
    waiting = os.environ.pop("VECTOR3_OPENING", "")
    if waiting:
        try:
            os.unlink(waiting)
        except OSError:
            pass


def say_already_running():
    QMessageBox.warning(None, "Vector 3", "Vector 3 is already open. Use the window that is "
                        "already there: two copies must not control one printer.")


def say_bad_height(problem):
    QMessageBox.critical(None, "Vector 3", f"Vector 3 cannot open, because it would not know how "
                         f"close the bed is to the nozzle.\n\n{problem}")


def refresh_profile(window):
    """The project may have a better template since last time. The app works without it."""
    try:
        if bed_height.refresh_profile(window.worker.limits.usual_z_bottom):
            window.notice.say(IMPROVED)
            window.slicer.call_for()
    except (HeightProblem, OSError) as problem:
        window.notice.say(f"The slicer profile could not be made: {problem}")


def main():
    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setApplicationName("Vector 3")
    app.setWindowIcon(style.app_icon())
    # Held until the program has really ended, which can be a little after the
    # window goes: a failed heat-off may still be trying to reach the printer.
    global _held
    _held = only_copy(lock_file())
    if _held is None:
        say_already_running()
        opened()
        return 1
    try:
        bed_height.adopt_old()
        worker = PrinterWorker(log_dir=LOGS)
    except (HeightProblem, OSError) as problem:
        say_bad_height(problem)
        opened()
        return 1
    window = MainWindow(worker)
    refresh_profile(window)
    # Ctrl+C and "kill" close the window the safe way too, and never ask. Python only
    # notices them while it is running, hence the timer.
    for each in (signal.SIGINT, signal.SIGTERM):
        signal.signal(each, lambda *_: window.close_without_asking())
    wake = QTimer(interval=200)
    wake.timeout.connect(lambda: None)
    wake.start()
    try:
        window.show()
        QTimer.singleShot(0, opened)
        if preferences.connect_at_start():
            window.connection.connect_at_start()
        return app.exec()
    finally:
        worker.finish()                 # heaters off first, if closing did not do it
        window.connection.close_port()


if __name__ == "__main__":
    sys.exit(main())
