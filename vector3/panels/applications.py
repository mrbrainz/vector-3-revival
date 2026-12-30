"""Puts Vector 3.app in the person's own Applications folder. tools/make_mac_app.py does the work.

That one draws an icon and runs the Mac's own tools, which takes a few seconds. So it runs as a
program of its own, and Stop and the window never wait for it.
"""
import os
import subprocess
import sys
import threading
from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QGroupBox, QHBoxLayout, QPushButton, QVBoxLayout

from .. import places
from .connection import label
from .guide import show_in_finder

ROOT = Path(__file__).resolve().parents[2]
MAKER = ROOT / "tools" / "make_mac_app.py"
FOLDER = Path.home() / "Applications"           # the person's own: it needs no password
PATIENCE = 120                                  # seconds

DONE, ANOTHER, FAILED = "done", "another", "failed"
WHAT_IT_DOES = ("Then you open it by its icon, without a Terminal window. Keep the project folder where it "
                "is: the app still needs it.")
THERE = "the Applications folder of your home folder"     # the one at the side in Finder is another
WORDS = {
    DONE: f"Vector 3 is in {THERE} now. Close this window and open it from there.",
    ANOTHER: (f"There is another Vector 3.app in {THERE} already. It was left alone, and nothing has "
              "changed."),
    FAILED: (f"Vector 3 could not be put in {THERE}. The disk may be full, or that folder may be "
             "locked."),
}
BUSY = "Putting it there. This takes a few seconds."
HEAT = "Wait until the heat is off."


def is_of_use():
    """Not if the app was opened by its icon. Nor in the download that has everything inside it:
    that one has no tools folder. Nor in a second copy of the project, made with "git worktree":
    it would take the real one's place."""
    return (sys.platform == "darwin" and not os.environ.get("VECTOR3_APP") and MAKER.is_file()
            and not (ROOT / ".git").is_file())


def put_there():
    """On a thread of its own. Returns DONE, ANOTHER or FAILED."""
    try:
        made = subprocess.run([sys.executable, str(MAKER), str(FOLDER)], stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, timeout=PATIENCE,
                              env={**os.environ, "QT_QPA_PLATFORM": "offscreen"})     # no second icon in the Dock
    except (OSError, subprocess.SubprocessError):
        return FAILED
    if made.returncode == 0:
        return DONE
    print(made.stderr, file=sys.stderr)         # for app.log, or the Terminal window
    return ANOTHER if made.stderr.startswith("There is another Vector 3.app") else FAILED


class ApplicationsPanel(QGroupBox):
    _ended = Signal(str)

    def __init__(self, worker):
        super().__init__("Put Vector 3 in your Applications folder")
        self._worker, self._busy, self._how = worker, False, ""
        self.what = label()
        self.what.setText(WHAT_IT_DOES)
        self.button = QPushButton("Put it there")
        self.button.clicked.connect(self._put)
        self.show_it = QPushButton("Show it in Finder")
        self.show_it.clicked.connect(lambda: show_in_finder(FOLDER / "Vector 3.app"))
        self.said = label("strong")
        row = QHBoxLayout()
        row.addWidget(self.button)
        row.addWidget(self.show_it)
        row.addStretch()
        column = QVBoxLayout(self)
        column.addWidget(self.what)
        column.addLayout(row)
        column.addWidget(self.said)
        self._ended.connect(self._show_end)
        for news in (worker.state_changed, worker.reading, worker.busy_changed, worker.claimed, worker.stopped):
            news.connect(self._refresh)
        self.setVisible(is_of_use())
        self._refresh()

    def _why_not(self):
        """Nothing that takes the Mac's time during a print, or while something is hot."""
        worker = self._worker
        if worker.in_the_way():
            return worker.in_the_way()
        return HEAT if worker.link.gate.state.heating or worker.retrying else ""

    def _refresh(self, *_):
        if self.isHidden():
            return
        why_not = self._why_not()
        self.button.setEnabled(not self._busy and not why_not)
        self.button.setVisible(self._how != DONE)
        self.show_it.setVisible(self._how == DONE)
        words = BUSY if self._busy else WORDS.get(self._how) or why_not
        self.said.setText(words)
        self.said.setVisible(bool(words))

    def _put(self):
        if self._busy or self._why_not():
            self._refresh()
            return
        self._busy, self._how = True, ""
        self._refresh()

        def run():
            how = put_there()
            try:
                self._ended.emit(how)
            except RuntimeError:
                pass                            # the window is already gone
        threading.Thread(target=run, name="Applications", daemon=True).start()

    def _show_end(self, how):
        self._busy, self._how = False, how
        self._refresh()


PANEL, ORDER, PLACE = ApplicationsPanel, 95, places.SETTINGS
