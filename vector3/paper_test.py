"""The paper test: finds the true bed height with a sheet of paper.

At each of four points the bed comes up in small steps until a sheet of paper
drags between the nozzle and the bed. `PointSearch` decides the steps and
`PaperTest` sends them.

What keeps the bed from being pushed far into the nozzle:
- After the long move up, the person checks that a pencil fits in the gap. The
  next move up is no more than the thickness of that pencil.
- If the height was never measured, it is only a guess, and the bed could hit the
  nozzle on that long move. So the bed first stops further away, and comes up one
  pencil at a time for as long as the pencil fits. See BedRun._look().
- After that, one answer gives one move of at most BIGGEST_STEP. Each answer
  counts once: moves are to a fixed height, worked out from the last answer.
- The safety gate's own floor stays as it is. If the paper is still loose
  there, the bed stays put and more sheets fill the gap instead.
- The printer is asked where it is before and after every move.
- The bed is sent to the bottom again before the last point. If it slipped on
  the way up, that point disagrees with the others and nothing can be saved.
"""
import statistics
from dataclasses import dataclass

from . import bed_height, moves
from .gate import Refused
from .link import NotAnswering

POINTS = (("front left", 15, 15), ("front right", 120, 15),
          ("back middle", 67, 95), ("centre", 67, 55))      # mm: by the knobs, and the middle
LOOSE, DRAGS, STUCK = "loose", "drags", "stuck"

PAPER = 0.1             # mm: one sheet of ordinary printer paper
MOST_SHEETS = 5
PENCIL = 7.0            # mm: the thinnest ordinary pencil
LOOK_AT = 8.5           # mm above the expected height when asking about the pencil
LOOK_LOWER = 3.0        # if it does not fit, try this much lower...
MOST_LOOKS = 4          # ...this many times
BIGGEST_STEP = 0.5
CLOSE_ENOUGH = 0.1      # mm between a loose and a stuck height: settle for the middle
MOST_STUCK = 3.0        # mm: give up if it is still stuck after lowering this much
MOST_UNEVEN = 0.3       # mm between points: more means not level, or the bed slipped
UNEVEN = 0.2            # worth a warning


class GiveUp(Refused):
    """The test cannot give a good answer. The reason is in plain words."""


class Interrupted(Refused):
    """Something else used the printer during the test."""


class PointSearch:
    """Finds the gap at which one sheet drags. No printer of its own.

    `gap` is where the bed should be now, by the app's reckoning. `found` is
    None until it is known, and can be below the floor when more sheets were used.
    """

    def __init__(self, start, expected, floor):
        self.gap = self._start = start
        self.expected, self.floor = expected, floor
        self.sheets = 1
        self.found = None
        self._loose = self._stuck = None

    def answer(self, word):
        if self.found is not None:
            return
        if word == DRAGS:
            self.found = round(self.gap - (self.sheets - 1) * PAPER, 2)
        elif word == STUCK:
            self._was_stuck()
        else:
            self._was_loose()

    def _was_stuck(self):
        if self.sheets > 1:         # one sheet fewer was loose: it is between the two
            self.found = round(self.gap - (self.sheets - 1.5) * PAPER, 2)
            return
        self._stuck = self.gap
        if self._loose is not None and self._loose <= self.gap:
            self._loose = None      # the answers disagree: believe the newest
        if self._loose is not None:
            self._halve()
        elif self.gap >= self._start + MOST_STUCK:
            raise GiveUp("The paper is still stuck after lowering the bed "
                         f"{MOST_STUCK:g} mm. Check that nothing is stuck to the nozzle or lying "
                         "on the bed, then start again.")
        else:
            self.gap = round(self.gap + BIGGEST_STEP, 2)

    def _was_loose(self):
        if self.gap <= self.floor + 0.001:
            if self.sheets == MOST_SHEETS:
                raise GiveUp(f"Even {MOST_SHEETS} sheets are loose at the closest the app may bring "
                             "the bed. The bed is very low, or it slipped on the way up. "
                             "This corner is too low. Put it right with Level the corners, then "
                             "start again.")
            self.sheets += 1
            return
        self._loose = self.gap
        if self._stuck is not None and self._stuck >= self.gap:
            self._stuck = None
        if self._stuck is not None:
            self._halve()
            return
        above = self.gap - self.expected
        step = BIGGEST_STEP if above > 0.901 else 0.2 if above > 0.401 else 0.1
        self.gap = round(max(self.gap - step, self.floor), 2)

    def _halve(self):
        middle = round((self._loose + self._stuck) / 2, 2)
        if self._loose - self._stuck <= CLOSE_ENOUGH + 0.001:
            self.found = middle
        else:
            self.gap = middle


