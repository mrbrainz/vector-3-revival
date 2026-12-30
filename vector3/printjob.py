"""Printing a file: reads and checks it, then sends it and looks after it.

    job = load("cube.gcode", "PLA")         # read once; job.check has the findings
    run = PrintRun(supervisor, job, warnings_accepted=True)
    ending = run.run()                      # blocks until the print has ended
    run.cancel()                            # from another thread
    run.fed_mm                              # filament used, also after it was stopped

Only what was checked is sent: the file is never read again. Some things differ
from the file. As it is read, before the check, a file without a start and end gets the
app's own (own_start.py), the current bed height is put in (file_height.py), the bed's
long way up is moved to while the printer heats, and the nozzle is switched on only when
the bed is nearly warm (early_raise.py). And the commands
that heat AND wait (M109, M190) are sent as plain "heat" (M104, M140), and the waiting is
done here. The printer listens to nothing while it waits by itself, so neither the
watchdog nor Stop could reach it.

Every way out of run() turns the heaters off. After a finished or cancelled print the
bed then goes to the bottom. After Stop or a fault nothing moves. There is no pause: the nozzle
would sit hot on the part, with nobody needing to come back.
"""
import copy
import os
import threading
import time
from dataclasses import dataclass, field, replace
from io import BytesIO, TextIOWrapper
from itertools import takewhile
from typing import NamedTuple

from . import bed_height, ports, proof
from .early_raise import BED_LEAD, EarlyRaise, raise_early
from .file_height import FileHeight, use_current
from .filecheck import FileCheck, Finding, check_lines
from .gate import FIRMWARE_Z_CAP, Gate, Limits, Refused, State, clean
from .link import DISCONNECTED, READY, STARTING, LinkError, PrinterFault
from .own_start import ADDED, add_own

LONGEST = 80            # the printer reads 95 characters, line number and checksum included
# The fastest the printer moves, in mm per minute, whatever the file asks for.
FASTEST = (3000, 3000, 350, 10000)                  # X Y Z E
HOMING_SECONDS = {"X": 6, "Y": 6, "Z": 23}          # from the far end
HOMING_BEEPS = 5
FRONT_MARGIN = 5      # the bed stops this far short of its front limit when a print ends
FORWARD_SPEED = 3000  # mm/min, the speed used to bring the bed forward when levelling
WAIT_FOR = {"M109": ("nozzle", "M104"), "M190": ("bed", "M140")}
HEATS = {"M104": "nozzle", "M140": "bed"}
NOZZLE, BED, OTHER = "nozzle", "bed", ""

# The file decides nothing about these: they are the state the check assumed.
PRELUDE = ("M104 S0", "M140 S0", "G90", "M82", "G92 E0")
AHEAD = 5.0             # seconds of movement the printer may have in hand
ANSWER = 20.0           # seconds to wait for a reply: longer than the watchdog does
NEARLY = 2              # C below the target that will do...
NEARLY_FOR = 30.0       # ...if it stays that close for this many seconds
# Seconds without a move after which the printer is homed again. It may let its motors go
# after about 360, and then nobody knows where the bed is.
MOTORS_HOLD = 300.0
BACKS_OFF = 3.0         # mm: homing ends by raising the bed 2 mm from its switch and back

# The time left.
SETTLED = 600.0         # seconds of printing after which only the real pace counts
CLOSE = 0.15            # or it is sure already when the slicer was as close as this
WOBBLE = 0.05

GETTING_READY = "Getting ready"
HOMING = "Finding the start position"
RAISING = "Raising the bed"
WARMING = {BED: "Warming up the bed", NOZZLE: "Warming up the nozzle"}
PRINTING = "Printing"
FINISHING = "Finishing off"
CANCELLING = "Cancelling"

FINISHED, CANCELLED, STOPPED, FAILED = "finished", "cancelled", "stopped", "failed"
START_AGAIN = ("This print cannot be continued. Let everything cool, take the plastic off the "
               "bed, then print again from the beginning.")


