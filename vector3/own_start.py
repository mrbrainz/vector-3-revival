"""Puts the app's own start and end in a print file that has none, as its lines are read.

    lines, own = add_own(lines, height)     # height: the bed height the safety gate goes by
    own.added       the start and end were put in; the file on disk is never touched
    own.refusal     "" or why this file cannot be printed, in plain words. No line is changed
    own.in_file(n)  the line in the file that line n of the new lines came from, or None

The Vector 3 needs a start of its own: find the bed, set its measured height, come up
slowly, draw a line. With this, a slicer only has to know the bed, the nozzle, the
filament and the temperatures, and its start and end boxes stay empty.

This comes first. The bed height (file_height.py), the early raise (early_raise.py), the file
check and the safety gate treat the added lines like any others, so they are checked too.

A start is never mixed with another one: homing twice, or a height counted from
somewhere else, could go wrong. So a file is only touched if it has no start and no end
at all. One that finds the bed and sets a height is left to the check, as before.
"""
import math
import re
from bisect import bisect
from dataclasses import dataclass

from .gate import clean

# The same as in the slicer profile (printer/). A test compares them.
START = """; Vector 3 start, put in by the app
M140 S{bed}
M104 S{nozzle}
M107
G21
G90
M82
G28
G92 Z{height:.2f}
M190 S{bed}
M109 S{nozzle}
G92 E0
G1 Z130 F150
G1 X10 Y15 F3000
G1 Z0.3 F150
G1 Y80 E5.3 F600
G92 E0
"""
END = """; Vector 3 end, put in by the app
M104 S0
M140 S0
M107
G91
G1 E-2 F1800
G1 Z5 F150
G90
G28 X Y
M84
"""
ADDED = "The app adds its own start and end to this file."

NUMBER = r"-?(?:\d+\.?\d*|\.\d+)"
HEAT = re.compile(rf"M(?:(104|109)|140|190) S({NUMBER})", re.ASCII)
MOVE = re.compile(r"G[01](?: .*)?")
# What slicers write by themselves before the first move and after the last one.
FAN = r"M107|M106(?: S\d+(?:\.\d+)?)?"             # also after a bridge, so maybe last of all
BEFORE = re.compile(rf"G21|G90|M8[23]|M105|{FAN}|G92 E0", re.ASCII)
AFTER = re.compile(rf"M8[23]|M105|{FAN}|G92 E0|M104 S0|M140 S0|G[01](?: [EZF]{NUMBER})+",
                   re.ASCII)
MOST = 5.0              # mm. Before the first line of plastic a slicer only goes to its first
                        # layer and pulls the filament back a little. More is a start of its own
SIDEWAYS = re.compile(rf"G[01](?: [XYF]{NUMBER})+", re.ASCII)
LAST_STEP = 2.0         # mm. After an outside wall PrusaSlicer steps 0.4 mm into the part by
                        # itself. Going further, to park the head, is an end of its own
SLICER_LINES = 20       # the slicer gives its name in the first few

OTHER_START = ("This file was made for another printer, {}. In your slicer, choose your Vector 3 "
               'printer and slice again. If it is already chosen, empty its "Start G-code" and "End '
               'G-code" boxes first: this app adds the right ones.')
IN_THE_AIR = "and would print in the air above the bed"
NOT_SAFELY = "and may not start safely on this one"
ONE_BOX = ('This file has its own {} but no {}. Empty both the "Start G-code" and "End G-code" boxes '
           "in your slicer, then slice again.")
IN_PRUSASLICER = " They are under Printer Settings, Custom G-code."
NO_BED = ("This file does not say how warm the bed should be. Set the bed temperature in your slicer "
          "(50 °C for PLA), then slice again.")
NO_NOZZLE = ("This file does not say how hot the nozzle should be. Set the nozzle temperature in your "
             "slicer (190 °C for PLA), then slice again.")
TWO = ("This file sets two {} temperatures before it starts, and the app cannot tell which one is "
       "right. Set one in your slicer, then slice again.")


@dataclass(frozen=True)
class OwnStart:
    added: bool = False
    refusal: str = ""
    origin: tuple = ()      # for each new line, its line in the file, or None

    def in_file(self, number):
        return self.origin[number - 1] if self.origin and number is not None else number


