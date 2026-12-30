"""What the printer is doing, and the buttons that connect to one.

Nothing connects by itself: only a click on one of the two buttons does, or the person's own
choice in Settings to connect as the app opens (preferences.py), which does what that click
does. The person says once which USB device is their printer. Choosing it does not connect.
"""
import threading
import time

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (QComboBox, QGridLayout, QGroupBox, QHBoxLayout, QLabel, QProgressBar,
                               QPushButton, QSizePolicy, QVBoxLayout, QWidget)

from .. import link as L
from .. import bed_height, computer, places, ports, style
from ..fake_printer import FakePort
from ..gate import NOT_CHECKED
from ..worker import IF_AGAIN, NO_GUARD, WHY_GUARD
from .temperatures import unread

LOOK_EVERY = 4000       # ms between looks for the real printer
WHICH = ("Which of these is your Vector 3? If you are not sure, and nothing is printing, pull out "
         "the printer's USB cable: the one that goes from this list is the printer. Then put the "
         "cable back.")
SWITCHED_OFF = "The real printer is switched off in this copy of the app."
PLUG_IN = "Plug in your printer. Connect the USB cable. Switch the printer on. Press the hood fully down."
NO_PRETEND = ("The pretend printer could not start. Close other programs and try again. If this comes back, "
              "restart the Mac.")
STARTS_IN, SLOW_AFTER = 15, 20      # seconds: what is said, and when it is said to be slow
NOT_FOUND = "Not found. Check the USB cable, and that the printer is switched on."


def label(role=""):
    made = style.role(QLabel(), role)
    made.setWordWrap(True)
    return made


