"""Live nozzle and bed temperatures, for the bar at the top of the window."""
import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from .. import link as L
from .. import style

OLD_AFTER = 4.0     # seconds without a new reading before saying so
GONE_AFTER = 120.0  # and before no longer showing it in large
LOWEST_REAL = 5     # the printer says 0 when a temperature sensor is unplugged
REACHED = 3         # this close to its target counts as there, as for the watchdog


def now():
    """Seconds, which also go by while the Mac sleeps. time.monotonic() stands still then."""
    return time.clock_gettime(time.CLOCK_MONOTONIC)


def ago(seconds):
    """1 second ago, 20 seconds ago, 2 min ago, 3 hours ago. Never more than it was."""
    if seconds < 60:
        whole = max(1, int(seconds))
        return f"{whole} second{'s' if whole > 1 else ''} ago"
    return f"{int(seconds // 60)} min ago" if seconds < 7200 else f"{int(seconds // 3600)} hours ago"


def unread(reading):
    """The sensor that the printer cannot read, "nozzle" or "bed", or "" if there is none."""
    for name in ("nozzle", "bed"):
        degrees = getattr(reading, name, None)
        if degrees is not None and degrees < LOWEST_REAL:
            return name
    return ""


class Temperature(QWidget):
    """One of the two. The last reading is only words here: nothing else can ask for it, so
    nothing can take it for how hot the printer is now."""

    def __init__(self, name):
        super().__init__()
        self.setMinimumWidth(150)       # so that nothing jumps when the words change
        self.value = style.role(QLabel(), "reading")
        self.target = style.role(QLabel(), "line")
        self.age = style.role(QLabel(), "line")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        for label in (style.role(QLabel(name), "strong"), self.value, self.target, self.age):
            label.setAlignment(Qt.AlignmentFlag.AlignLeft)
            label.setIndent(0)
            layout.addWidget(label)
        self.forget()

    def forget(self):
        """Another printer: what this one said is of no use."""
        self._was, self._was_at = "", 0.0       # the last real reading, in words
        self.lose()

    def lose(self):
        """The connection is gone, so nothing is known about now."""
        self._read_at = None                    # the last answer over this connection
        self._aim, self._there = 0, False
        self.answering = True
        self.show_age()

    def show_reading(self, degrees, target):
        if target != self._aim:
            self._aim, self._there = target, False
        if degrees is not None:
            self.answering = True
            self._read_at = now()
            real = degrees >= LOWEST_REAL
            if real:
                self._was, self._was_at = f"Was {degrees} °C", self._read_at
            # The Printer panel explains a sensor that is not being read.
            self._large = f"{degrees} °C" if real else "No reading"
            self._there = self._there or real and degrees >= target - REACHED
        self.show_age()

    def show_age(self):
        age = None if self._read_at is None else now() - self._read_at
        if age is None or age >= GONE_AFTER:
            self.value.setText("--")
            self.target.setText(" ")            # not even whether the heater is on
            self.age.setText(f"{self._was}, {ago(now() - self._was_at)}" if self._was else "No reading yet")
        else:
            self.value.setText(self._large)
            self.target.setText("Heater off" if self._aim <= 0 else
                                f"{'Set' if self._there else 'Heating'} to {self._aim:g} °C")
            self.age.setText("Live" if age <= OLD_AFTER and self.answering else f"Last reading {ago(age)}")
        self.value.setEnabled(age is not None and age <= OLD_AFTER and self.answering)     # else grey


class Temperatures(QWidget):
    def __init__(self, worker):
        super().__init__()
        self.nozzle = Temperature("Nozzle")
        self.bed = Temperature("Bed")
        self._connected = False
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.nozzle)
        layout.addWidget(self.bed)
        worker.reading.connect(self._show)
        worker.state_changed.connect(self._show_state)
        self._clock = QTimer(self, interval=1000)
        self._clock.timeout.connect(self._tick)
        self._clock.start()

    def forget(self):
        self.nozzle.forget()
        self.bed.forget()

    def _show(self, reading):
        if not self._connected:
            return                      # it was still on its way when the cable came out
        self.nozzle.show_reading(reading.nozzle, reading.nozzle_target)
        self.bed.show_reading(reading.bed, reading.bed_target)

    def _show_state(self, state):
        self._connected = state != L.DISCONNECTED
        if state in (L.DISCONNECTED, L.STARTING):
            self.nozzle.lose()
            self.bed.lose()
        elif state == L.NOT_ANSWERING:
            # At once, as the Print page then says too that it cannot tell how hot it is.
            for part in (self.nozzle, self.bed):
                part.answering = False
                part.show_age()

    def _tick(self):
        self.nozzle.show_age()
        self.bed.show_age()
