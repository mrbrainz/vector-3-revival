"""Clearing a jam: the job itself, without a page.

The stuck piece is pushed down and out, hot: that worked on 2026-12-23, and pulling did not.

  a try      the nozzle at [jam] nozzle in limits.toml, small pushes until something comes out,
             then more until it is clean
  last test  a smooth line at the usual heat of the plastic. For PLA the nozzle cools down first,
             ABS is tested in the same heating

Heat is on only between a press of the person and _leave(), which turns it off and checks that it
did. If that fails, or the cable comes out, the app's own Stop takes over. The printer is claimed
from the first press until the job ends, also while the nozzle cools before the last test.

A page shows `step`, calls the methods named after the answers, and looks again at every `changed`.
"""
import time
from typing import NamedTuple

from PySide6.QtCore import QObject, Qt, QTimer, Signal

from . import link as L
from . import proof
from .gate import Refused
from .safety import too_warm
from .worker import GUARD_GONE, in_plain_words


class Test(NamedTuple):
    """The last test of one plastic: as it is loaded on the Filament page (MELTS there)."""
    heat_to: int
    hot_enough: int
    coldest: int
    seconds: int


TESTS = {"PLA": Test(190, 187, 180, 240), "ABS": Test(225, 222, 220, 360)}

HOT_ENOUGH = 3          # this far under the setting counts as hot: the watchdog says the same
PUSH_MM, PUSH_SPEED = 3, 40         # what worked on 2026-12-23
FIRST_PUSHES, FIRST_COLDEST = 8, 220    # it took 8, at readings from 220 on
CLEAN_PUSHES, CLEAN_COLDEST = 24, 210   # it took 24, at readings from 210 on
TEST_MM, TEST_SPEED, TEST_FEEDS = 5, 60, 4
HEAT_SECONDS = 360      # to get there, or the heat goes off
SPARE_SECONDS = 15      # the job ends a try this long before the watchdog would, with a Stop
OFF_SECONDS = 15        # for the printer to confirm the heat is off
SETTLE_SECONDS = 0.5    # a second press in a hurry must not answer a question nobody has read
STALE_SECONDS = 3       # a click older than this no longer counts
COLD = 50               # before a try: the person has just had their hands at the nozzle
NAME = "Clearing the jam"


class _Heating:
    """One heating. `over` is also read by the printer's thread."""

    def __init__(self, plastic, heat_to, jam):
        self.plastic, self.heat_to, self.jam = plastic, heat_to, jam
        self.over = False


def heat_work(heating):
    def work(printer):
        if heating.over:
            return
        chosen = printer.link.gate.material
        if chosen is None or chosen.name != heating.plastic:
            raise Refused("The plastic was changed, so nothing was heated.")
        if heating.jam:
            printer.begin_jam()
        try:
            printer.link.ask("M107")        # the printer starts with the nozzle fan on
            if not heating.over:
                printer.link.ask(f"M104 S{heating.heat_to}")
        finally:
            if heating.jam and printer.gate.state.nozzle_target <= 0:
                printer.end_jam()           # it never got as far as heating
    return work


def push_work(heating, mm, speed, coldest):
    """The work says whether it pushed. If not, nothing is wrong: the nozzle has to get hotter."""
    clicked = time.monotonic()

    def work(printer):
        link = printer.link
        if heating.over:
            return False
        if time.monotonic() - clicked > STALE_SECONDS:
            raise Refused("The printer was busy for too long after your click, so nothing was "
                          "pushed.")
        if link.temperatures().nozzle < max(coldest, link.gate.limits.min_nozzle_target):
            return False
        link.ask("G92 E0")
        if heating.over:
            return False
        link.ask(f"G1 E{mm} F{speed}")
        # Moves are confirmed before they happen. This is confirmed after.
        link.ask("G4 P1", timeout=mm / speed * 60 + 8)
        link.ask("G92 E0")
        return True
    return work


