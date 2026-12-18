"""The measured bed height: how far the bed is from the nozzle when it is at the bottom.

Zero is where one sheet of paper drags, so the nozzle is still about 0.1 mm clear
of the bed there.

It differs from printer to printer, so each has its own, kept by the printer's USB
identity (chosen.py). The paper test saves it in this person's settings folder:
- heights/<printer>.toml. The safety gate and the file check use it instead of
  z_bottom in limits.toml. Nothing is printed on a real printer without it.
- vector3_prusaslicer.ini, the finished slicer profile for the chosen printer. It
  is made from the template in the project and the height, never edited, so the
  app can make it again whenever the template is improved: see refresh_profile().
Prints sent from this app use the first one, whatever the file says: see file_height.py.

Heights used to be in one file, measured_height.toml, whatever the printer. It goes to
the first printer chosen after that: see adopt_old().

limits.toml itself is only ever changed by the owner, and a measurement far
from the number there is refused.
"""
import datetime as dt
import os
import re
import tomllib
from pathlib import Path

from . import chosen
from .chosen import SETTINGS
from .chosen import write as _write

HEIGHTS = SETTINGS / "heights"
OLD_HEIGHT = SETTINGS / "measured_height.toml"
NOT_USED = SETTINGS / "measured_height_not_used.toml"
PRACTICE = SETTINGS / "practice"        # results from the pretend printer, used by nothing
PROFILE = SETTINGS / "vector3_prusaslicer.ini"
TEMPLATE = Path(__file__).resolve().parents[1] / "printer" / "vector3_template_do_not_import.ini"

# How far a measurement may be from z_bottom in limits.toml. Too high a number
# would let the bed be pushed into the nozzle, so there is little room upwards.
MOST_ABOVE, MOST_BELOW = 1.0, 5.0

# Fine-tuning after a print, in mm from the last paper test. At the paper test's
# zero the nozzle is only about 0.1 mm clear of the bed, so it may go no closer
# than that. A HIGHER nozzle is a SMALLER bed height.
STEP, MOST_HIGHER, MOST_LOWER = 0.1, 0.5, 0.1

# What the template has instead of a height. PrusaSlicer takes it for one of its own
# settings, does not know it and will not export. If another program let it through,
# the safety gate refuses it, and the printer reads it as 0: the same as no new height
# at all, which leaves the nozzle millimetres above the bed. Small letters only: the
# printer would take a capital X, Y, Z or E inside it for an axis.
UNFILLED = "[bed_height_not_measured]"
# In the profile the whole start code is one line, with \n written out.
G92 = re.compile(r"(?m)^(start_gcode = .*?\\nG92 Z)([\d.]+)((?:(?!\\n).)*)")
HOLE = re.compile(r"(?m)^(start_gcode = .*?\\nG92 Z)" + re.escape(UNFILLED) + r"(?:(?!\\n).)*")
ONLY_IN_TEMPLATE = re.compile(r"(?m)^#!.*\n")

CHOOSE_FIRST = "Choose your printer first, in the Printer panel."
MEASURE_FIRST = ("The bed height has not been measured on this printer yet, so the app will not print "
                 "on it. Do the paper test first, in the Paper test panel. It finds how far the bed "
                 "is from the nozzle. That is different on every printer, and a wrong number can "
                 "push them into each other.")
SWITCHED = ("Another printer has been chosen since the app connected. Close the app and open it "
            "again.")
UNFINISHED = ("This file was made with the empty slicer profile from the project, which has no bed "
              "height. Do the paper test, import the profile the app makes after it, and slice again.")


class HeightProblem(ValueError):
    """The height cannot be used or saved, in plain words."""


def check(height, usual):
    """`usual` is z_bottom in limits.toml. Returns the height, or raises."""
    if not isinstance(height, (int, float)) or isinstance(height, bool) \
            or not usual - MOST_BELOW <= height <= usual + MOST_ABOVE + 1e-6:
        raise HeightProblem(f"A bed height of {height} mm is too far from what the app expects "
                            f"({usual:g} mm) to be trusted.")
    return float(height)


def printer_key():
    """Stands for the chosen printer, "" if there is none."""
    device = chosen.remembered()
    return device.key if device else ""


def height_file():
    """The chosen printer's. With none chosen, the old one that still waits for a printer:
    good enough for practice, and nothing real can be connected then."""
    key = printer_key()
    return HEIGHTS / f"{key}.toml" if key else OLD_HEIGHT


def is_measured():
    """Whether the chosen printer has a height of its own."""
    return bool(printer_key()) and height_file().exists()


def adopt_old():
    """Give the height from before there were several printers to the chosen one.

    The file is moved, all at once, so only one printer can ever get it. ports.remember()
    and app.py call this, so that it goes to the first printer chosen even if the app
    died before it could be moved. Once any printer has a height, an old file that turns
    up again (from a backup, say) could be anybody's: it is put aside, and used by nothing.
    """
    if not printer_key() or not OLD_HEIGHT.exists():
        return
    HEIGHTS.mkdir(parents=True, exist_ok=True)
    os.replace(OLD_HEIGHT, NOT_USED if any(HEIGHTS.glob("*.toml")) else height_file())


