"""Where a print may pause to change the filament, and the commands to do it.

    places = pause.find(job.steps, job.material, limits)    # once, when the file is loaded
    spot = places.after(at)         # the next place to pause, at or after step `at`, or None
    places.why_not(at)              # "" or why it cannot pause now, in plain words. During the
                                    # first layer after() already gives the first place to come
    spot.at, spot.seconds           # pause before step `at`, after so many seconds of movement

Then, in this order. Each is a tuple of commands; the waiting is for whoever sends them:

    pause(spot, places)     the bed goes down, the head to the parking place, the fan off
    pull_out()              one push of the motor backwards. Again and again, until it is free
    cool_down()             nozzle off, fan on. Wait until it is cool enough for hands
    let_go()                everything off. Lift the hood only once the printer has confirmed it
    come_back(spot, places) hood closed: bed heat on, find the bed and the sides again, park
    warm_up(spot)           the nozzle too. Wait for both
    push_in()               one push of new filament. Again and again, until it flows
    carry_on(spot, places)  fill the tip, go to the very spot, set everything as it was
    is_back(gate.state, spot)       must be True before the next step of the job is sent

If places.pile_in_the_way(spot), the plastic that flowed out has to be taken off the bed before
carry_on(): cool_down(), let_go(), come_back() and warm_up() once more. It takes about ten
minutes, so say so before the pause begins.

This module talks to no printer, has no clock and decides nothing about heat being safe: the
safety gate checks each of these commands like any other, and the watchdog watches.

A place to pause is just before the nozzle starts a new line, after it has moved there without
printing. The slicer has already stopped the flow there, so nothing is cut in the middle, and
the next step of the file starts the line as it always does.

Two ways of counting height are used here. A "gap" is the real one, from the nozzle to the
bed. A Z is what the file counts, which is the same unless the file has numbered it otherwise.
"""
import math
from bisect import bisect_left
from dataclasses import dataclass, field, replace
from typing import NamedTuple

from .gate import FIRMWARE_Z_CAP, Gate, Limits, State

LOWER = 40.0            # mm that the bed goes down, if there is that much room
LEAST_ROOM = 25.0       # mm it must be able to go down, below the highest plastic
CLEAR = 10.0            # mm over the highest plastic is enough to move sideways...
PILE = 25.0             # ...but the pile of new plastic at the parking place needs this much
LOW = 20.0              # mm. Higher up than this the pile is no longer in the nozzle's way...
BESIDE = 10.0           # ...unless it lies on the part, or leans on it: closer than this
PIECE = 25.0            # mm: a longer move is cut up, as the printer answers nothing meanwhile
SLOW, FAST = 150, 3000  # mm a minute, for the bed's height and for moving sideways
FEED_MM, FEED_SPEED, PULL_SPEED = 5, 60, 1800   # as on the Filament page, and as slicers pull back
MOST_PULLED = 20.0      # mm. A file that has pulled back more than this is up to something else
SAME_LAYER = 0.05       # mm
SAME = 0.001            # what the printer is told is rounded a little
# Where the head may wait: a corner, X and Y in mm.
CORNERS = ((10, 130), (130, 130), (130, 20), (10, 20))

TOO_EARLY = "The print can pause once its first layer is done."
TOO_TALL = ("The part is too tall now to change the filament: the bed cannot go down far enough "
            "to make room under the nozzle.")
NO_MORE = "There is no place left in this print where it can pause."


class Spot(NamedTuple):
    """A place to pause, and all there is to put back afterwards."""
    at: int             # the step that comes next
    seconds: float      # of movement in the steps before it
    state: State        # what the gate believes there
    fan: float          # 0 to 255
    speed: float        # mm a minute, for a move that does not say
    pulled: float       # mm of filament the file has pulled back
    top: float          # the gap at the highest plastic so far

    @property
    def gap(self):
        return self.state.position[2] + self.state.offset[2]