@dataclass(frozen=True)
class Result:
    heights: tuple          # the true bed height by each point, in the order of POINTS
    height: float           # halfway between the highest and the lowest
    before: float           # the height used until now
    unusable: str = ""      # why this height can never be saved, if it cannot

    @property
    def uneven(self):
        return max(self.heights) - min(self.heights)

    @property
    def oddest_first(self):
        """The numbers of the points, starting with the one furthest from the rest."""
        middle = statistics.median(self.heights)
        return sorted(range(len(self.heights)), key=lambda n: -abs(self.heights[n] - middle))

    @property
    def odd_one(self):
        """The point furthest from the rest, as (its number, mm lower than they are)."""
        number = self.oddest_first[0]
        return number, self.heights[number] - statistics.median(self.heights)

    @property
    def agrees(self):
        return self.uneven <= MOST_UNEVEN + 0.001

    @property
    def can_save(self):
        return self.agrees and not self.unusable


def why_not_height(height, usual):
    """Why the app would refuse this height, for the person who is measuring, or ""."""
    try:
        bed_height.check(height, usual)
    except bed_height.HeightProblem:
        lowest, highest = usual - bed_height.MOST_BELOW, usual + bed_height.MOST_ABOVE
        return (f"The bed height comes out at {height:.2f} mm. The app can only use {lowest:.1f} to "
                f"{highest:.1f} mm, so it cannot go on with this one.\n\nDo not turn the knobs to make "
                "up for it. Check that nothing is stuck to the nozzle or lying on the bed, and that the "
                "bed can go all the way down. Then start again. If the number stays the same, this "
                "printer is built differently from the ones the app knows, and the app cannot print "
                "on it.")
    return ""


class BedRun:
    """What the paper test and the levelling share.

    Their methods are jobs for worker.submit(); call them in turn.

    They return False, having done nothing, if the printer does not answer
    because its hood is up. Commands sent then would all run when it closes.

    `asking` says what the person is being asked, or "" when nothing is.
    """
    name = ""

    def __init__(self):
        self.point = 0
        self.asking = ""
        self.result = None
        self._expected = 0.0
        self.guessing = False       # _expected is worth little: the height was never measured
        self._looks = 0
        self._place = None
        self.search = None

    @property
    def sheets(self):
        return self.search.sheets if self.search else 1

    def _prepare(self, printer):
        for command in ("M104 S0", "M140 S0", "M107"):      # cold, and no fan to blow the paper
            printer.link.ask(command)
        self._home(printer)

    def _pencil_fits(self, printer, gap):
        """The pencil fits, so the bed may come up to `gap`."""
        raise NotImplementedError

    def pencil(self, printer, fits):
        self._undisturbed(printer, "pencil")
        if not self._answers(printer):
            return False
        gap = moves.gap(printer)
        if fits and self.guessing and self._looks == 1 and gap > self._expected + LOOK_AT + 0.01:
            self._step_to(printer, round(gap - PENCIL, 2))      # and the same question again
        elif fits:
            self._pencil_fits(printer, round(gap - PENCIL, 2))
        elif self._looks == MOST_LOOKS:
            raise GiveUp("The bed is much closer to the nozzle than it should be. Check the bed "
                         "and its knobs, then start again.")
        else:
            self._looks += 1
            moves.move_bed(printer, gap + LOOK_LOWER)
        self._remember(printer)
        return True

    def paper(self, printer, word):
        self._undisturbed(printer, "paper")
        if not self._answers(printer):
            return False
        now = moves.gap(printer)
        try:
            self.search.answer(word)
        except GiveUp as problem:
            raise GiveUp(f"{POINTS[self.point][0].capitalize()}: {problem}") from None
        to = self.search.gap
        if self.search.found is not None:
            self._paper_drags(printer)
        elif to < now - 0.001:
            if now - to > BIGGEST_STEP + 0.001:
                raise GiveUp("The app worked out too big a step, so it stopped.")
            self._step_to(printer, to)
        elif to > now + 0.001:
            # Go past and come back up, so slack in the screw is always on the same side.
            moves.move_bed(printer, to + 1)
            self._step_to(printer, to)
        self._remember(printer)
        return True

    @staticmethod
    def leave(printer):
        """Everything off and the bed out of the way. Fine at any moment."""
        for command in ("M104 S0", "M140 S0"):
            printer.link.ask(command)
        moves.home(printer)
        printer.link.ask("M84")

    # ---- inside ----------------------------------------------------------
    def _paper_drags(self, printer):
        """The search is over: `search.found` is where one sheet drags at this point."""
        raise NotImplementedError

    def _search_from(self, printer, gap):
        self.search = PointSearch(gap, self._expected, printer.gate.limits.z_floor)
        self._step_to(printer, gap)
        self.asking = "paper"

    def _first_height(self, limits):
        """The bed height at the first point. Said now if it could never be used, and not
        after all the other points."""
        height = round(limits.z_bottom - self.search.found, 2)
        problem = why_not_height(height, limits.usual_z_bottom)
        if problem:
            raise GiveUp(f"{POINTS[self.point][0].capitalize()}: {problem}")
        return height

    def _home(self, printer):
        moves.home(printer, "Z")                # the bed first, out of the head's way
        moves.home(printer, "X Y")

    @staticmethod
    def _step_to(printer, gap):
        """Move the bed where the last answer showed there is room. The safety gate would
        otherwise refuse to come this close on a printer that was never measured."""
        with printer.gate.close_up(gap):
            moves.move_bed(printer, gap)

    def _look(self, limits):
        """The gap at which to ask about the pencil first."""
        look = self._expected + LOOK_AT
        while self.guessing and look < limits.z_unmeasured:
            look += PENCIL              # each is one more time the pencil must fit
        return look

    def _go_to_point(self, printer):
        _, x, y = POINTS[self.point]
        self.search = None
        look = self._look(printer.gate.limits)
        if moves.gap(printer) < look:
            moves.move_bed(printer, look)
        moves.move_head(printer, x, y)
        if self.guessing:
            moves.move_bed(printer, look)       # nobody has looked yet: the gate's limit holds
        else:
            self._step_to(printer, look)
        self._looks, self.asking = 1, "pencil"
        self._remember(printer)

    def _remember(self, printer):
        self._place = printer.gate.state.position

    @staticmethod
    def _answers(printer):
        try:
            moves.check_place(printer)
        except NotAnswering:
            return False
        return True

    def _cold(self, printer):
        if printer.gate.state.heating:
            for command in ("M104 S0", "M140 S0"):      # there may be paper under the nozzle
                printer.link.ask(command)
            raise Interrupted("A heater was turned on, so the app turned it off again and ended "
                              f"{self.name[0].lower()}{self.name[1:]}.")

    def _undisturbed(self, printer, asking):
        self._cold(printer)
        state = printer.gate.state
        if self.asking != asking or not state.homed >= set("XYZ") or state.position != self._place:
            raise Interrupted("The bed or the head was moved by something else, so "
                              f"{self.name[0].lower()}{self.name[1:]} has ended.")