def add_own(lines, height):
    """Returns (lines to check and send, OwnStart)."""
    commands = [(at, command) for at, command in enumerate(map(clean, lines)) if command]
    prints = [place for place, (_, command) in enumerate(commands) if _prints(command)]
    if not prints:
        return lines, OwnStart()                        # nothing to print: the check says so
    first, last = prints[0], prints[-1]
    homes = [place for place, (_, command) in enumerate(commands) if _finds_bed(command)]
    heights = [place for place, (_, command) in enumerate(commands) if _sets_height(command)]
    has_end = _has_end([command for _, command in commands], last)

    if homes and homes[0] < first:
        if _loses_height(homes, heights, prints):
            return lines, OwnStart(refusal=_other(IN_THE_AIR, lines))
        # Our start, or one that works like it.
        return lines, OwnStart(refusal="" if has_end else _one_box("start", "end", lines))
    if not _empty_start(commands[:first]) or any(_places(command) for _, command in commands[first:last]):
        return lines, OwnStart(refusal=_other(NOT_SAFELY, lines))
    if has_end:
        return lines, OwnStart(refusal=_one_box("end", "start", lines))

    heats = {"bed": {}, "nozzle": {}}                   # {temperature: its first line}
    dropped = set()
    for at, command in commands[:first]:
        found = HEAT.fullmatch(command)
        if found:
            heats["nozzle" if found[1] else "bed"].setdefault(float(found[2]), at)
            dropped.add(at)
    for part, missing in (("bed", NO_BED), ("nozzle", NO_NOZZLE)):
        if not any(heats[part]):
            return lines, OwnStart(refusal=missing)
        if len(heats[part]) > 1:
            return lines, OwnStart(refusal=TWO.format(part))
    return _put_in(lines, height, dropped, *(next(iter(heats[part].items())) for part in heats))


def _put_in(lines, height, dropped, bed, nozzle):
    (bed, bed_at), (nozzle, nozzle_at) = bed, nozzle
    # So that the check and the picture know these lines are not the part.
    mark = [";TYPE:Custom\n"] if any(line.startswith(";TYPE:") for line in lines) else []
    start = mark + START.format(bed=f"{bed:g}", nozzle=f"{nozzle:g}", height=height).splitlines(True)
    end = mark + END.splitlines(True)
    body = ["; heated in the app's start instead\n" if at in dropped else line
            for at, line in enumerate(lines)]
    if not body[-1].endswith("\n"):
        body[-1] += "\n"
    # A temperature that is refused should point to the line it came from.
    origin = [bed_at + 1 if line.startswith(("M140", "M190")) else
              nozzle_at + 1 if line.startswith(("M104", "M109")) else None for line in start]
    origin += [*range(1, len(lines) + 1), *[None] * len(end)]
    return [*start, *body, *end], OwnStart(True, "", tuple(origin))


# ---- what a command does ---------------------------------------------------------
def _words(command):
    name, *words = command.split(" ")
    return name, {word[0]: word[1:] for word in words}


def _number(text):
    return float(text) if re.fullmatch(NUMBER, text, re.ASCII) else 0.0


def _prints(command):
    """Moves over the bed while it feeds."""
    if not MOVE.fullmatch(command):
        return False
    _, values = _words(command)
    return "E" in values and ("X" in values or "Y" in values)


def _finds_bed(command):
    name, values = _words(command)
    return name == "G28" and ("Z" in values or not values.keys() & {"X", "Y"})


def _sets_height(command):
    """Or tries to: the safety gate refuses anything but a number, and says why."""
    name, values = _words(command)
    return name == "G92" and bool(values.get("Z"))


def _sets_place(command):
    name, values = _words(command)
    return name == "G92" and (not values or bool(values.keys() & {"X", "Y", "Z"}))


def _places(command):
    return command.startswith("G28") or _sets_place(command)


def _loses_height(homes, heights, prints):
    """Finding the bed throws the height away, so it must be set again before anything is
    printed. All three are places in the file, in order."""
    for home in homes:
        printed = bisect(prints, home)
        height = bisect(heights, home)
        if printed < len(prints) and (height == len(heights) or heights[height] > prints[printed]):
            return True
    return False


def _has_end(commands, last):
    """Anything more after the last plastic than a slicer writes by itself with an empty box."""
    after = commands[last + 1:]
    if not any(SIDEWAYS.fullmatch(command) for command in after):
        return not all(AFTER.fullmatch(command) for command in after)
    if "G91" in commands[:last]:
        return True                                     # hard to say how far it goes
    place = {}
    for command in reversed(commands[:last + 1]):
        if MOVE.fullmatch(command):
            values = _words(command)[1]
            place = {axis: _number(values[axis]) for axis in "XY" if axis in values} | place
            if len(place) == 2:
                break
    else:
        return True
    gone = 0.0
    for command in after:
        if SIDEWAYS.fullmatch(command):
            values = _words(command)[1]
            to = {axis: _number(values.get(axis, str(place[axis]))) for axis in "XY"}
            gone += math.dist(place.values(), [to[axis] for axis in place])
            place = {axis: to[axis] for axis in place}
        elif not AFTER.fullmatch(command):
            return True
    return gone > LAST_STEP


def _empty_start(commands):
    """Only what a slicer writes by itself with an empty box."""
    for _, command in commands:
        if MOVE.fullmatch(command):
            values = _words(command)[1]
            if any(_number(values.get(axis, "0")) > MOST for axis in "ZE"):
                return False
        elif not (HEAT.fullmatch(command) or BEFORE.fullmatch(command)):
            return False
    return True


# ---- what to tell the person ------------------------------------------------------
def _hint(lines):
    return IN_PRUSASLICER if any("PrusaSlicer" in line for line in lines[:SLICER_LINES]) else ""


def _other(why, lines):
    return OTHER_START.format(why) + _hint(lines)


def _one_box(there, missing, lines):
    return ONE_BOX.format(there, missing) + _hint(lines)
