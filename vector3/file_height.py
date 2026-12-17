"""Puts the app's current bed height in a print file's lines, as they are read.

    lines, height = use_current(lines, saved, usual)
    height.text         what was done and why, for the person

A slicer writes the bed height into every file (G92 Z, straight after homing),
so a file goes out of date when the height changes. The file on disk is never
touched. A SMALLER height keeps the nozzle HIGHER; a wrong one can drive the
nozzle into the bed. So the line is replaced only if it is the only one, in
exactly the form and place the app's profile writes it, and nothing else in the file
could depend on the old height. Otherwise nothing is changed, and the file
check judges the file as it is.
"""
import re
from dataclasses import dataclass

from . import bed_height
from .gate import ALLOWED, FIRMWARE_Z_CAP, clean

LINE = re.compile(r"G92 Z(\d{3}(?:\.\d{1,3})?)[ \t]*(?:;.*)?\n?", re.ASCII)
HOMING = re.compile(r"G28(?: [XYZ])*")      # a number after the letter could mean something else
FILAMENT_ONLY = re.compile(r"G92 E-?(?:\d+\.?\d*|\.\d+)", re.ASCII)
SAME = 0.005            # mm


@dataclass(frozen=True)
class FileHeight:
    text: str = ""
    sliced: float | None = None     # the height in the file, if its line was understood
    used: float | None = None       # the height to be sent; None: whatever the file says
    left_alone: bool = False        # there is a current height, but it could not be put in

    @property
    def replaced(self):
        return self.used is not None and self.used != self.sliced


class _LeaveAlone(Exception):
    """Why the file is not changed, in plain words."""


def use_current(lines, saved, usual):
    """`saved` is the measured height, or None. Returns (lines to check and send, FileHeight).

    `usual` is z_bottom in limits.toml.
    """
    if saved is None:
        return lines, FileHeight("No bed height has been measured yet. For practice on the pretend "
                                 "printer, the height in the file is used as it is. A real printer "
                                 "needs the paper test first.")
    try:
        at, sliced = _find(lines, usual)
        if abs(sliced - saved) < SAME:
            return lines, FileHeight(f"Bed height: {sliced:.2f} mm. The file already has the "
                                     "current height.", sliced, sliced)
        # The firmware caps Z at 130 on every move. Above that the first move always
        # ends at the same count, whatever the height was. Below it, the start moves
        # in the file would do something else than they did with the old height.
        if min(sliced, saved) <= FIRMWARE_Z_CAP:
            raise _LeaveAlone(f"it was sliced at {sliced:.2f} mm and the current height is "
                              f"{saved:.2f} mm, and the start moves are only sure to suit both if "
                              f"both are over {FIRMWARE_Z_CAP:g} mm")
    except _LeaveAlone as reason:
        return lines, FileHeight(
            f"The app did not put the current bed height ({saved:.2f} mm) in this file: {reason}. "
            "The height in the file is used as it is.", left_alone=True)
    used = round(saved, 2)
    changed = list(lines)
    changed[at] = f"G92 Z{used:.2f} ; put in by the Vector 3 app. The file says {sliced:g}\n"
    return changed, FileHeight(
        f"Bed height: {used:.2f} mm. This file was sliced at {sliced:.2f} mm; the app will use "
        f"{used:.2f} mm. The file itself is not changed.", sliced, used)


def _find(lines, usual):
    """Where the height line is, and the height in it. Raises _LeaveAlone if in any doubt."""
    commands = [(at, command) for at, command in enumerate(map(clean, lines)) if command]
    homings, heights = [], []           # places in `commands`
    for place, (at, command) in enumerate(commands):
        name, *words = command.split(" ")
        where = f"line {at + 1} ({command[:40]})"
        if name not in ALLOWED:
            raise _LeaveAlone(f"{where} is not a command the app knows")
        if name == "G28":
            if not HOMING.fullmatch(command):
                raise _LeaveAlone(f"{where} is an unusual way to find the start position")
            if not words or "Z" in words:
                homings.append(place)
        elif name == "G92" and not FILAMENT_ONLY.fullmatch(command):
            if not LINE.fullmatch(lines[at]):
                raise _LeaveAlone(f"{where} sets the position in an unusual way")
            heights.append(place)
    if not heights:
        raise _LeaveAlone("it has no line that sets the height (G92 Z)")
    if len(heights) > 1:
        raise _LeaveAlone(f"it sets the height {len(heights)} times")
    if len(homings) != 1:
        raise _LeaveAlone("it sends the bed to the bottom more than once" if homings else
                          "it never sends the bed to the bottom (G28)")
    if heights[0] != homings[0] + 1:
        raise _LeaveAlone("the height is not set straight after the bed goes to the bottom (G28)")
    _check_first_move(commands, heights[0])
    at = commands[heights[0]][0]
    sliced = float(LINE.fullmatch(lines[at])[1])
    try:
        bed_height.check(sliced, usual)
    except bed_height.HeightProblem:
        raise _LeaveAlone(f"the height in it ({sliced:g} mm) is too far from what the app "
                          f"expects ({usual:g} mm)") from None
    return at, sliced


def _check_first_move(commands, height):
    """A first bed move "by so much", not "to there", would be worked out from the old height."""
    relative = False
    for place, (at, command) in enumerate(commands):
        name, *words = command.split(" ")
        if name in ("G90", "G91"):
            relative = name == "G91"
        if relative and place == height:
            raise _LeaveAlone("the height is set while moves are relative (G91)")
        if place > height and name in ("G0", "G1") and any(word[0] == "Z" for word in words):
            if relative:
                raise _LeaveAlone(f"the first bed move, line {at + 1} ({command[:40]}), is relative, "
                                  "so it depends on the old height")
            return