class PaperTest(BedRun):
    """One run of the test. It asks "pencil" and "paper", then leaves its `result`.

    again() then measures one point once more. There is no result while that goes on, so
    if it ends early there is nothing left to save, just as in the middle of the test.
    """
    name = "The paper test"

    def __init__(self):
        super().__init__()
        self.repeating = False          # only this point is measured, and then it is done
        self._heights = []

    def begin(self, printer):
        if not self._answers(printer):
            return False
        self._expected = printer.gate.limits.z_floor
        self.guessing = not printer.gate.limits.measured
        self._prepare(printer)
        self._go_to_point(printer)
        return True

    def again(self, printer, number):
        """Measure this point once more, in the same way and from the beginning."""
        if self.result is None:
            raise Interrupted("There is no finished paper test to measure a point of again.")
        self._cold(printer)
        if not self._answers(printer):
            return False
        limits = printer.gate.limits
        self.result, self.repeating, self.point = None, True, number
        others = self._heights[:number] + self._heights[number + 1:]
        self._expected = max(round(limits.z_bottom - statistics.median(others), 2), limits.z_floor)
        self.guessing = not limits.measured     # this point may be far from the others
        self._prepare(printer)
        self._go_to_point(printer)
        return True

    def _pencil_fits(self, printer, gap):
        self._search_from(printer, gap)

    def _paper_drags(self, printer):
        limits = printer.gate.limits
        if not self._heights:
            self._heights.append(self._first_height(limits))
        elif self.repeating:
            self._heights[self.point] = round(limits.z_bottom - self.search.found, 2)
        else:
            self._heights.append(round(limits.z_bottom - self.search.found, 2))
        self._expected = max(self.search.found, limits.z_floor)
        self.guessing = False           # the paper has just shown where the nozzle is
        if self.repeating or self.point == len(POINTS) - 1:
            self.asking = ""
            self.leave(printer)
            middle = round((max(self._heights) + min(self._heights)) / 2, 2)
            self.result = Result(tuple(self._heights), middle, limits.z_bottom,
                                 why_not_height(middle, limits.usual_z_bottom))
            return
        self.point += 1
        if self.point == len(POINTS) - 1:
            self._home(printer)
        self._go_to_point(printer)


def nudge(printer, by):
    """Fine-tune the saved height. Returns (old, new)."""
    gate, limits = printer.gate, printer.gate.limits
    if gate.stopped:
        raise Refused("Stopped, so nothing was changed.")
    if gate.state.heating:
        raise Refused("Turn the heaters off first. Nothing was changed.")
    _same_printer(limits)
    old = limits.z_bottom
    gate.forget_position()                  # it was worked out from the old height
    try:
        return old, bed_height.nudge(by, limits.usual_z_bottom)
    finally:
        bed_height.use(limits)


def save(printer, result, practice):
    """Save a result the person has agreed to."""
    if printer.gate.stopped:
        raise Refused("Stopped, so nothing was saved.")
    if not result.can_save:
        raise GiveUp(result.unusable or "The four points are too far apart to save a height.")
    limits = printer.gate.limits
    if practice:
        bed_height.save_practice(result.height, limits.usual_z_bottom)
        return
    _same_printer(limits)
    printer.gate.forget_position()          # it was worked out from the old height
    try:
        bed_height.save(result.height, limits.usual_z_bottom)
    finally:
        # Whatever was written, the gate uses what the next start of the app would.
        bed_height.use(limits)


def _same_printer(limits):
    """The height is saved for the chosen printer, so that must be the one it was measured on."""
    if limits.printer != bed_height.printer_key():
        raise Refused(bed_height.SWITCHED)