class ConnectionPanel(QGroupBox):
    another_printer = Signal()      # what the last one said is of no use now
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
        self._listed = ()               # the devices in the list now
        self._choose_again = False      # asked for, though one is already chosen
        self._at_start = False          # connect once the first look has found the printer

        self.heading = label("heading")
        self.detail = label()
        self.bar = QProgressBar(textVisible=False)      # full only once the printer has answered
        self.bar.setAccessibleName("Starting the printer")
        self.which = label("strong")

        self.button = style.role(QPushButton("Start the pretend printer"), "main")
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
        self.change_button = QPushButton("Choose a different printer")
        self.change_button.clicked.connect(self._show_list)
        grid.addWidget(self.change_button, 2, 1, Qt.AlignmentFlag.AlignLeft)
        self.chooser = self._make_chooser()
        grid.addWidget(self.chooser, 3, 0, 1, 2)
        self.why_not = label()          # Disconnect cannot be pressed, or will not work now
        self.disconnect_button = QPushButton("Disconnect")
        self.disconnect_button.clicked.connect(lambda: worker.disconnect_printer())

        layout = QVBoxLayout(self)
        for widget in (self.heading, self.detail, self.bar, self.which, self.choices):
            layout.addWidget(widget)
        bottom = QHBoxLayout()
        bottom.addWidget(self.disconnect_button)
        bottom.addWidget(self.why_not, 1)
        bottom.addStretch(0)            # so that the button stays small without the words
        layout.addLayout(bottom)

        worker.state_changed.connect(self._show_state)
        worker.busy_changed.connect(self._show_doing)
        worker.reading.connect(self._show_reading)
        worker.problem.connect(self._note_failure)
        for news in (worker.stopping, worker.stopped, worker.restarted, worker.closed, worker.claimed,
                     worker.press_first_changed):
            news.connect(self._refresh)
        self._looked.connect(self._show_found)
        self._clock = QTimer(self, interval=500)
        self._clock.timeout.connect(self._refresh)
        self._look_timer = QTimer(self, interval=LOOK_EVERY)
        self._look_timer.timeout.connect(self.look_for_printer)
        self._look_timer.start()
        self._refresh()
        self.look_for_printer()

    def _make_chooser(self):
        words = label()
        words.setText(WHICH)
        self.devices = QComboBox(placeholderText="Choose one")
        self.devices.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.devices.setMinimumContentsLength(16)
        self.devices.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.devices.currentIndexChanged.connect(self._refresh)
        self.choose_button = QPushButton("This is my printer")
        self.choose_button.clicked.connect(self.choose)
        made = QWidget()
        column = QVBoxLayout(made)
        column.setContentsMargins(0, 6, 0, 0)
        column.addWidget(words)
        row = QHBoxLayout()
        row.addWidget(self.devices, 1)
        row.addWidget(self.choose_button)
        column.addLayout(row)
        return made

    def lead(self, leads):
        """Only one button of a place is yellow. False: it is another card's."""
        style.change_role(self.button, "main" if leads else "")

    # ---- connecting, from a click or as the app opens ---------------------
    def connect_at_start(self):
        """As the app opens: if the chosen printer is there and free, press "Connect to the real
        printer" for the person. One look and one try. Else, or once they do something here
        themselves, everything is as without this."""
        self._at_start = True
        self._maybe_at_start()

    def _maybe_at_start(self):
        if self._at_start and self._found is not None:
            self._at_start = False
            self._refresh()
            if self._state == L.DISCONNECTED and not self._doing:
                self.real_button.click()        # does nothing while it is grey

    def start(self):
        if self.port is None:
            try:
                self.port = self._make_port()
            except OSError:                     # the Mac has no port for it, or no room
                self._failure = NO_PRETEND
                self._refresh()
                return
        self._connect(self.port.path, real=False)

    def connect_real(self):
        if ports.real_allowed() and self._found and self._found.port:
            self._connect(self._found.port, real=True)

    def connect_again(self):
        """To the one that was connected last. Returns why that cannot be done now, or ""."""
        if not self._real:
            self.start()
            return "" if self.port is not None else NO_PRETEND
        found = self._found
        if not (ports.real_allowed() and found and found.port):
            return NOT_FOUND
        if found.used_by or found.unsure:
            return self._real_words()
        self.connect_real()
        return ""

    def _connect(self, port, real):
        self._at_start = False
        if real != self._real:
            self.another_printer.emit()
        self._real, self._failure = real, ""
        self._refresh()
        self.choices.setEnabled(False)          # until busy_changed says otherwise
        self._worker.connect_to(port)

    def close_port(self):
        """Switch the pretend printer off. Finish the worker first."""
        if self.port is not None:
            self.port.close()
            self.port = None

    # ---- choosing the real printer (never opens it) -----------------------
    def _show_list(self):
        self._choose_again, self._at_start = True, False
        self._refresh()

    def choose(self):
        """Remember the one picked in the list."""
        device = self.devices.currentData()
        if device is None:
            return
        self._at_start = False          # choosing does not connect
        try:
            ports.remember(device, self._listed)
        except OSError as problem:
            self._failure = f"Your choice could not be saved ({problem})."
            self._refresh()
            return
        self._choose_again, self._failure, self._found = False, "", None
        self.another_printer.emit()
        self._worker.use_chosen_height()
        self._refresh()
        self.look_for_printer(at_once=True)

    def _fill_list(self, devices):
        """Keeps what is picked, as this happens every few seconds."""
        if devices == self._listed:
            return
        picked, self._listed = self.devices.currentData(), devices
        self.devices.blockSignals(True)
        self.devices.clear()
        for device in devices:
            self.devices.addItem(device.label, device)
        self.devices.setCurrentIndex(devices.index(picked) if picked in devices else -1)
        self.devices.blockSignals(False)

    # ---- looking for the real printer (never opens it) --------------------
    def look_for_printer(self, at_once=False):
        if self._state != L.DISCONNECTED or not computer.MAC:
            return
        if self._looking and self._looking.is_alive() and not at_once:
            return

        def work():
            try:
                found = self._look()
            except Exception:           # a failed look must not matter
                found = ports.Found()
            if self._looking is not threading.current_thread():
                return                  # it began before another printer was chosen
            try:
                self._looked.emit(found)
            except RuntimeError:
                pass                    # the window is already gone
        self._looking = threading.Thread(target=work, name="looking for printer", daemon=True)
        self._looking.start()

    def _show_found(self, found):
        self._found = found
        self._fill_list(found.devices)
        self._refresh()
        self._maybe_at_start()

    def _real_words(self):
        if self._found is None:
            return "Looking for it..."
        if self._found.port is None and self._found.devices:
            if not self._found.chosen:
                measured = (" The bed height you measured earlier will be kept for the printer you "
                            "choose, so choose the one you measured it on."
                            if bed_height.OLD_HEIGHT.exists() else "")
                return f"Choose your printer below. You only do this once.{measured}"
            return ("Your printer was not found. Check the USB cable, and that the printer is "
                    "switched on. If one of the devices below is the printer you want to use now, "
                    "choose it.")
        if self._found.port is None:
            return PLUG_IN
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
        self._at_start = False          # STOP was pressed, for one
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
            # The Stop test lets go of the printer for a moment.
            return "Not connected", f"{self._doing}..." if self._doing else "Choose a printer below."
        if self._state == L.STARTING:
            slow = " It is taking longer than usual." if self._waited > SLOW_AFTER else ""
            return "Starting the printer", f"This takes about {STARTS_IN} seconds.{slow}"
        if self._state == L.NOT_ANSWERING:
            return ("Close the hood fully", "The printer does not answer while it is up. Still nothing? Check "
                    "the power and the cable.")
        sensor = unread(self._reading)
        if sensor:
            return ("Something is wrong", f"The printer cannot read the {sensor} temperature. "
                    "The sensor may be unplugged. Switch the printer off at its power "
                    "switch before touching it.")
        unknown = self._worker.link.gate.unknown
        if unknown:
            return ("Checking the printer" if unknown == NOT_CHECKED else
                    "The app does not know this printer"), unknown
        if self._worker.guard_gone:
            return NO_GUARD.rstrip("."), f"{WHY_GUARD} Press Disconnect, then connect again. {IF_AGAIN}"
        if self._worker.link.gate.stopped:
            return "Stopped", ("Nothing is sent to the printer until you go on with the Stop test."
                               if self._worker.stopped_for_test else
                               "Nothing is sent to the printer until you press Carry on.")
        return "Connected", f"{self._doing}..." if self._doing else ""

    @property
    def _waited(self):
        return time.monotonic() - self._started_at

    def _why_connected(self):
        """Why Disconnect has to wait, or "". A print says it itself, above the page."""
        busy = self._worker.in_the_way()
        return busy or (f"{self._doing}. Wait until that is done." if self._doing else "")

    @property
    def standing(self):
        """One short line for the list of places."""
        link = self._worker.link
        if self._worker.supervisor.danger:
            return "May be hot"
        if link.state != L.READY:
            return {L.DISCONNECTED: "Not connected", L.STARTING: "Starting up"}.get(
                link.state, "Not answering")
        if unread(self._reading):
            return "Sensor fault"
        if link.gate.unknown:
            return "Checking" if link.gate.unknown == NOT_CHECKED else "Not known"
        if self._worker.guard_gone:
            return "Connect again"
        return "Stopped" if link.gate.stopped else "Connected"

    def _refresh(self, *_):
        heading, detail = self._status()
        self.heading.setText(heading)
        self.detail.setText(detail)
        self.detail.setVisible(bool(detail))
        starting = self._state == L.STARTING and not self._worker.supervisor.danger
        self.bar.setVisible(starting)
        if starting:
            self.bar.setValue(min(90, int(90 * self._waited / STARTS_IN)))

        offline = self._state == L.DISCONNECTED
        self.which.setVisible(not offline or self._worker.supervisor.danger)
        self.which.setText("This is the REAL printer." if self._real else
                           "This is a pretend printer. Nothing real will heat or move.")
        self.choices.setVisible(offline and not self._worker.retrying)
        self.choices.setEnabled(not self._doing)
        allowed, found = ports.real_allowed(), self._found
        self.real_button.setEnabled(bool(
            allowed and found and found.port and not found.used_by and not found.unsure))
        can_choose = bool(allowed and found and found.devices)
        picking = can_choose and (found.port is None or self._choose_again)
        self.chooser.setVisible(picking)
        self.change_button.setVisible(can_choose and not picking)
        self.choose_button.setEnabled(self.devices.currentIndex() >= 0)
        joined = self._state in (L.READY, L.NOT_ANSWERING)
        busy = self._why_connected() if joined else ""
        way_out = bool(self._worker.link.gate.unknown or self._worker.guard_gone)
        self.disconnect_button.setVisible(joined)
        self.disconnect_button.setEnabled(way_out or not busy)
        self.why_not.setText(places.not_said_yet(busy))
        self.why_not.setVisible(joined and bool(self.why_not.text()))
        words = self._real_words()
        self.real_detail.setText(computer.PRACTICE_ONLY if not computer.MAC else words if allowed else
                                 f"{SWITCHED_OFF}\n{words.replace(' Connecting restarts the printer.', '')}")