# ---- the job ----------------------------------------------------------------
class Step(NamedTuple):
    """One command to send, or one temperature to wait for."""
    line: int               # in the lines that were checked
    command: str            # "" when waiting
    seconds: float = 0.0    # how long the printer takes over it
    feeds: bool = False
    waits: str = OTHER      # "nozzle" or "bed"
    target: float = 0.0
    raises: bool = False    # brings the bed up towards the nozzle
    enough: float | None = None     # go on from here already, below the target
    feed_mm: float = 0.0    # filament pushed out; below 0 when it is pulled back


@dataclass(frozen=True)
class Job:
    name: str
    material: str
    check: FileCheck
    steps: tuple = ()       # empty unless the file passed the check
    height: FileHeight = FileHeight()       # what was done about the bed height
    early: EarlyRaise | None = None         # the bed comes up while the printer heats
    # What the check went by, and what must still be so when the print starts:
    z_bottom: float | None = None           # the safety gate's bed height
    saved: float | None = None              # the measured one; None if there is none

    @property
    def seconds(self):
        """Printing time, as far as anybody can tell beforehand."""
        return self.check.summary.seconds or 0.0

    source: bytes = field(default=b"", repr=False)      # the whole file, as it was read


def load(path, material, limits=None):
    """Read the file once, put in what it needs, check it, and prepare exactly what was
    checked."""
    name = os.path.basename(path)
    try:
        with open(path, "rb") as file:
            source = file.read()
    except OSError as error:
        return Job(name, material, FileCheck(refusals=(
            Finding(f"The file could not be opened: {error.strerror}."),)))
    return replace(_prepared(name, source, material, limits), source=source)


def _prepared(name, source, material, limits):
    limits = copy.copy(limits or Limits())      # the bed height in it cannot change half way
    lines = list(TextIOWrapper(BytesIO(source), encoding="utf-8", errors="replace"))
    if lines and lines[0].startswith("GCDE"):
        return Job(name, material, FileCheck(refusals=(Finding(
            "This is a binary G-code file, which this printer cannot use. In PrusaSlicer, turn "
            "off 'Supports binary G-code' in the printer settings and export again."),)))
    try:
        saved = _saved_height(limits)
    except Refused as problem:
        return Job(name, material, FileCheck(refusals=(Finding(str(problem)),)))
    lines, own = add_own(lines, limits.z_bottom)
    if own.refusal:         # the rest of the check would only distract from it
        check = replace(check_lines(lines, material, limits), warnings=(), hidden_refusals=0,
                        refusals=(Finding(own.refusal),))
        return Job(name, material, check, (), FileHeight(), None, limits.z_bottom, saved)
    if own.added:
        height = _own_height(saved)
    else:
        lines, height = use_current(lines, saved, limits.usual_z_bottom)
    lines, early = (lines, None) if height.left_alone else raise_early(lines)
    # From here on there are only these lines: they are checked, and they are sent.
    check = check_lines(lines, material, limits)
    unsendable = _unsendable(lines)
    if unsendable:
        check = replace(check, refusals=check.refusals + unsendable)
    for change in filter(None, (early, own)):       # the person sees the file's own line numbers
        refusals, warnings = (tuple(replace(f, line=change.in_file(f.line)) for f in found)
                              for found in (check.refusals, check.warnings))
        check = replace(check, refusals=refusals, warnings=warnings)
    steps = _steps(lines, material, limits) if check.ok else ()
    if steps and early and early.nozzle_on:
        steps = _bed_first(steps, early.nozzle_on)
    return Job(name, material, check, steps, height, early, limits.z_bottom, saved)


def _own_height(saved):
    """What to say about the bed height in a file that got it with the app's own start."""
    if saved is None:
        return FileHeight(f"{ADDED} No bed height has been measured yet, so practice on the pretend "
                          "printer uses a typical one. A real printer needs the paper test first.")
    return FileHeight(f"{ADDED} Bed height: {saved:.2f} mm.", saved, saved)


def _bed_first(steps, nozzle_on):
    """Hold back the line that switches the nozzle on until the bed is nearly warm."""
    at = next(at for at, step in enumerate(steps) if step.line == nozzle_on)
    # The last one counts: the bed never reaches a target that was lowered again.
    target = next((float(step.command[6:]) for step in reversed(steps[:at])
                   if step.command.startswith("M140 S")), 0.0)
    if target <= BED_LEAD:
        return steps
    return (*steps[:at], Step(nozzle_on, "", waits=BED, target=target, enough=target - BED_LEAD),
            *steps[at:])


