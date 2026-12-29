"""Moving the bed by hand: down to the bottom, or up and down a little at a time."""
from PySide6.QtWidgets import (QButtonGroup, QGridLayout, QGroupBox, QHBoxLayout, QLabel,
                               QPushButton, QRadioButton)

from .. import link as L
from .. import moves, places, ports, style
from ..gate import NOT_MEASURED, Refused
from ..levelling import Levelling
from ..paper_test import PaperTest

DISTANCES = (1, 10, 50)     # mm
CLOSEST = 5.0               # mm: these buttons bring the bed no nearer to the nozzle


def closest(limits):
    """With no measured height the gap is only a guess. The safety gate has the same limit."""
    return CLOSEST if limits.measured else max(CLOSEST, limits.z_unmeasured)


def to_bottom(printer):
    moves.home(printer)
    printer.link.ask("M84")


def motors_off(printer):
    printer.link.ask("M84")


def lower(printer, distance):
    moves.move_bed(printer, min(moves.gap(printer) + distance, printer.gate.limits.z_bottom))


def raise_(printer, distance):
    to = moves.gap(printer) - distance
    limits = printer.gate.limits
    if to < closest(limits) - 0.001:    # the buttons can be a moment out of date
        if not limits.measured:
            raise Refused(NOT_MEASURED.format(closest(limits)))
        raise Refused(f"That would bring the bed closer than {CLOSEST:g} mm to the nozzle.")
    moves.move_bed(printer, to)


class BedPanel(QGroupBox):
    def __init__(self, worker):
        super().__init__("Move the bed by hand")
        self._worker = worker
        self._doing = ""
        self.place = QLabel(wordWrap=True)
        self.bottom = self._button("Bed to bottom", to_bottom, "Sending the bed to the bottom")
        self.bottom.setToolTip("Lowers the bed all the way, then lets the motors go.")
        self.motors = self._button("Motors off", motors_off, "Turning the motors off")
        self.motors.setToolTip("The app then no longer knows where the bed is.")
        self.find = self._button("Find the bed's position", moves.home, "Finding the bed's position")
        self.find.setToolTip("Lowers the bed all the way and keeps the motors on.")
        self.lower = self._button("Lower bed", lower, "Lowering the bed", True)
        self.raise_ = self._button("Raise bed", raise_, "Raising the bed", True)

        self._group = QButtonGroup(self)
        self.distances = {}
        sizes = QHBoxLayout()
        sizes.addWidget(QLabel("Distance:"))
        for mm in DISTANCES:
            button = QRadioButton(f"{mm} mm")
            button.toggled.connect(self._show)
            self._group.addButton(button, mm)
            self.distances[mm] = button
            sizes.addWidget(button)
        sizes.addStretch(1)

        grid = QGridLayout(self)
        grid.addWidget(self.bottom, 0, 0)
        grid.addWidget(self.motors, 0, 1)
        grid.addWidget(self.find, 0, 2)
        grid.addWidget(self.place, 1, 0, 1, 3)
        grid.addLayout(sizes, 2, 0, 1, 3)
        grid.addWidget(self.raise_, 3, 0)
        grid.addWidget(self.lower, 3, 1)
        self.distances[10].setChecked(True)
        # During those only their own card shows, and nothing here could be used.
        worker.claimed.connect(lambda job: self.setHidden(job in (PaperTest.name, Levelling.name)))
        worker.busy_changed.connect(self._show_busy)
        for news in (worker.state_changed, worker.reading, worker.claimed, worker.stopping,
                     worker.stopped, worker.restarted):
            news.connect(self._show)
        self._show()

    def _button(self, text, work, doing, by_distance=False):
        def clicked():
            self._show_busy(doing)          # at once, so a second click does nothing
            if by_distance:
                mm = self._group.checkedId()
                job = self._worker.submit(lambda printer: work(printer, mm), doing)
            else:
                job = self._worker.submit(work, doing)
            if job.cancelled() or job.done() and job.exception():
                self._show_busy(self._worker.doing)     # it was not let in
        button = QPushButton(text)
        button.clicked.connect(clicked)
        return button

    def _show_busy(self, doing):
        self._doing = doing
        self._show()

    def _show(self, *_):
        link = self._worker.link
        state, limits = link.gate.state, self._worker.limits
        reason = self._worker.in_the_way()
        free = not reason and link.state == L.READY and not self._doing and not link.gate.stopped
        known = link.state in (L.READY, L.NOT_ANSWERING) and "Z" in state.homed
        for button in (self.bottom, self.motors, self.find):
            button.setEnabled(free)
        gap = state.position[2] + state.offset[2]
        mm = self._group.checkedId()
        self.lower.setEnabled(free and known and gap < limits.z_bottom - 0.05)
        self.raise_.setEnabled(free and known and gap - mm >= closest(limits) - 0.001)
        for button in self.distances.values():
            button.setEnabled(not reason)
        if reason:
            text = places.not_said_yet(reason)
        elif self._doing:
            text = f"{self._doing}..."
        elif link.state == L.DISCONNECTED or link.state == L.STARTING:
            text = "Connect to the printer first."
        elif link.state != L.READY:
            text = "The printer is not answering. Is the hood fully down?"
        elif not known:
            text = ("The app does not know where the bed is. Press Find the bed's position before "
                    "raising or lowering it: the bed goes to the bottom first.")
        else:
            text = f"The bed is about {gap:.0f} mm below the nozzle."
            if gap - mm < closest(limits) - 0.001 and not limits.measured:
                text += (f" That is a guess: this printer has not been measured yet, and the bed could be "
                         f"much closer. So these buttons stop at {closest(limits):g} mm. ")
                text += ("To go closer, do the paper test first." if ports.is_real(self._worker.supervisor.port)
                         else "On a real printer, do the paper test first to go closer. Practice on the "
                              "pretend printer does not change this.")
            elif gap - mm < CLOSEST - 0.001:
                text += f" These buttons keep it at least {CLOSEST:g} mm away."
        self.place.setText(text)
        self.place.setVisible(bool(text))


PANEL, ORDER, PLACE = BedPanel, 40, places.BED
