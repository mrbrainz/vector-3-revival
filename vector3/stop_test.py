"""The Stop test: proves Stop and the crash guard on this very printer.

Cold first, then two short, low heat tests. Each method of StopTest is one job for the
printer worker, and they only work in this order:

  raise_bed   the bed goes to the bottom, then up 50 mm. No heat.
  lower       the bed goes down again and the person presses STOP. The printer listens to
              nothing while it homes, so Stop has to restart it.
  check_bed   the person saw the bed stop. The switch at the bottom must agree.
  heat        the bed, then the nozzle, warm up a little and the person presses STOP. The
              printer must confirm it, and both readings must show that the heat is off.
  guard       the nozzle warms up a little, then this app goes silent as if it had died:
              see Supervisor.prove_guard(). The guard must have turned the heat off.

Only then can finish() record a pass. Anything else raises, and the whole test has to
be done again: nothing is kept of a test that did not go to its end.

A reading that falls is not enough to prove that the heat is off, because a heater that is
on also falls a few degrees after it overshoots. So the nozzle must also be well below
where it would be by then with the heat still on: see if_still_on().

While a heater is on there are three limits besides the usual ones: the time limits here,
a longer one in the watchdog and the temperatures in the safety gate (Supervisor.begin_trial).
Every way out turns the heat off and waits for that to be confirmed.
"""
import re
import threading
import time

from . import bed_height, moves, ports, proof
from .gate import Refused
from .link import LinkError
from .worker import heat_off_work

RAISE = 50              # mm up from the bottom, as first tried on one printer
NOZZLE_TO, BED_TO = 110, 50         # C. The heat is off long before either is reached
WARM = 45               # C: hot enough to prove something...
RISE = 15               # ...if it also rose this much
START_BELOW = dict(nozzle=45, bed=32)
BED_RISE = 3            # C before the nozzle is turned on as well
BED_SECONDS, NOZZLE_SECONDS = 60, 45        # the longest each may take over that
PRESS_SECONDS = 15      # for pressing STOP, with the heat on
HEAT_SECONDS = 130      # the watchdog ends the heat after this, whatever happens here
GUARD_SECONDS = 70
QUIET = 50              # seconds nobody talks to the printer after the guard took over

CLEARLY_BELOW = 10      # C under where it would be with the heat on
FALLEN = 5              # C under the highest reading since
LOOK_FOR = 80           # seconds at least of watching it cool...
BED_LEVEL_AFTER = 40    # ...of which the bed may still rise this long
COOL_SECONDS = 300      # give up if it is not clear by then
BOTTOM = re.compile(r"z_max:\s*([HL])")

MINUTES = "about 10 minutes, or 15 if you read everything first"
COMMANDS = f"""Connecting has already restarted the printer. After that:

1. Cold: M104 S0 and M140 S0 (heaters off), M114 (where is it?), G28 Z (bed to the bottom), \
M119 (read the switches), G90, G1 up {RAISE} mm at F150, M119.
2. Cold: M114, G28 Z. You press STOP: the app restarts the printer, then sends M104 S0, M140 S0 \
and M115 (what is it?). Then M119.
3. Short heat: M107 (nozzle fan off), M140 S{BED_TO}, and when the bed is {BED_RISE} °C warmer, \
M104 S{NOZZLE_TO}. You press STOP at about {WARM} °C: M104 S0, M140 S0, M84 (motors off).
4. Crash guard: M107, M104 S{NOZZLE_TO}. At about {WARM} °C the app lets go. The guard restarts the \
printer and sends M104 S0, M140 S0. The app connects again, which restarts it once more, and sends M104 S0, \
M140 S0, M115 and M84.

M105 (read the temperatures) goes out about once a second all the time. {NOZZLE_TO} and {BED_TO} °C are never meant \
to be reached: the heat is cut early. Heat left over usually takes the nozzle to about 85 °C."""