def use(limits):
    """Make these limits go by the chosen printer's height, or the usual one if it has none."""
    limits.measured = False             # also if the next line fails
    limits.z_bottom = measured(limits.usual_z_bottom)
    limits.printer = printer_key()
    limits.measured = is_measured()


def why_not_print(limits):
    """Why nothing may be printed on a real printer with these limits, or "" if it may."""
    if not printer_key():
        return CHOOSE_FIRST
    if limits.printer != printer_key():
        return SWITCHED
    return "" if is_measured() else MEASURE_FIRST


def measured(usual):
    """The height to use: the measured one if there is one, else `usual`."""
    file = height_file()
    try:
        return check(tomllib.loads(file.read_text(encoding="utf-8")).get("z_bottom"), usual)
    except FileNotFoundError:
        return usual
    except (OSError, ValueError) as problem:
        raise HeightProblem(f"The measured bed height in {file} cannot be used. Delete that "
                            f"file and do the paper test again. ({problem})") from problem


def saved(usual):
    """The measured height, or None if nothing has been measured."""
    return measured(usual) if height_file().exists() else None


def in_profile(path=None):
    """The height in the slicer profile's start code, or None if it is not there."""
    try:
        found = G92.findall((path or PROFILE).read_text(encoding="utf-8"))
        return float(found[0][1]) if len(found) == 1 else None
    except (OSError, ValueError):
        return None


def save(height, usual):
    """Save a paper test on the chosen printer. If the app dies part way, the profile is
    the old one: the gate is already right, and the app makes the profile when it opens."""
    height = check(height, usual)
    profile = _finished_profile(height)     # first, in case it cannot be done
    _write(_own_file(), _height_text(height))
    _write(PROFILE, profile)


def _own_file():
    if not printer_key():
        raise HeightProblem(CHOOSE_FIRST)
    return height_file()


def raised(usual):
    """How much higher than the last paper test the nozzle is set, in mm. Below zero
    is lower. None if there has been no paper test."""
    height = measured(usual)
    try:
        saved = tomllib.loads(height_file().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    return round(check(saved.get("paper_test", height), usual) - height, 2)


def nudge(by, usual):
    """Set the nozzle `by` mm higher (below zero: lower) than now, in both places.
    Returns the new bed height."""
    file = _own_file()
    now = raised(usual)
    if now is None:
        raise HeightProblem("Do the paper test first.")
    new = round(now + by, 2)
    if not -MOST_LOWER <= new <= MOST_HIGHER:
        raise HeightProblem("That is too far from the paper test. Do the paper test again.")
    paper = measured(usual) + now
    height = check(round(paper - new, 2), usual)
    profile = _finished_profile(height)
    date = tomllib.loads(file.read_text(encoding="utf-8")).get("measured")
    _write(file, _height_text(height, paper, date))
    _write(PROFILE, profile)
    return height


def save_practice(height, usual):
    """The same, kept apart, so that practising never changes anything real."""
    height = check(height, usual)
    profile = _finished_profile(height)
    _write(PRACTICE / OLD_HEIGHT.name, _height_text(height))
    _write(PRACTICE / PROFILE.name, profile)


def refresh_profile(usual):
    """Make the finished profile again, from the template as it is now and the chosen
    printer's height. Without one there is no profile: another printer's must not be used.
    Returns True if there was one and it has changed."""
    if not is_measured():
        PROFILE.unlink(missing_ok=True)
        return False
    new = _finished_profile(measured(usual))
    try:
        old = PROFILE.read_text(encoding="utf-8")
    except (OSError, ValueError):
        old = None
    if new != old:
        _write(PROFILE, new)
    return old not in (None, new)


def _height_text(height, paper=None, date=None):
    return ("# Measured with the paper test in the Vector 3 app. Used instead of z_bottom in "
            "limits.toml.\n# paper_test is what the test found; z_bottom includes any fine-tuning.\n"
            f"z_bottom = {height:.2f}\npaper_test = {height if paper is None else paper:.2f}\n"
            f"measured = {date or dt.date.today()}\n")


def _finished_profile(height):
    """The template with this height in it, and nothing else of its own."""
    try:
        text = TEMPLATE.read_text(encoding="utf-8")
    except OSError as problem:
        raise HeightProblem(f"The slicer profile could not be read ({problem}).") from problem
    text, holes = HOLE.subn(lambda found: f"{found[1]}{height:.2f} ; bed height, measured with the "
                                          "Vector 3 app", text)
    if holes != 1 or len(G92.findall(text)) != 1:
        raise HeightProblem(f"Could not find the place for the bed height in the start code of {TEMPLATE}.")
    return ("# Made by the Vector 3 app, with the bed height of one printer. The app makes this file\n"
            "# again when needed, so change nothing here.\n" + ONLY_IN_TEMPLATE.sub("", text))