@dataclass(frozen=True)
class Places:
    spots: tuple = ()
    park: tuple = CORNERS[0]            # X and Y of the corner with the most room for the pile
    room: float = 0.0                   # mm from there to the part, or to where the head passes low
    limits: Limits = field(default=None, repr=False)
    last_too_tall: int = -1             # the last step where only the height was in the way
    last_near: int = -1                 # the last step that passes low over the parking place

    def after(self, at):
        found = bisect_left(self.spots, at, key=lambda spot: spot.at)
        return self.spots[found] if found < len(self.spots) else None

    def why_not(self, at):
        if self.spots and at < self.spots[0].at:
            return TOO_EARLY
        if self.after(at):
            return ""
        return TOO_TALL if at <= self.last_too_tall else NO_MORE

    def pile_in_the_way(self, spot):
        """The pile of new plastic could be hit later: cool down once more and take it off."""
        return spot.at <= self.last_near


# ---- where --------------------------------------------------------------------
def find(steps, material, limits=None):
    """Every place where these steps may be interrupted. They have passed the file check."""
    limits = limits or Limits()
    gate = Gate(limits)
    gate.choose_material(material)
    found, too_tall = [], []
    waiting = []                        # places that depend on the line that comes next
    low, part = [], []                  # (step, from x y, to x y): moves near the bed, plastic
    seconds, fan, speed = 0.0, 0.0, 1500.0
    out = most_out = 0.0                # mm of filament, however the file counts
    top = 0.0
    plastic = travelled = started = False       # started: past the line drawn at the start
    first = None                        # the gap of the first layer of the part
    for at, step in enumerate(steps):
        if step.waits:
            continue
        before = gate.state
        gate.sending(step.command)
        after = gate.state
        name, *words = step.command.split(" ")
        if name in ("G0", "G1"):
            fed = after.position[3] - before.position[3]
            sideways = after.position[:2] != before.position[:2]
            gap = min(_gap(before), _gap(after))
            if fed > 0 and travelled and _sure(before) and most_out - out <= MOST_PULLED:
                waiting.append(Spot(at, seconds, before, fan, speed, max(0.0, most_out - out), top))
            if fed <= 0 and sideways:
                travelled, started = True, started or plastic
            elif fed > 0:
                travelled = False
            if fed > 0 and sideways:
                # Only now is it clear in which layer the places before this line are: the
                # nozzle may still have been lifted there.
                plastic = True
                if started:
                    part.append((at, _place(before), _place(after)))
                    first = gap if first is None else first
                    for spot in waiting if gap > first + SAME_LAYER else ():
                        room = _reach(spot.state, limits) - max(spot.gap, spot.top)
                        if room < LEAST_ROOM:
                            too_tall.append(spot.at)
                        else:
                            found.append(spot)
                top, waiting = max(top, _gap(after)), []
            if gap < LOW:
                low.append((at, _place(before), _place(after)))
            out += fed
            most_out = max(most_out, out)
            speed = next((float(word[1:]) for word in words if word[0] == "F"), speed)
        elif name == "G28" and _gap(before) < LOW:
            # The published firmware homes X and then Y, in whatever order they are asked for.
            start, end = _place(before), _place(after)
            low += [(at, start, (end[0], start[1])), (at, (end[0], start[1]), end)]
        elif name == "M106":
            fan = next((float(word[1:]) for word in words if word[0] == "S"), 255.0)
        elif name == "M107":
            fan = 0.0
        seconds += step.seconds
    low = [move for move in low if found and move[0] >= found[0].at]    # no pile before that
    park, room = _parking(low + part)
    near = next((at for at, a, b in reversed(low) if _distance(park, a, b) < PILE), -1)
    if any(_distance(park, a, b) < BESIDE for _at, a, b in part):
        near = part[-1][0]
    return Places(tuple(found), park, room, limits, max(too_tall, default=-1), near)


def _gap(state):
    return state.position[2] + state.offset[2]


def _place(state):
    return state.position[0] + state.offset[0], state.position[1] + state.offset[1]


def _sure(state):
    """The app knows where everything is."""
    return state.homed == frozenset("XYZ") and not state.too_high


def _reach(state, limits):
    """The biggest gap the bed can go down to, by the printer's own count at this place."""
    return min(FIRMWARE_Z_CAP + state.offset[2], limits.z_bottom)