WHAT_IT_PROVES = (
    "It proves that the guard notices when the app is gone, can reach this printer and really turns "
    "its heat off. It cannot help if the Mac sleeps or loses power, if the USB cable comes out, or if "
    "a part inside the printer is stuck on. Only the power switch helps then.")


class NotProven(Refused):
    """The test did not show what it had to. Why, in plain words."""


def if_still_on(start, cut, heating_for, since):
    """Where the nozzle would be by now if the heat had stayed on: rising as before, to its target."""
    return min(NOZZLE_TO, cut + (cut - start) / max(heating_for, 1) * since)


class StopTest:
    """One try. `tell(what)` is called from the printer's thread: "press" when the person
    must press STOP, then "cooling", and "silent" when the guard takes over."""

    def __init__(self, supervisor, tell=None):
        self.supervisor = supervisor
        self.tell = tell or (lambda what: None)
        self.practice = not ports.is_real(supervisor.port)
        self.printer = supervisor.gate.limits.printer
        self.facts, self.readings = {}, {}
        self.over = False               # failed, cancelled or finished: no more steps
        self._cancel = threading.Event()
        self._next = "raise_bed"
        self._opened = supervisor.link.openings

    def cancel(self):
        """From any thread. The step going on ends itself, with the heat off."""
        self._cancel.set()

    # ---- the steps -------------------------------------------------------
    def raise_bed(self, printer):
        with _Step(self, "raise_bed", "lower"):
            heat_off_work(printer)
            moves.home(printer)
            self._bottom(printer, "H")
            moves.move_bed(printer, moves.gap(printer) - RAISE)
            self._bottom(printer, "L")

    def lower(self, printer):
        with _Step(self, "lower", "check_bed"):
            before = printer.last_stop
            try:
                moves.home(printer)
            except (LinkError, Refused):
                if not printer.gate.stopped:
                    raise
            else:
                if not printer.gate.stopped:
                    raise NotProven("The bed reached the bottom before STOP was pressed.")
            stopped = self._the_stop(printer, before)
            if stopped.how != "restarted":
                raise NotProven("STOP was pressed before the bed moved, or after it had arrived.")
            self.facts[proof.FACTS[0]] = True
            self._opened = printer.link.openings

    def check_bed(self, printer):
        """Only once the person has said that the bed stopped."""
        with _Step(self, "check_bed", "heat"):
            self._bottom(printer, "L", "The bed went all the way to the bottom, so this does not "
                                       "prove that STOP stopped it.")
            self.facts[proof.FACTS[1]] = self.facts[proof.FACTS[2]] = True

    def heat(self, printer):
        with _Step(self, "heat", "guard"):
            before = printer.last_stop
            start = self._start(printer)
            printer.begin_trial(HEAT_SECONDS, NOZZLE_TO, BED_TO)
            try:
                printer.link.ask("M107")
                printer.link.ask(f"M140 S{BED_TO}")
                self._warm(printer, "bed", start.bed + BED_RISE, BED_SECONDS)
                cut, heating_for = self._heat_nozzle(printer, start.nozzle)
                self.tell("press")
                self._until(lambda: printer.gate.stopped, PRESS_SECONDS,
                            "STOP was not pressed in time, so the app turned the heat off itself.")
                stopped = self._the_stop(printer, before)
            except (LinkError, Refused) as problem:
                self._early_stop(printer, before, problem)
                raise
            finally:
                self._cold(printer, before)
            if stopped.how != "asked":
                raise NotProven("The printer did not confirm STOP by itself, so the app had to restart "
                                "it. The heat is off, but this does not prove what it should.")
            self.facts[proof.FACTS[3]] = True
            self.tell("cooling")
            self._watch_it_cool(printer, start, cut, heating_for, stopped)
            self.facts[proof.FACTS[4]] = True
            self._opened = printer.link.openings

    def guard(self, printer):
        with _Step(self, "guard", "finish"):
            before = printer.last_stop
            start = self._start(printer)
            printer.begin_trial(GUARD_SECONDS, NOZZLE_TO, 0)
            try:
                printer.link.ask("M107")
                cut, heating_for = self._heat_nozzle(printer, start.nozzle)
                self.tell("silent")
                silent_at = printer.clock()
                printer.prove_guard(QUIET)
                first = self._reading(printer).nozzle
                since = printer.clock() - silent_at
                self.tell("cooling")
                most = if_still_on(start.nozzle, cut, heating_for, since) - CLEARLY_BELOW
                self.readings |= {"guard_took_over_at": cut, "nozzle_afterwards": first,
                                  "seconds_afterwards": round(since)}
                if since < QUIET or first > most:
                    raise NotProven(f"The nozzle was still at {first} °C {since:.0f} seconds after the "
                                    "guard took over, so the app cannot tell whether the guard turned "
                                    "the heat off.")
                self._until(lambda: self._undisturbed(printer).nozzle <= first - FALLEN, COOL_SECONDS,
                            "The nozzle did not cool down.")
            except (LinkError, Refused) as problem:
                self._early_stop(printer, before, problem)
                raise
            finally:
                self._cold(printer, before)
            self._undisturbed(printer)
            self.facts[proof.FACTS[5]] = True
            if printer.gate.state.heating or printer.danger:
                raise NotProven("The app could not confirm that the heat is off.")
            printer.link.ask("M84")
            self.facts[proof.FACTS[6]] = True
            self._opened = printer.link.openings

    def finish(self):
        """Record the pass, if this is still the printer it was done on."""
        with _Step(self, "finish", ""):
            if self.supervisor.danger or self.supervisor.gate.limits.printer != self.printer:
                raise NotProven(bed_height.SWITCHED)
            proof.save(self.printer, self.facts, self.readings, self.practice)
            self.over = True

    # ---- inside ----------------------------------------------------------
    def _check(self, printer):
        """Between any two looks at the printer: may the test go on?"""
        if self._cancel.is_set():
            raise NotProven("You ended the test.")
        if printer.link.restarts != self._restarts:
            raise NotProven("The printer restarted by itself.")

    def _still_the_same(self, step):
        boss = self.supervisor
        if self.over or step != self._next:
            raise NotProven("The steps of the Stop test must be done in order.")
        if boss.link.openings != self._opened:
            raise NotProven("The printer was connected again during the test.")
        if self.practice != (not ports.is_real(boss.port)) or not self.practice and (
                not self.printer or self.printer != bed_height.printer_key()):
            raise NotProven(bed_height.SWITCHED)

    def _bottom(self, printer, wanted, otherwise=""):
        """H: the bed presses the switch at the bottom. L: it does not."""
        said = BOTTOM.search(" ".join(printer.link.ask("M119")))
        if not said or said[1] != wanted:
            raise NotProven(otherwise or "The switch that tells when the bed is at the bottom did not "
                            f"read as it should ({said[1] if said else 'no answer'}). Without it the "
                            "app cannot tell whether the bed stops.")

    def _reading(self, printer):
        """The first one after a restart is often false."""
        end = time.monotonic() + 10
        while True:
            self._check(printer)
            found = printer.link.temperatures()
            if found.nozzle >= 5 and found.bed is not None and found.bed >= 5:
                return found
            if time.monotonic() > end:
                raise NotProven("The printer does not give its temperatures.")
            time.sleep(printer.poll / 2)

    def _start(self, printer):
        found = self._reading(printer)
        for part, below in START_BELOW.items():
            if getattr(found, part) >= below:
                raise NotProven(f"The {part} is still at {getattr(found, part)} °C. It must be under "
                                f"{below} °C first.")
        return found

    def _until(self, check, seconds, otherwise):
        end = self.supervisor.clock() + seconds
        while not check():
            self._check(self.supervisor)
            if self.supervisor.clock() > end:
                raise NotProven(otherwise)
            time.sleep(self.supervisor.poll / 4)

    def _warm(self, printer, part, to, seconds):
        self._until(lambda: getattr(self._undisturbed(printer), part) >= to, seconds,
                    f"The {part} did not warm up in {seconds} seconds.")

    def _undisturbed(self, printer):
        """A reading, unless Stop has ended this step."""
        if printer.gate.stopped:
            raise Refused("Stopped.")
        return self._reading(printer)

    def _heat_nozzle(self, printer, start):
        began = printer.clock()
        printer.link.ask(f"M104 S{NOZZLE_TO}")
        self._warm(printer, "nozzle", max(WARM, start + RISE), NOZZLE_SECONDS)
        return self._reading(printer).nozzle, printer.clock() - began

    def _watch_it_cool(self, printer, start, cut, heating_for, stopped):
        off_at = printer.clock()
        highest, level = cut, None
        while True:
            now = self._reading(printer)
            since = printer.clock() - off_at
            if printer.last_stop is not stopped or printer.danger:
                raise NotProven(f"The heat did not stay off. {printer.last_stop.message}")
            highest = max(highest, now.nozzle)
            if since >= BED_LEVEL_AFTER and level is None:
                level = now.bed
            if (since >= LOOK_FOR and now.nozzle <= highest - FALLEN
                    and now.nozzle <= if_still_on(start.nozzle, cut, heating_for, since) - CLEARLY_BELOW
                    and now.bed <= level + 1 and now.bed <= BED_TO - 4):
                break
            if since > COOL_SECONDS:
                raise NotProven("The temperatures did not show clearly that the heat is off. If either "
                                "is not falling, switch the printer off at its power switch.")
            time.sleep(printer.poll)
        self.readings |= {"stopped_at": cut, "highest_after": highest, "cooled_to": now.nozzle,
                          "bed_after": now.bed}

    # ---- stops and ends --------------------------------------------------
    def _the_stop(self, printer, before):
        """The Stop the person pressed, once it is over."""
        stopped = self._wait_for_stop(printer, before)
        if stopped is None:
            raise NotProven("The printer restarted by itself.")
        if not stopped.heaters_off:
            raise NotProven(stopped.message)
        if not stopped.reason.startswith("Stopped by you"):
            raise NotProven(stopped.message)
        return stopped

    def _wait_for_stop(self, printer, before):
        """None if there was none: the printer restarted by itself."""
        end = time.monotonic() + 120        # restarting the board twice, and then some
        while printer.last_stop is before:
            if printer.link.restarts != self._restarts or time.monotonic() > end:
                return None
            time.sleep(0.02)
        return printer.last_stop

    def _early_stop(self, printer, before, problem):
        """Why it really ended, if somebody stopped it: a lost command explains nothing."""
        if printer.gate.stopped and not isinstance(problem, NotProven):
            stopped = self._the_stop(printer, before)
            raise NotProven(f"STOP was pressed before this could prove anything. {stopped.message}") \
                from problem

    def _cold(self, printer, before):
        """However a heat step ends: do not leave before the heat is off, or Stop has tried."""
        try:
            if printer.gate.stopped:
                stopped = self._wait_for_stop(printer, before)
                if stopped is not None:     # it confirms it, or raises the alarm and goes on trying
                    return
            heat_off_work(printer)
        except (LinkError, Refused):
            printer.stop("The printer did not confirm that the heat is off.")
        finally:
            printer.end_trial()


class _Step:
    """In order, on the same printer and connection, and all or nothing."""

    def __init__(self, test, name, following):
        self.test, self.name, self.following = test, name, following

    def __enter__(self):
        test = self.test
        try:
            test._still_the_same(self.name)
            test._restarts = test.supervisor.link.restarts
            test._check(test.supervisor)
        except Refused:
            test.over = True
            raise

    def __exit__(self, kind, problem, _):
        if kind:
            self.test.over = True
        else:
            self.test._next = self.following


