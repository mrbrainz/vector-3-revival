"""What the printer is doing, and the buttons that connect to one.

Nothing connects by itself: only a click on one of the two buttons does.
"""
import threading
import time

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import (QGridLayout, QGroupBox, QLabel, QPushButton, QVBoxLayout,
                               QWidget)

from .. import link as L
from .. import ports
from ..fake_printer import FakePort

LOWEST_REAL = 5         # the printer says 0 when a temperature sensor is unplugged
LOOK_EVERY = 4000       # ms between looks for the real printer
NOT_YET = ("Not available yet: a supervised first test (B14), with you beside the printer, "
           "comes first.")


def label(size=1.0, bold=False):
    made = QLabel()
    made.setWordWrap(True)
    font = made.font()
    font.setPointSizeF(font.pointSizeF() * size)
    font.setBold(bold)
    made.setFont(font)
    return made


class ConnectionPanel(QGroupBox):
    _looked = Signal(object)

    def __init__(self, worker, make_port=FakePort, look=ports.look):
        super().__init__("Printer")
        self._worker, self._make_port, self._look = worker, make_port, look
        self.port = None                # the pretend printer, once started
        self._state, self._doing = worker.link.state, ""
        self._started_at = 0.0
        self._failure = ""              # why the last try at connecting failed
        self._reading = None
        self._real = False              # which one is connected, or was last
        self._found = None
        self._looking = None

        self.heading = label(1.6, bold=True)
        self.detail = label()
        self.position = label()
        self.which = label(bold=True)

        self.button = QPushButton("Start the pretend printer")
        self.button.clicked.connect(self.start)
        self.real_button = QPushButton("Connect to the real printer")
        self.real_button.clicked.connect(self.connect_real)
        pretend = label()
        pretend.setText("For practice. Nothing real will heat or move.")
        self.real_detail = label()
        self.choices = QWidget()
        grid = QGridLayout(self.choices)
        grid.setContentsMargins(0, 6, 0, 0)
        grid.setColumnStretch(1, 1)
        for row, (button, words) in enumerate(((self.button, pretend),
                                               (self.real_button, self.real_detail))):
            grid.addWidget(button, row, 0)
            grid.addWidget(words, row, 1)

        layout = QVBoxLayout(self)
        for widget in (self.heading, self.detail, self.position, self.which, self.choices):
            layout.addWidget(widget)

        worker.state_changed.connect(self._show_state)
        worker.busy_changed.connect(self._show_doing)
        worker.reading.connect(self._show_reading)
        worker.problem.connect(self._note_failure)
        for news in (worker.stopping, worker.stopped, worker.restarted, worker.closed):
            news.connect(self._refresh)
        self._looked.connect(self._show_found)
        self._clock = QTimer(self, interval=500)
        self._clock.timeout.connect(self._refresh)
        self._look_timer = QTimer(self, interval=LOOK_EVERY)
        self._look_timer.timeout.connect(self.look_for_printer)
        self._look_timer.start()
        self._refresh()
        self.look_for_printer()

    # ---- connecting, only ever from a click ------------------------------
    def start(self):
        if self.port is None:
            self.port = self._make_port()
        self._connect(self.port.path, real=False)

    def connect_real(self):
        if ports.REAL_PRINTER_ALLOWED and self._found and self._found.port:
            self._connect(self._found.port, real=True)

    def _connect(self, port, real):
        self._real, self._failure = real, ""
        self._refresh()
        self.choices.setEnabled(False)          # until busy_changed says otherwise
        self._worker.connect_to(port)

    def close_port(self):
        """Switch the pretend printer off. Finish the worker first."""
        if self.port is not None:
            self.port.close()
            self.port = None

    # ---- looking for the real printer (never opens it) --------------------
    def look_for_printer(self):
        if self._state != L.DISCONNECTED or (self._looking and self._looking.is_alive()):
            return

        def work():
            try:
                found = self._look()
            except Exception:           # a failed look must not matter
                found = ports.Found()
            try:
                self._looked.emit(found)
            except RuntimeError:
                pass                    # the window is already gone
        self._looking = threading.Thread(target=work, name="looking for printer", daemon=True)
        self._looking.start()

    def _show_found(self, found):
        self._found = found
        self._refresh()

    def _real_words(self):
        if self._found is None:
            return "Looking for it..."
        if self._found.port is None:
            return "Not found. Check the USB cable, and that the printer is switched on."
        if self._found.used_by:
            return ports.in_use_message(self._found.used_by)
        if self._found.unsure:
            return ("Found, but the app could not check whether another program is using it. "
                    "Close Pronterface if it is open.")
        return "Found. Connecting restarts the printer."

    # ---- news from the worker --------------------------------------------
    def _show_state(self, state):
        if state == L.STARTING and self._state != L.STARTING:
            self._started_at = time.monotonic()
        if state in (L.DISCONNECTED, L.STARTING):
            self._reading = None
        if state == L.READY:
            self._failure = ""
        self._state = state
        if state == L.STARTING:
            self._clock.start()         # counts the seconds
        else:
            self._clock.stop()
        self._refresh()

    def _show_doing(self, doing):
        self._doing = doing
        self._refresh()

    def _show_reading(self, reading):
        self._reading = reading
        self._refresh()

    def _note_failure(self, problem):
        if self._doing == self._worker.CONNECTING:
            self._failure = problem
            self._refresh()

    # ---- showing it ------------------------------------------------------
    def _status(self):
        """(heading, detail) in plain words."""
        if self._worker.supervisor.danger:
            trying = " The app keeps trying to reach it." if self._worker.retrying else ""
            return ("Heaters may still be on",
                    f"Switch the printer off at its power switch now.{trying}")
        if self._state == L.DISCONNECTED:
            if self._failure:
                return "Could not connect", self._failure
            return "Not connected", "Choose a printer below."
        if self._state == L.STARTING:
            seconds = int(time.monotonic() - self._started_at)
            return ("Starting up", "The printer restarts each time the app connects. This takes "
                    f"11 to 15 seconds: {seconds} so far.")
        if self._state == L.NOT_ANSWERING:
            return ("Not answering", "First check the hood is fully down: the printer ignores "
                    "everything while it is up. Then check that it is switched on and the USB "
                    "cable is in.")
        for name in ("nozzle", "bed"):
            degrees = getattr(self._reading, name, None)
            if degrees is not None and degrees < LOWEST_REAL:
                return ("Something is wrong", f"The printer cannot read the {name} temperature. "
                        "The sensor may be unplugged. Switch the printer off at its power "
                        "switch before touching it.")
        if self._worker.link.gate.stopped:
            return "Stopped", "Nothing is sent to the printer until you press Carry on."
        return "Connected", f"{self._doing}..." if self._doing else "Ready."

    def _refresh(self, *_):
        heading, detail = self._status()
        self.heading.setText(heading)
        self.detail.setText(detail)

        self.position.setVisible(self._state in (L.READY, L.NOT_ANSWERING))
        self.position.setText(
            "Homed: yes. The printer knows where its nozzle and bed are."
            if self._reading and self._reading.homed else
            "Homed: no. The printer does not know where its nozzle and bed are yet.")

        offline = self._state == L.DISCONNECTED
        self.which.setVisible(not offline or self._worker.supervisor.danger)
        self.which.setText("This is the REAL printer." if self._real else
                           "This is a pretend printer. Nothing real will heat or move.")
        self.choices.setVisible(offline and not self._worker.retrying)
        self.choices.setEnabled(not self._doing)
        allowed, found = ports.REAL_PRINTER_ALLOWED, self._found
        self.real_button.setEnabled(bool(
            allowed and found and found.port and not found.used_by and not found.unsure))
        words = self._real_words()
        self.real_detail.setText(words if allowed else
                                 f"{NOT_YET}\n{words.replace(' Connecting restarts the printer.', '')}")
