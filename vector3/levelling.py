"""Level the corners: hold the bed still under one corner while its knob is turned.

The bed comes up to one fixed height, the same at every corner. There the person
turns the knob until a sheet of paper just drags. Corners that all drag at the
same height are level.

It comes up as in the paper test: a pencil must fit first, then one answer gives
one move of at most BIGGEST_STEP. If a corner is too high to get there, the bed
stays put until its knob has been turned enough for the paper to slide again.

On a printer that was never measured, every corner starts from further away: the
corners not done yet can be much closer to the nozzle than the one just done.
"""
import time

from . import moves
from .paper_test import BIGGEST_STEP, LOOK_AT, POINTS, BedRun

CORNERS = POINTS[:3]        # the ones with a knob
TAPE = 0.2                  # mm: where paper drags over tape, against a height measured without
MOTORS_LET_GO = 300         # seconds without a move. The printer frees its motors after 360


class Levelling(BedRun):
    """One session. It asks "corner", then for that corner "pencil", "near" (does
    paper slide?), perhaps "high" (lower this corner) and "turn" (until it drags)."""
    name = "The levelling"

    def __init__(self):
        super().__init__()
        self.done = []              # numbers of the corners that drag, in the order they were done
        self._moved = 0.0

    def begin(self, printer):
        if not self._answers(printer):
            return False
        limits = printer.gate.limits
        measured = limits.z_bottom != limits.usual_z_bottom
        self._expected = limits.z_floor + (0 if measured else TAPE)
        self.guessing = not limits.measured
        self._prepare(printer)
        self.asking = "corner"
        self._remember(printer)
        return True

    def corner(self, printer, number):
        self._undisturbed(printer, "corner")
        if not self._answers(printer):
            return False
        if time.monotonic() - self._moved > MOTORS_LET_GO:
            self._home(printer)
        self.point = number
        self._go_to_point(printer)
        return True

    def near(self, printer, slides):
        """Is the paper loose here? Also the answer to "high", once the knob has been turned."""
        self._undisturbed(printer, self.asking if self.asking in ("near", "high") else "near")
        if not self._answers(printer):
            return False
        if not slides:
            self.asking = "high"
            return True
        to = round(max(moves.gap(printer) - BIGGEST_STEP, self._expected), 2)
        self._step_to(printer, to)
        self.asking = "near" if to > self._expected + 0.001 else "turn"
        self._remember(printer)
        return True

    def drags(self, printer):
        """The knob has been turned until the paper drags. The bed goes down again."""
        self._undisturbed(printer, "turn")
        if not self._answers(printer):
            return False
        moves.move_bed(printer, self._expected + LOOK_AT)
        if self.point in self.done:
            self.done.remove(self.point)
        self.done.append(self.point)
        self.asking = "corner"
        self._remember(printer)
        return True

    def _pencil_fits(self, printer, gap):
        self._step_to(printer, gap)
        self.asking = "near"

    def _remember(self, printer):
        super()._remember(printer)
        self._moved = time.monotonic()