def _parking(moves):
    """The corner that is furthest from all of these, and how far that is."""
    rooms = [(min((_distance(corner, a, b) for _at, a, b in moves), default=0.0), corner)
             for corner in CORNERS]
    room, corner = max(rooms, key=lambda one: one[0])
    return corner, room


def _distance(point, a, b):
    """From a point to the nearest place on a line between two others."""
    along = b[0] - a[0], b[1] - a[1]
    length = along[0] ** 2 + along[1] ** 2
    part = ((point[0] - a[0]) * along[0] + (point[1] - a[1]) * along[1]) / length if length else 0
    part = min(1.0, max(0.0, part))
    return math.hypot(point[0] - a[0] - part * along[0], point[1] - a[1] - part * along[1])


# ---- the commands ---------------------------------------------------------------
def pause(spot, places):
    """Down first, then sideways, clear of everything printed so far."""
    z, up = spot.state.position[2], spot.state.offset[2]
    down = min(_reach(spot.state, places.limits), max(spot.gap + LOWER, spot.top + LEAST_ROOM))
    x, y = (mm - offset for mm, offset in zip(places.park, spot.state.offset))
    return ("G90", *_height(z, down - up), f"G1 X{_mm(x)} Y{_mm(y)} F{FAST}", "M107", "M82")


def pull_out():
    return _feed(-FEED_MM)


def push_in():
    return _feed(FEED_MM)


def cool_down():
    return "M104 S0", "M106 S255"


def let_go():
    return "M107", "M140 S0", "M84"


def come_back(spot, places):
    """As at the start of a print, but with a cold nozzle. From here on Z is the gap."""
    x, y = places.park
    top = min(FIRMWARE_Z_CAP, places.limits.z_bottom)
    return (f"M140 S{_mm(spot.state.bed_target)}", "G28 Z", "G28 X Y",
            f"G92 Z{_mm(places.limits.z_bottom)}", f"G1 Z{_mm(top)} F{SLOW}",
            f"G1 X{x} Y{y} F{FAST}", *_height(top, _above(spot)))


def warm_up(spot):
    return (f"M104 S{_mm(spot.state.nozzle_target)}",)


def carry_on(spot, places):
    """Sideways over the spot, straight down onto it, and then every setting as it was."""
    state = spot.state
    x, y = _place(state)
    pulled = (f"G1 E-{_mm(spot.pulled)} F{PULL_SPEED}",) if spot.pulled > SAME else ()
    counts = [axis + _mm(state.position[at]) for at, axis in enumerate("XYZ")
              if abs(state.offset[at]) > SAME / 10]
    return (*_feed(FEED_MM), *pulled,
            f"G1 X{_mm(x)} Y{_mm(y)} F{FAST}", *_height(_above(spot), spot.gap),
            f"M106 S{_mm(spot.fan)}" if spot.fan else "M107",
            " ".join(["G92", *counts, f"E{_mm(state.position[3])}"]),
            "M83" if state.relative_e else "M82", "G91" if state.relative else "G90",
            f"G1 F{_mm(spot.speed)}")


def is_back(state, spot):
    """The gate believes what it believed before the pause."""
    was = spot.state
    numbers = zip((*state.position, *state.offset), (*was.position, *was.offset))
    same = replace(state, position=was.position, offset=was.offset) == was
    return same and all(abs(now - then) <= SAME for now, then in numbers)


def _above(spot):
    """The gap at the parking place before carrying on: over the part, and over the pile."""
    return max(spot.top + CLEAR, spot.gap + CLEAR, PILE)


def _feed(mm):
    # Counted from 0, so it is this much whatever came before. G4 is answered when it is over.
    return "G92 E0", f"G1 E{mm} F{FEED_SPEED}", "G4 P1", "G92 E0"


def _height(start, end):
    """To another Z, in pieces."""
    pieces = max(1, math.ceil(abs(end - start) / PIECE - 1e-9))
    return tuple(f"G1 Z{_mm(start + (end - start) * piece / pieces)} F{SLOW}"
                 for piece in range(1, pieces + 1))


def _mm(value):
    text = f"{value:.5f}".rstrip("0").rstrip(".")
    return "0" if text == "-0" else text