def _saved_height(limits):
    """The measured height, or None. Refuses if it is not the one the safety gate goes by."""
    try:
        saved = bed_height.saved(limits.usual_z_bottom)
    except bed_height.HeightProblem as problem:
        raise Refused(str(problem)) from problem
    if saved is not None and saved != limits.z_bottom:
        raise Refused(f"The saved bed height ({saved:.2f} mm) is not the one the app is using "
                      f"({limits.z_bottom:.2f} mm). Close the app and open it again.")
    return saved


def _unsendable(lines):
    for number, line in enumerate(lines, 1):
        command = clean(line) or ""
        if len(command) > LONGEST or not command.isascii():
            return (Finding("This line is too long for the printer, or has letters it cannot read.",
                            number, command[:40]),)
    return ()


def _steps(lines, material, limits):
    """Only for a file that has passed the check."""
    gate = Gate(limits)
    gate.choose_material(material)
    steps, speed = [], 1500.0
    # Heaters that have not been waited for since they were cold, and the
    # earliest place a missing wait may go: after the heat is set, but before
    # the nozzle goes near the bed.
    cold, set_at, first_move = {NOZZLE, BED}, {NOZZLE: 0, BED: 0}, None
    for number, line in enumerate(lines, 1):
        command = clean(line)
        if command is None:
            continue
        before = gate.state
        gate.sending(command)
        after = gate.state
        name, *words = command.split(" ")
        if name in ("G0", "G1"):
            for word in words:
                if word[0] == "F":
                    speed = float(word[1:])
            feed_mm = after.position[3] - before.position[3]
            feeds = feed_mm > 0
            if first_move is None:
                first_move = len(steps)
            if feeds and cold:
                places = {part: max(set_at[part], first_move) for part in cold
                          if _target(after, part) > 0}
                # Later places first, so that the earlier ones stay right.
                for part in sorted(places, key=lambda p: (places[p], p), reverse=True):
                    steps.insert(places[part], Step(number, "", waits=part,
                                                    target=_target(after, part)))
                cold.clear()
            steps.append(Step(number, command, _move_seconds(before, after, speed), feeds,
                              raises=after.position[2] < before.position[2] - 1, feed_mm=feed_mm))
            continue
        part, plain = WAIT_FOR.get(name, (OTHER, name))
        steps.append(Step(number, " ".join([plain, *words]), _other_seconds(name, words)))
        part_set = part or HEATS.get(name)
        if not part_set:
            continue
        target = _target(after, part_set)
        set_at[part_set] = len(steps)
        if part and target > 0:
            steps.append(Step(number, "", waits=part, target=target))
            cold.discard(part)
        if part_set == NOZZLE and target < limits.min_nozzle_target:
            cold.add(NOZZLE)
            first_move = None
    return tuple(steps)


def _target(state, part):
    return state.nozzle_target if part == NOZZLE else state.bed_target


def _move_seconds(before: State, after: State, speed):
    change = [abs(b - a) for a, b in zip(before.position, after.position)]
    length = sum(c * c for c in change[:3]) ** 0.5 or change[3]
    return 60 * max(length / max(speed, 10), *(c / top for c, top in zip(change, FASTEST)))


def _other_seconds(name, words):
    if name == "G28":
        axes = [w[0] for w in words] or HOMING_SECONDS
        return HOMING_BEEPS + sum(HOMING_SECONDS[axis] for axis in axes)
    if name == "G4":
        return sum(float(w[1:]) / (1000 if w[0] == "P" else 1) for w in words)
    return 0.0


# ---- printing it --------------------------------------------------------------
@dataclass(frozen=True)
class Progress:
    phase: str
    percent: int = 0                    # of the printing time, not of the file
    seconds_left: float | None = None   # of printing, not counting warming up
    part: str = OTHER                   # what is being waited for...
    target: float = 0.0                 # ...and how hot it must get
    raising: float | None = None        # seconds until the bed is up, while it comes up
    line: int = 0                       # the last one sent, counted as in the lines checked
    left_is_sure: bool = False          # else it is likely to take longer: say "at least"


