"""Live nozzle and bed temperatures."""
import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QGroupBox, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from .. import link as L

OLD_AFTER = 4.0     # seconds without a new reading before saying so


class Temperature(QWidget):
    def __init__(self, name):
        super().__init__()
        self.value = QLabel()
        font = self.value.font()
        font.setPointSizeF(font.pointSizeF() * 2.8)
        self.value.setFont(font)
        self.target = QLabel()
        self.age = QLabel()
        layout = QVBoxLayout(self)
        for label in (QLabel(name), self.value, self.target, self.age):
            label.setAlignment(Qt.AlignmentFlag.AlignHCenter)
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
            # 0 means the sensor is not being read: the Printer area explains it.
            self.value.setText(f"{degrees} °C" if degrees >= 5 else "No reading")
        self.target.setText(f"Heating to {target:g} °C" if target > 0 else "Heater off")
        self.show_age()

    def show_age(self):
        if self._read_at is None:
            return
        age = time.monotonic() - self._read_at
        old = age > OLD_AFTER
        self.value.setEnabled(not old)      # greyed out
        self.age.setText(f"Last reading {age:.0f} seconds ago" if old else "Live")


class TemperaturesPanel(QGroupBox):
    def __init__(self, worker):
        super().__init__("Temperatures")
        self.nozzle = Temperature("Nozzle")
        self.bed = Temperature("Bed")
        layout = QHBoxLayout(self)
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


PANEL, ORDER = TemperaturesPanel, 10
