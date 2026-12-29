"""Live nozzle and bed temperatures, for the bar at the top of the window."""
import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from .. import link as L
from .. import style

OLD_AFTER = 4.0     # seconds without a new reading before saying so
LOWEST_REAL = 5     # the printer says 0 when a temperature sensor is unplugged


def unread(reading):
    """The sensor that the printer cannot read, "nozzle" or "bed", or "" if there is none."""
    for name in ("nozzle", "bed"):
        degrees = getattr(reading, name, None)
        if degrees is not None and degrees < LOWEST_REAL:
            return name
    return ""


class Temperature(QWidget):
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
        self.clear()

    def clear(self):
        self._read_at = None
        self.value.setText("--")
        self.target.setText(" ")
        self.age.setText("No reading yet")

    def show_reading(self, degrees, target):
        if degrees is not None:
            self._read_at = time.monotonic()
            # The Printer panel explains a sensor that is not being read.
            self.value.setText(f"{degrees} °C" if degrees >= LOWEST_REAL else "No reading")
        self.target.setText(f"Heating to {target:g} °C" if target > 0 else "Heater off")
        self.show_age()

    def show_age(self):
        if self._read_at is None:
            return
        age = time.monotonic() - self._read_at
        old = age > OLD_AFTER
        self.value.setEnabled(not old)      # greyed out
        self.age.setText(f"Last reading {age:.0f} seconds ago" if old else "Live")


class Temperatures(QWidget):
    def __init__(self, worker):
        super().__init__()
        self.nozzle = Temperature("Nozzle")
        self.bed = Temperature("Bed")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.nozzle)
        layout.addWidget(self.bed)
        worker.reading.connect(self._show)
        worker.state_changed.connect(self._show_state)
        self._clock = QTimer(self, interval=1000)
        self._clock.timeout.connect(self._tick)
        self._clock.start()

    def _show(self, reading):
        self.nozzle.show_reading(reading.nozzle, reading.nozzle_target)
        self.bed.show_reading(reading.bed, reading.bed_target)

    def _show_state(self, state):
        if state in (L.DISCONNECTED, L.STARTING):
            self.nozzle.clear()
            self.bed.clear()

    def _tick(self):
        self.nozzle.show_age()
        self.bed.show_age()