# Where the bed is when a print has ended.
LOWERED, NOT_LOWERED, NOT_MOVED = "lowered", "not lowered", "not moved"
# What was lost.
CONNECTION, RESTARTED = "connection", "restarted"
# Reasons for a stop that are no fault. Any other one is, and gives the print's ending its name.
BY_YOU = "Stopped by you"
NO_FAULT = (BY_YOU, "Still trying to turn the heaters off", "Closing.", "The app ended.")


@dataclass(frozen=True)
class Ending:
    kind: str               # finished, cancelled, stopped or failed
    heading: str
    detail: str
    heaters_off: bool
    # What is known, for the pages to say in their own words. Not sure counts as the worst.
    reason: str = ""        # why it ended, in the words of the first stop; "" if as intended
    bed: str = NOT_LOWERED  # LOWERED only once the printer has confirmed it
    plastic: bool = True    # the first plastic was sent, or was about to be
    line: int = 0           # the last one sent, counted as in the lines checked
    complete: bool = False  # the printer has confirmed that the last plastic is down
    lost: str = ""          # CONNECTION, RESTARTED or "". The motors let go after any stop, so
                            # "" does not mean that the printer knows where the nozzle is


class _Cancel(Exception):
    pass


class PrintRun:
    """One print of one job. Use it once."""

    def __init__(self, supervisor, job, warnings_accepted=False, on_progress=None, clock=None):
        self.supervisor, self.link, self.job = supervisor, supervisor.link, job
        self.warnings_accepted = warnings_accepted
        self.on_progress = on_progress or (lambda progress: None)
        self.clock = clock or supervisor.clock
        self._silence = supervisor.gate.limits.watchdog["silence_seconds"]
        self._cancel = threading.Event()
        self._still_until = 0.0     # when the moves sent so far should be over
        self._asked_at = 0.0        # for the temperatures, in real time
        self._told_at = 0.0
        self._phase = None
        self._done = 0.0            # seconds of movement sent
        self._line = 0              # the last line of the job that was sent
        self._out = 0.0             # mm of filament out just now, after pulling some back
        self.fed_mm = 0.0           # the most that was out: what this print has used so far
        self._total = sum(step.seconds for step in job.steps) or 1.0
        self._began = None          # when the first plastic was laid down
        self._before = 0.0          # seconds of movement before then
        self._waited = 0.0          # time spent waiting for heat since then
        self._left, self._sure = 0.0, False     # what was last said about the time left
        self._moved = False         # the printer has been told to move
        self._all_fed = False       # the last line with plastic has been accepted
        self._complete = False      # and is certainly over
        self._still = False         # every move sent is certainly over
        self._lowered = False       # the bed is certainly down, to stay there
        self._last_moved = 0.0      # when the last move sent should be over
        self._bed_waits = False     # the bed is up, and waits for the heat
        self._raised_at = 0.0       # when the bed should be up

    def cancel(self):
        """Ends the print tidily: heaters off, bed to the bottom, motors off."""
        self._cancel.set()

    def run(self):
        """Print, and return an Ending. Raises Refused if it may not even start."""
        self._may_start()
        self._restarts, self._last_stop = self.link.restarts, self.supervisor.last_stop
        tell, self._why = self.supervisor.on_event, []

        def hear(kind, detail):
            if kind == "stopping":
                self._why.append(detail)
            tell(kind, detail)

        self.supervisor.on_event = hear
        try:
            return self._run()
        finally:
            self.supervisor.on_event = tell

    def _run(self):
        cancelled = False
        try:
            self._tell(GETTING_READY)
            self.link.begin_print()
            try:
                if ports.is_real(self.supervisor.port):
                    self._print()
                else:       # practice needs no measured height: see proof.why_not_print()
                    with self.link.gate.close_up(self.link.gate.limits.z_floor):
                        self._print()
            except _Cancel:
                cancelled = True
            self._tell(CANCELLING if cancelled else FINISHING)
            lowered = self._shut_down()
        except Exception as problem:        # whatever it was, the heat goes off
            return self._broken(problem)
        finally:
            self.link.end_print()
        if not cancelled:
            return Ending(FINISHED, "The print is finished", "The heaters are off. Wait until the "
                          "bed has cooled down before you take the part off.", True,
                          **self._facts())
        bed = ("The heaters are off and the bed has been lowered to the bottom." if lowered else
               "The heaters are off. The bed was not moved.")
        facts = self._facts()
        if not lowered:
            facts["bed"] = NOT_MOVED
        return Ending(CANCELLED, "The print was cancelled", f"{bed} {START_AGAIN}", True, **facts)

    def _may_start(self):
        check, gate = self.job.check, self.link.gate
        if not check.ok or not self.job.steps:
            raise Refused("This file did not pass the check, so it cannot be printed.")
        if check.warnings and not self.warnings_accepted:
            raise Refused("Read the warnings about this file first.")
        if gate.material is None or gate.material.name != self.job.material:
            raise Refused(f"This file was checked for {self.job.material}, but that is not the "
                          "material chosen now. Check it again.")
        why_not = proof.why_not_print(self.supervisor.port, gate.limits)
        if why_not:
            raise Refused(why_not)
        if (gate.limits.z_bottom, _saved_height(gate.limits)) != (self.job.z_bottom, self.job.saved):
            raise Refused("The bed height has changed since this file was checked. Check it again.")
        if gate.stopped:
            raise Refused("The printer is stopped. Press Carry on first.")
        if self.link.state != READY:
            raise Refused("The printer is not connected, or not answering.")

    # ---- sending ----------------------------------------------------------
    def _print(self):
        for command in PRELUDE:
            self._send(command)
        self._read()
        last_feed = max(at for at, step in enumerate(self.job.steps) if step.feeds)
        for at, step in enumerate(self.job.steps):
            if step.waits:
                self._wait_for(step)
                continue
            self._let_moves_catch_up()
            if step.feeds and self._began is None:
                self._began, self._before = self.clock(), self._done - self._moving_for()
            if at > last_feed:
                phase = FINISHING
            elif self._began is not None:
                phase = PRINTING
            else:
                phase = self._getting_ready(self.job.steps, at)
            self._tell(phase)
            self._send(step.command, step.seconds)
            self._done, self._line = self._done + step.seconds, step.line
            self._out += step.feed_mm
            self.fed_mm = max(self.fed_mm, self._out)
            self._all_fed = at >= last_feed
            if self.job.early:
                self._bed_waits = step.line == self.job.early.last or (
                    self._bed_waits and not _moves(step.command))
            self._read_if_due()

    def _getting_ready(self, steps, at):
        """The phase for a step before the first plastic."""
        if steps[at].command.startswith("G28"):
            return HOMING
        if not steps[at].raises:
            return GETTING_READY
        left = sum(step.seconds for step in takewhile(lambda step: step.raises, steps[at:]))
        self._raised_at = self.clock() + self._moving_for() + left
        return RAISING

    def _home_again_if_due(self):
        """Before the printer lets its motors go: home, and bring the bed up again."""
        if not self._bed_waits or self.clock() - self._last_moved < MOTORS_HOLD:
            return
        early, before = self.job.early, self.link.gate.state
        steps = [step for step in self.job.steps if early.first <= step.line <= early.last]
        for at, step in enumerate(steps):
            self._let_moves_catch_up()
            self._tell(self._getting_ready(steps, at))
            self._send(step.command, step.seconds)
            self._read_if_due()
        # The rest of the file was checked from that very place.
        if self.link.gate.state != before:
            raise LinkError("The bed did not come back to the same place.")

    def _send(self, command, seconds=0.0):
        now = self.clock()
        self._still_until = max(now, self._still_until) + seconds
        busy = self._still_until - now
        if busy > 2:                # the printer may be too busy to answer for a while
            self.supervisor.expect_busy(busy + self._silence)
        self._moved = self._moved or _moves(command)
        self._still = self._still and not _moves(command)
        self.link.print_line(command, timeout=busy + ANSWER)
        if command.startswith(("G28", "G4")):
            self._still_until = self.clock()        # confirmed only when it is over
            self._still, self._complete = True, self._all_fed
        if _moves(command):
            self._last_moved = self._still_until

    def _moving_for(self):
        return max(0.0, self._still_until - self.clock())

    def _let_moves_catch_up(self):
        """Keep the printer at most a few seconds ahead, reading temperatures meanwhile."""
        while self._moving_for() > AHEAD:
            self._pause_for_a_poll()
            self._read()
            self._tell(self._phase)
        self._check_cancel()

    def _read_if_due(self):
        if time.monotonic() - self._asked_at >= self.supervisor.poll:
            self._read()

    def _read(self):
        self._asked_at = time.monotonic()
        return self.link.print_temperatures(timeout=self._moving_for() + ANSWER)

    def _pause_for_a_poll(self):
        if self._cancel.wait(self.supervisor.poll):
            raise _Cancel

    def _check_cancel(self):
        if self._cancel.is_set():
            raise _Cancel

    def _wait_for(self, step):
        """Until the heater is there. The watchdog judges whether it is heating properly."""
        began, close_since, hits = self.clock(), None, 0
        goal = step.target if step.enough is None else step.enough
        most = self.supervisor.gate.limits.watchdog["unused_minutes"] * 60 * 0.9
        while True:
            self._check_cancel()
            self._home_again_if_due()
            self._tell(WARMING[step.waits], step.waits, step.target)
            degrees = getattr(self._read(), step.waits)     # None: cannot be trusted yet
            now = self.clock()
            hits = hits + 1 if degrees is not None and degrees >= goal else 0
            if degrees is None or degrees < goal - NEARLY:
                close_since = None
            elif close_since is None:
                close_since = now
            if hits >= 2 or (close_since is not None and now - close_since >= NEARLY_FOR):
                break
            if now - began > most:
                last = "" if degrees is None else f" The last reading was {degrees:g} C."
                raise LinkError(f"The {step.waits} did not reach {step.target:g} C and stay there "
                                f"in {most / 60:.0f} minutes.{last}")
            self._pause_for_a_poll()
        if self._began is not None:
            self._waited += self.clock() - began

    # ---- ending -----------------------------------------------------------
    def _shut_down(self):
        """Heat off first, then the bed to the bottom and to the front, then the motors.
        True if it is at the bottom.

        The file usually lets the motors go, so nobody knows exactly where the bed is. Homing
        needs no known place: it only takes the bed DOWN, away from the nozzle, until its
        switch. Then the bed goes to the back to find its place, and comes forward so the
        part is easy to reach. The head stays where it is.
        """
        self._send("M104 S0")
        self._send("M140 S0")
        lowered = self._may_lower()
        # Above the firmware's cap even a sideways move raises the bed, so home Z again
        # first: that only takes the bed down, and the count comes back under the cap.
        if lowered and not (self._at_bottom() and self._within_cap()):
            self._send("G28 Z", _other_seconds("G28", ["Z"]))
        self._lowered = lowered and self._still     # if not, a move down may still be going on
        if lowered:
            self._send("G28 Y", _other_seconds("G28", ["Y"]))
            self._lowered = True
            self._send(f"G1 Y{self._front():g} F{FORWARD_SPEED}")
        self._send("M107")
        self._send("M84")
        return lowered

    def _within_cap(self):
        return self.link.gate.state.position[2] <= FIRMWARE_Z_CAP + 0.001

    def _front(self):
        return self.link.gate.limits.y_max - FRONT_MARGIN

    def _may_lower(self):
        """Not if this print moved nothing. Nor if the part is so tall that it could touch
        the nozzle even at the bottom, as homing ends by coming up a little."""
        if self._began is None:
            return self._moved
        return self.job.check.summary.size[2] <= self.link.gate.limits.z_bottom - BACKS_OFF

    def _at_bottom(self):
        state = self.link.gate.state
        return ("Z" in state.homed
                and state.position[2] + state.offset[2] >= self.link.gate.limits.z_bottom - 0.1)

    def _facts(self):
        """What an Ending says about the bed and the part."""
        bed = LOWERED if self._lowered else NOT_LOWERED if self._moved else NOT_MOVED
        return dict(bed=bed, plastic=self._began is not None, line=self._line,
                    complete=self._complete)

    def _broken(self, problem):
        """Anything but a tidy ending. Make sure the heat is off, and say what happened."""
        self.link.end_print()
        supervisor = self.supervisor
        restarted = self.link.restarts != self._restarts
        if restarted:
            stopped = supervisor.stop("The printer restarted by itself.")
        elif self._stopped_by_somebody():
            stopped = self._their_stop(problem)
        else:
            stopped = supervisor.stop(_plain_words(problem))
        detail = stopped.message
        no_cable = "Lost the connection" in f"{problem} {stopped.reason}"
        if no_cable:
            detail += (" Plugging the cable back in restarts the printer, and it then no longer "
                       "knows where the nozzle is.")
        detail += f" The bed was not lowered, so the nozzle may be touching the print. {START_AGAIN}"
        # A Stop that failed has closed the port, and could not open it again.
        gone = no_cable or stopped.how == "failed" and self.link.state in (DISCONNECTED, STARTING)
        facts = dict(self._facts(), reason=stopped.reason,
                     lost=RESTARTED if restarted else CONNECTION if gone else "")
        if stopped.reason.startswith(BY_YOU):
            return Ending(STOPPED, "The print was stopped", detail, stopped.heaters_off, **facts)
        return Ending(FAILED, "The print has failed", detail, stopped.heaters_off, **facts)

    def _stopped_by_somebody(self):
        return (self.supervisor.gate.stopped
                or self.supervisor.last_stop is not self._last_stop)

    def _their_stop(self, problem):
        """Stop, the watchdog or closing the app got there first: wait for the result. If a
        fault stops the print and somebody presses Stop at that moment, it is still the fault.
        And Stop is still Stop if the app is closed just after it."""
        end = time.monotonic() + 90         # restarting the board twice, and then some
        while self.supervisor.last_stop is self._last_stop:
            if time.monotonic() > end:
                return self.supervisor.stop("Stopping the printer took too long.")
            time.sleep(0.02)
        if not self._fault(problem):
            time.sleep(0.05)            # one that had to wait for that stop begins at once
        stopped, why = self.supervisor.last_stop, tuple(self._why)
        by_you = next((reason for reason in why if reason.startswith(BY_YOU)), "")
        first = why[0] if why else stopped.reason
        return replace(stopped, reason=self._fault(problem) or by_you or first)

    def _fault(self, problem):
        """The first real one, or ""."""
        if isinstance(problem, PrinterFault) or str(problem).startswith("Lost the connection"):
            return _plain_words(problem)
        return next((why for why in self._why if not why.startswith(NO_FAULT)), "")

    # ---- telling ----------------------------------------------------------
    def _tell(self, phase, part=OTHER, target=0.0):
        now = time.monotonic()
        if phase == self._phase and now - self._told_at < 0.25:
            return
        self._phase, self._told_at = phase, now
        done = max(0.0, self._done - self._moving_for()) if self._began is not None else 0.0
        share = min(1.0, done / self._total)
        # 100 % is kept for the end, when the heaters are off as well.
        percent = min(99, int(share * 100))
        raising = max(0.0, self._raised_at - self.clock()) if phase == RAISING else None
        seconds, sure = self._time_left(done)
        self.on_progress(Progress(phase, percent, seconds, part, target,
                                  raising, self._line, sure))

    def _time_left(self, done):
        """(seconds, sure): the slicer's estimate at first, and more and more the real pace.

        Checked against eight real prints. Early on it is a little short, so until the pace is
        known it is not sure. Once it is, it stays sure: the words must not change to and fro.
        """
        if self._phase in (CANCELLING, FINISHING):
            return None, False
        expected = self.job.seconds or self._total
        if self._began is None:
            return expected, False
        spent = self.clock() - self._began - self._waited
        pace = expected / self._total           # real seconds for each worked-out second
        printed = done - self._before           # the clock did not run before that
        if printed > 0:
            real, share = spent / printed, done / self._total
            settled = printed >= SETTLED or abs(real / pace - 1) <= CLOSE
            self._sure = self._sure or share >= 0.5 or share >= 0.1 and settled
            trust = min(1.0, printed / SETTLED)
            pace = (1 - trust) * pace + trust * real
        left = (self._total - done) * pace
        # A little more than last time is only wobble. Really slower counts.
        if not self._left <= left <= self._left * (1 + WOBBLE):
            self._left = left
        return self._left, self._sure


def _moves(command):
    return command.startswith(("G0", "G1", "G28"))


def _plain_words(problem):
    if isinstance(problem, PrinterFault):
        if problem.code == 1:
            return "The printer cannot read the nozzle temperature. Its sensor may be unplugged."
        return f"The printer reported a fault: {problem}."
    if isinstance(problem, (LinkError, Refused)):
        return str(problem)
    return f"Something went wrong in the app: {problem!r}."