class JamJob(QObject):
    """Keep one for as long as the app runs: it counts the tries."""
    changed = Signal()                          # look at everything again
    _finished = Signal(str, object, object)     # step, _Heating, Future

    # The steps. What the person can do in each is in brackets.
    IDLE = "idle"                   # nothing is hot (start_try)
    HEATING = "heating"             # to the heat for a jam
    READY = "ready"                 # (push)
    PUSHING = "pushing"
    DID_IT_COME = "did it come"     # (push = nothing yet, it_came)
    IS_IT_CLEAN = "is it clean"     # (push = not yet, it_is_clean)
    COOLING = "cooling"             # the heat is off, too warm for the last test yet
    TEST_NEXT = "test next"         # cool enough (start_test)
    TEST_HEATING = "test heating"
    TEST_READY = "test ready"       # (push)
    TEST_PUSHING = "test pushing"
    IS_IT_SMOOTH = "is it smooth"   # (push until 4 are done, then it_is_smooth. it_is_poor always)
    TURNING_OFF = "turning off"     # waits for the printer to confirm it
    ENDED = "ended"                 # see `outcome`, `why` and `what_next`
    HOT = (HEATING, READY, PUSHING, DID_IT_COME, IS_IT_CLEAN, TEST_HEATING, TEST_READY,
           TEST_PUSHING, IS_IT_SMOOTH)
    WAITS_FOR_A_PUSH = (READY, DID_IT_COME, IS_IT_CLEAN, TEST_READY, IS_IT_SMOOTH)

    # How it ended
    CLEARED = "cleared"             # the last test was smooth
    NOTHING_CAME = "nothing came"   # after all the first pushes
    NOT_CLEAN = "not clean"         # after all the pushes for that
    POOR = "poor"                   # it came out, but the last test was not smooth
    LEFT = "left"                   # the person stopped it, or went to another page
    UNUSED = "unused"               # nobody pressed anything
    TIME_UP = "time up"             # the minutes for one heating, a try or the last test
    TOO_SLOW = "too slow"           # it did not get hot enough in time
    PROBLEM = "problem"             # `why` says what
    STOPPED = "stopped"             # by STOP, a restart, a lost cable or closing the app

    def __init__(self, worker, parent=None):
        super().__init__(parent)
        self._worker = worker
        self._claim = self._heating = None
        self.step, self.outcome, self.why = self.IDLE, "", ""
        self.tries = 0                  # begun since the last jam was cleared
        self.pushes = 0                 # done in this part of the job
        self.came_out = False           # and clean: only the last test is missing
        self.nozzle = None              # the last reading
        self._plastic = ""              # what was pushed through
        self._busy = ""
        self._back_to = ""              # the step a push was asked in
        self._then = None               # what to do once the heat is off
        self._deadline = self._try_ends = None
        self._since = 0.0
        self._finished.connect(self._job_finished, Qt.ConnectionType.QueuedConnection)
        worker.reading.connect(self._show_reading)
        worker.state_changed.connect(self._show_state)
        worker.busy_changed.connect(self._show_busy)
        worker.stopping.connect(self._stopping)
        worker.restarted.connect(self._stopping)
        self._clock = QTimer(self, interval=200)
        self._clock.timeout.connect(self._tick)

    # ---- what a page may ask --------------------------------------------------
    @property
    def rules(self):
        return self._worker.limits.jam

    @property
    def hot(self):
        """Leaving the page now must end the job: call leave()."""
        return self.step in self.HOT

    @property
    def going_on(self):
        """The job has the printer."""
        return self.step not in (self.IDLE, self.ENDED)

    @property
    def seconds_left(self):
        """Until the heat goes off by itself, or None."""
        ends = [each for each in (self._deadline, self._try_ends) if each is not None]
        return max(0, round(min(ends) - time.monotonic())) if self.hot and ends else None

    @property
    def coldest(self):
        """The reading a push needs now."""
        if self.step in (self.TEST_READY, self.TEST_PUSHING, self.IS_IT_SMOOTH):
            # In the same heating as the pushes, so what was hot enough for them is enough.
            return CLEAN_COLDEST if self._heating.jam else TESTS[self._plastic].coldest
        return CLEAN_COLDEST if self.step == self.IS_IT_CLEAN else FIRST_COLDEST

    @property
    def pushes_left(self):
        if self.step in (self.TEST_READY, self.TEST_PUSHING, self.IS_IT_SMOOTH):
            most = TEST_FEEDS
        else:
            most = (CLEAN_PUSHES if self.IS_IT_CLEAN in (self.step, self._back_to)
                    else FIRST_PUSHES)
        return max(0, most - self.pushes)

    @property
    def settled(self):
        """Whether an answer counts yet. leave() always does."""
        return time.monotonic() - self._since >= SETTLE_SECONDS

    @property
    def can_push(self):
        """Also False while the nozzle is a little too cool: that passes, or the heat goes off."""
        if self.step not in self.WAITS_FOR_A_PUSH or self._busy:
            return False
        if not self.pushes_left:        # then it only says "still not", and nothing moves
            return self.step in (self.DID_IT_COME, self.IS_IT_CLEAN)
        return self.nozzle is not None and self.nozzle >= self.coldest

    @property
    def what_next(self):
        """After the end: "test" (only the last test is missing), "try", or "" for neither."""
        if self.step != self.ENDED or self.outcome == self.CLEARED:
            return ""
        if self.came_out:
            return "test"
        return "try" if self.rules and self.tries < self.rules["tries"] else ""

    def why_no_try(self):
        """Why a try cannot start now, in plain words, or ""."""
        if self.rules and self.tries >= self.rules["tries"]:
            return (f"The app has tried {self.tries} times and stops here. More tries can make it "
                    "worse. Ask somebody who knows 3D printers.")
        why = self._why_not()
        if why:
            return why
        if self.nozzle >= COLD:
            return f"The nozzle is still at {self.nozzle} °C. Wait until it is under {COLD} °C."
        return ""

    def why_no_test(self):
        """Why the last test cannot start now, in plain words, or ""."""
        if not self.came_out:
            return "The stuck piece has to come out first."
        why = self._why_not()
        if not why and self._worker.link.gate.material.name != self._plastic:
            why = (f"The last test is for {self._plastic}. Choose {self._plastic} on the Filament "
                   "page.")
        return why or too_warm(self.nozzle)

    # ---- what the person presses ---------------------------------------------
    def start_try(self):
        """Heat for a jam. The page has made sure that everything is ready, and the person stays."""
        if self.going_on or self.why_no_try() or not self._take_the_printer():
            return
        self.tries += 1
        self.came_out = False
        self._plastic = self._worker.link.gate.material.name
        self._heat(self.HEATING, self.rules["nozzle"], HEAT_SECONDS, jam=True)

    def push(self):
        """One press, one push. On a question it also says: not yet."""
        if not (self.can_push and self.settled and self._in_time()):
            return
        if not self.pushes_left:
            self._leave(self.NOTHING_CAME if self.step == self.DID_IT_COME else self.NOT_CLEAN)
            return
        testing = self.step in (self.TEST_READY, self.IS_IT_SMOOTH)
        mm, speed = (TEST_MM, TEST_SPEED) if testing else (PUSH_MM, PUSH_SPEED)
        work = push_work(self._heating, mm, speed, self.coldest)
        self._back_to = self.step
        self._go(self.TEST_PUSHING if testing else self.PUSHING, self.rules["unused_seconds"])
        self._submit(work, "Moving filament")

    def it_came(self):
        """Something came out of the nozzle, whatever its colour."""
        if self._answers(self.DID_IT_COME):
            self.pushes = 0
            self._go(self.IS_IT_CLEAN, self.rules["unused_seconds"])

    def it_is_clean(self):
        if self._answers(self.IS_IT_CLEAN):
            self.came_out, self.pushes = True, 0
            if TESTS[self._plastic].heat_to == self._heating.heat_to:
                self._go(self.TEST_READY, self.rules["unused_seconds"])
            else:
                # Turned straight down, the reading dips so far below that the watchdog may stop it.
                self._heat_off(self._cool_down)

    def start_test(self):
        """Heat for the last test: from its own step, or later, after an end without it."""
        if self.step == self.TEST_NEXT:
            if self.why_no_test():
                return
        elif self.going_on or self.why_no_test() or not self._take_the_printer():
            return
        test, self.pushes = TESTS[self._plastic], 0
        self._heat(self.TEST_HEATING, test.heat_to, test.seconds)   # by the usual rules

    def it_is_smooth(self):
        if self._answers(self.IS_IT_SMOOTH) and not self.pushes_left:
            self.tries = 0
            self.came_out = False
            self._leave(self.CLEARED)

    def it_is_poor(self):
        if self._answers(self.IS_IT_SMOOTH):
            self.came_out = False           # it needs another try, not another test
            self._leave(self.POOR)

    def leave(self):
        """"Stop and turn the heat off", or going to another page. Fine at any time."""
        if self.hot:
            self._leave(self.LEFT)
        elif self.step in (self.COOLING, self.TEST_NEXT):   # the heat is off already
            self._end(self.LEFT)
        elif self.step == self.TURNING_OFF and self._then == self._cool_down:
            self._then = lambda: self._end(self.LEFT)

    # ---- inside: heating and leaving ---------------------------------------------
    def _why_not(self):
        link = self._worker.link
        if link.state == L.DISCONNECTED:
            return "Connect to a printer first."
        if link.state != L.READY:
            return "Wait until the printer is ready."
        if self._worker.guard_gone:
            return GUARD_GONE
        if link.gate.stopped:
            return "Press Carry on at the top of the window first."
        if self._claim is None and self._worker.in_the_way():
            return self._worker.in_the_way()
        locked = proof.why_not_heat(self._worker.supervisor.port, self._worker.limits)
        if locked:
            return locked
        if not self.rules:
            return "The limits for clearing a jam are missing."
        if link.gate.material is None:
            return "Choose the plastic first."
        if link.gate.material.name not in TESTS:
            return f"This app cannot do this with {link.gate.material.name} yet."
        if self._busy:
            return "Wait until the printer has finished what it is doing."
        if link.gate.state.heating:
            return "A heater is already on for something else. Finish that first, or press STOP."
        if self.nozzle is None:
            return "Wait until the app has read the nozzle's temperature."
        return ""

    def _take_the_printer(self):
        self._claim = self._worker.claim(NAME)
        return self._claim is not None

    def _heat(self, step, heat_to, seconds, jam=False):
        self.outcome = self.why = self._back_to = ""
        self.pushes = 0
        self._heating = _Heating(self._plastic, heat_to, jam)
        # For the last test too, whatever its heat: never longer than this at a time.
        self._try_ends = time.monotonic() + self.rules["minutes"] * 60 - SPARE_SECONDS
        self._go(step, seconds)
        self._submit(heat_work(self._heating), "Heating the nozzle")

    def _answers(self, step):
        return self.step == step and self.settled and self._in_time()

    def _in_time(self):
        """Else the heat is about to go off."""
        left = self.seconds_left
        return left is None or left > 0

    def _leave(self, outcome, why=""):
        """The one way out of the hot steps: heat off, then say how it went."""
        self._heat_off(lambda: self._end(outcome, why))

    def _heat_off(self, then):
        self._heating.over = True
        self._then = then
        self._try_ends = None
        self._go(self.TURNING_OFF, OFF_SECONDS)
        self._watch(self._claim.heat_off())     # let in even if the claim has ended

    def _cool_down(self):
        self._go(self.COOLING)
        self._look_if_cool()

    def _look_if_cool(self):
        if self.step == self.COOLING and self.nozzle is not None and not too_warm(self.nozzle):
            self._go(self.TEST_NEXT)

    def _end(self, outcome, why=""):
        if self._heating is not None:
            self._heating.over = True
        if self._claim is not None:
            self._claim.release()
        self._claim = self._then = self._try_ends = None
        self.outcome, self.why = outcome, why
        self._go(self.ENDED)

    def _stop_instead(self, reason):
        self._end(self.STOPPED, reason)
        self._worker.stop_printer(reason)

    # ---- when things go wrong, or somebody walks away ----------------------------
    def _job_finished(self, step, heating, future):
        if heating is not self._heating or step != self.step:
            return                      # it belongs to something already left
        if future.cancelled():
            self._end(self.STOPPED)     # dropped by Stop or closing, which turn the heat off
            return
        problem = future.exception()
        if step == self.TURNING_OFF:
            if problem:
                self._stop_instead("The printer did not confirm that the heat is off.")
            else:
                self._then()
        elif problem:
            self._leave(self.PROBLEM, in_plain_words(problem))
        elif step in (self.PUSHING, self.TEST_PUSHING) and not future.result():
            self._go(self._back_to, self.rules["unused_seconds"])
        elif step in (self.PUSHING, self.TEST_PUSHING):
            self.pushes += 1
            after = {self.READY: self.DID_IT_COME, self.TEST_READY: self.IS_IT_SMOOTH}
            self._go(after.get(self._back_to, self._back_to), self.rules["unused_seconds"])

    def _tick(self):
        now = time.monotonic()
        if self.hot and self._try_ends is not None and now >= self._try_ends:
            self._leave(self.TIME_UP)
        elif self._deadline is None or now < self._deadline:
            self.changed.emit()         # the time left
        elif self.step == self.TURNING_OFF:
            self._stop_instead("The printer did not confirm that the heat is off.")
        elif self.step in (self.HEATING, self.TEST_HEATING):
            self._leave(self.TOO_SLOW)
        else:
            self._leave(self.UNUSED)

    # ---- news from the worker ---------------------------------------------------
    def _show_reading(self, reading):
        self.nozzle = reading.nozzle
        if self.hot and self.step not in (self.HEATING, self.TEST_HEATING) \
                and self._worker.link.gate.state.nozzle_target != self._heating.heat_to:
            self._leave(self.PROBLEM, "Something else in the app changed the nozzle's heat.")
        elif self.step in (self.HEATING, self.TEST_HEATING):
            if (self._worker.link.gate.state.nozzle_target == self._heating.heat_to
                    and not self._busy and reading.nozzle is not None
                    and reading.nozzle >= self._heating.heat_to - HOT_ENOUGH):
                self._go(self.READY if self.step == self.HEATING else self.TEST_READY,
                         self.rules["unused_seconds"])
        self._look_if_cool()
        self.changed.emit()

    def _show_state(self, state):
        if state in (L.DISCONNECTED, L.STARTING):
            self.nozzle = None
        if state == L.DISCONNECTED and self.going_on:
            if self.hot or self.step == self.TURNING_OFF:
                # Not left to the watchdog: if "heat off" was lost on the way, the app would
                # believe it had worked.
                self._stop_instead("Lost the connection to the printer.")
            else:
                self._end(self.STOPPED, "Lost the connection to the printer.")
        self.changed.emit()

    def _show_busy(self, doing):
        self._busy = doing
        self.changed.emit()

    def _stopping(self, _):
        if self.going_on:
            self._end(self.STOPPED)     # the message at the top of the window says the rest

    # ---- small things ---------------------------------------------------------------
    def _submit(self, work, doing):
        self._watch(self._claim.submit(work, doing))

    def _watch(self, future):
        step, heating = self.step, self._heating
        future.add_done_callback(lambda future: self._tell_finished(step, heating, future))

    def _tell_finished(self, step, heating, future):
        try:
            self._finished.emit(step, heating, future)
        except RuntimeError:
            pass                        # the window is already gone

    def _go(self, step, seconds=None):
        self.step, self._since = step, time.monotonic()
        self._deadline = time.monotonic() + seconds if seconds else None
        self._clock.start() if seconds else self._clock.stop()
        self.changed.emit()
