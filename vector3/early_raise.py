"""Brings the bed most of the way up while the printer heats, instead of afterwards.

    lines, early = raise_early(lines)
    early           None: the file does not start like the app's profile, so it is unchanged

The profile heats first and then brings the bed up, which takes nearly a minute at the
slow speed the bed needs. The hot nozzle oozes all that time. So the first bed move in
the file is sent straight after homing, followed by moves that stop well short of the
nozzle. Only the last, short move in the file is left for when everything is hot.

The nozzle heats faster than the bed, and would sit hot and oozing until the bed is
ready. So it is switched on only when the bed is within BED_LEAD of its target. (Keeping
it warm at 150 C instead could fail: this printer's control is weak close to its
target, and reaches 190 C surely only from cold, at full power.)

Like the bed height (file_height.py), this happens as the file is read, before the
check: the lines returned here are the ones that are checked and sent. It is done only
if the file starts exactly as the profile does. Any other file keeps its own order.
"""
import re
from dataclasses import dataclass

from .gate import FIRMWARE_Z_CAP, clean

WAIT_AT = 15.0          # mm from the nozzle, where the bed waits for the heat
PIECE = 25.0            # mm, 10 s at this speed. The printer answers nothing during a move,
                        # so one long move would leave the heaters unwatched for 46 s
SPEED = 150             # mm per minute: gets past the sticky spot
BED_LEAD = 18.0         # C. In five real starts the bed took 68 to 86 s over the last 18 C, and
                        # the nozzle 83 to 91 s from cold, so the nozzle is ready just after it
NUMBER = r"\d+(?:\.\d+)?"
NOZZLE_ON = re.compile(r"M104 S0*[1-9]\d*(?:\.\d+)?", re.ASCII)
BEFORE = re.compile(rf"(?:M140 S{NUMBER}|M104 S{NUMBER}|M107|G21|G90|M82)", re.ASCII)
START = [re.compile(pattern, re.ASCII) for pattern in (
    r"G28", rf"G92 Z({NUMBER})", rf"M190 S{NUMBER}", rf"M109 S{NUMBER}", r"G92 E0",
    rf"G1 Z{FIRMWARE_Z_CAP:g} F{SPEED}", rf"G1 X{NUMBER} Y{NUMBER} F{NUMBER}",
    rf"G1 Z({NUMBER}) F{SPEED}")]
HOME, HEIGHT, FIRST_MOVE, LAST_MOVE = 0, 1, 5, 7        # places in START


@dataclass(frozen=True)
class EarlyRaise:
    """Line numbers, from 1, in the lines that are sent."""
    first: int              # the homing...
    last: int               # ...up to the move that ends where the bed waits
    origin: tuple           # for each line, the line in the file that it came from
    nozzle_on: int | None = None    # switches the nozzle on, once the bed is warm enough

    def in_file(self, number):
        """The line in the file that this line came from."""
        return number if number is None else self.origin[number - 1]


def raise_early(lines):
    """Returns (lines to check and send, EarlyRaise or None)."""
    commands, nozzle = [], []
    for at, line in enumerate(lines):
        command = clean(line)
        if command is None:
            continue
        if not commands and BEFORE.fullmatch(command):
            if command.startswith("M104"):
                nozzle.append((at, command))
            continue                            # still before the homing
        if not START[len(commands)].fullmatch(command):
            return lines, None
        commands.append((at, command))
        if len(commands) == len(START):
            break
    else:
        return lines, None
    height = float(START[HEIGHT].fullmatch(commands[HEIGHT][1])[1])
    lowest = float(START[LAST_MOVE].fullmatch(commands[LAST_MOVE][1])[1])
    # Above the cap the first move always goes up, and always ends at the same count.
    if height <= FIRMWARE_Z_CAP or lowest >= WAIT_AT:
        return lines, None
    (home, _), (after, _), (moved, move) = (commands[at] for at in (HOME, HEIGHT, FIRST_MOVE))
    new, stop = [f"{move} ; moved up here by the Vector 3 app\n"], FIRMWARE_Z_CAP
    while stop > WAIT_AT:
        stop = max(WAIT_AT, stop - PIECE)
        new.append(f"G1 Z{stop:g} F{SPEED} ; added by the Vector 3 app\n")
    last = after + 1 + len(new)
    origin = [*range(1, after + 2), *[moved + 1] * len(new)]
    head = list(lines[:after + 1])
    # Only the usual single line that switches it on. Anything else stays where it is.
    waits = len(nozzle) == 1 and NOZZLE_ON.fullmatch(nozzle[0][1])
    if waits:
        at, command = nozzle[0]
        head[at] = "; the nozzle was switched on here\n"
        new.append(f"{command} ; moved down here by the Vector 3 app\n")
        origin.append(at + 1)
    changed = [*head, *new, *lines[after + 1:moved],
               "; the first bed move was here\n", *lines[moved + 1:]]
    origin += range(after + 2, len(lines) + 1)
    return changed, EarlyRaise(home + 1, last, tuple(origin), last + 1 if waits else None)
