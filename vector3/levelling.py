"""Level the corners: hold the bed still under one corner while its knob is turned.

The bed comes up to one fixed height, the same at every corner. There the person
turns the knob until a sheet of paper just drags. Corners that all drag at the
same height are level.

It comes up as in the paper test: a pencil must fit first, then one answer gives
one move of at most BIGGEST_STEP. If a corner is too high to get there, the bed
stays put until its knob has been turned enough for the paper to slide again.

On a printer that was never measured, the height to bring the bed up to is only a
guess, and could be wrong by the same few mm at every corner. So the first corner is
not turned at all: the paper is used as in the paper test to find where it drags
there, and the other corners are matched to that. Every corner starts from further
away, because those not done yet can be much closer to the nozzle than the last one.
"""
import time

from . import moves
from .paper_test import BIGGEST_STEP, LOOK_AT, LOOSE, POINTS, BedRun

CORNERS = POINTS[:3]        # the ones with a knob
TAPE = 0.2                  # mm: where paper drags over tape, against a height measured without
MOTORS_LET_GO = 300         # seconds without a move. The printer frees its motors after 360


class Levelling(BedRun):
    """One session. It asks "corner", then for that corner "pencil", "near" (does
    paper slide?), perhaps "high" (lower this corner) and "turn" (until it drags).
    While `matching`, it asks "paper" instead, until one sheet drags."""
    name = "The levelling"

    def __init__(self):
        super().__init__()
        self.done = []              # numbers of the corners that drag, in the order they were done
        self.matching = False       # the height to level to is still to be found, at this corner
        self.too_low = False        # this corner is out of reach until its knob is turned
        self._moved = 0.0

    def begin(self, printer):
        if not self._answers(printer):
            return False
        limits = printer.gate.limits
        measured = limits.z_bottom != limits.usual_z_bottom
        self._expected = limits.z_floor + (0 if measured else TAPE)
        self.guessing = self.matching = not limits.measured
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
        self.point, self.too_low = number, False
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
        self._corner_done(printer)
        self._remember(printer)
        return True

    def paper(self, printer, word):
        """While matching: how the paper feels at the first corner."""
        self._undisturbed(printer, "paper")
        floor = printer.gate.limits.z_floor
        if word != LOOSE or self.search.gap > floor + 0.001:
            return super().paper(printer, word)
        if not self._answers(printer):
            return False
        # The bed may come no closer, so this corner has to come up instead.
        self._expected, self.matching, self.too_low = floor, False, True
        self.asking = "turn"
        return True

    # ---- inside ----------------------------------------------------------
    def _paper_drags(self, printer):
        self._first_height(printer.gate.limits)
        self._expected, self.matching = self.search.found, False
        self._corner_done(printer)

    def _corner_done(self, printer):
        moves.move_bed(printer, self._expected + LOOK_AT)
        if self.point in self.done:
            self.done.remove(self.point)
        self.done.append(self.point)
        self.asking = "corner"

    def _pencil_fits(self, printer, gap):
        if self.matching:
            self._search_from(printer, gap)
            return
        self._step_to(printer, gap)
        self.asking = "near"

    def _remember(self, printer):
        super()._remember(printer)
        self._moved = time.monotonic()
