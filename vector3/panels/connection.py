"""What the printer is doing, and the button that connects to it.

Only the pretend printer is offered. The real one comes with ticket B07.
"""
from PySide6.QtWidgets import QGroupBox, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from .. import link as L
from ..fake_printer import FakePort

STATES = {
    L.DISCONNECTED: ("Not connected", "Press the button to start the pretend printer."),
    L.STARTING: ("Starting up", "The printer takes about 15 seconds to wake up."),
    L.READY: ("Connected", "Ready."),
    L.NOT_ANSWERING: ("Not answering", "Check that the hood is fully down."),
}


class ConnectionPanel(QGroupBox):
    def __init__(self, worker, make_port=FakePort):
        super().__init__("Printer")
        self._worker, self._make_port = worker, make_port
        self.port = None                # the pretend printer, once started
        self._state, self._doing = worker.link.state, ""

        self.heading = QLabel()
        font = self.heading.font()
        font.setPointSizeF(font.pointSizeF() * 1.6)
        font.setBold(True)
        self.heading.setFont(font)
        self.detail = QLabel()
        self.detail.setWordWrap(True)
        self.button = QPushButton("Start the pretend printer")
        self.button.clicked.connect(self.start)
        pretend = QLabel("This is a pretend printer, for practice. Nothing real will heat or move.")
        pretend.setWordWrap(True)

        words = QVBoxLayout()
        words.addWidget(self.heading)
        words.addWidget(self.detail)
        top = QHBoxLayout()
        top.addLayout(words, 1)
        top.addWidget(self.button)
        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(pretend)

        worker.state_changed.connect(self._show_state)
        worker.busy_changed.connect(self._show_doing)
        worker.stopped.connect(self._refresh)
        worker.closed.connect(self._refresh)
        self._refresh()

    def start(self):
        self.button.setEnabled(False)
        if self.port is None:
            self.port = self._make_port()
        self._worker.connect_to(self.port.path)

    def close_port(self):
        """Switch the pretend printer off. Finish the worker first."""
        if self.port is not None:
            self.port.close()
            self.port = None

    def _show_state(self, state):
        self._state = state
        self._refresh()

    def _show_doing(self, doing):
        self._doing = doing
        self._refresh()

    def _refresh(self, *_):
        heading, detail = STATES[self._state]
        if self._state == L.READY and self._doing:
            detail = f"{self._doing}..."
        retrying = self._state == L.DISCONNECTED and self._worker.retrying
        if retrying:
            detail = "The app keeps trying to reach the printer. Check the USB cable."
        self.heading.setText(heading)
        self.detail.setText(detail)
        self.button.setVisible(self._state == L.DISCONNECTED and not retrying)
        self.button.setEnabled(not self._doing)
