"""The measured bed height: how far the bed is from the nozzle when it is at the bottom.

As in printer/NOTES.md, zero is where one sheet of paper drags, so the nozzle
is still about 0.1 mm clear of the bed there.

The paper test saves it in two places, which must agree:
- measured_height.toml, in this person's settings folder. The safety gate and
  the file check use it instead of z_bottom in limits.toml.
- the G92 line in the slicer profile's start code, used by files sliced later.

limits.toml itself is only ever changed by the owner, and a measurement far
from the number there is refused.
"""
import datetime as dt
import os
import re
import shutil
import tempfile
import tomllib
from pathlib import Path

SETTINGS = Path(os.environ.get("VECTOR3_SETTINGS")
                or Path.home() / "Library" / "Application Support" / "Vector 3")
HEIGHT_FILE = SETTINGS / "measured_height.toml"
PRACTICE = SETTINGS / "practice"        # results from the pretend printer, used by nothing
PROFILE = Path(__file__).resolve().parents[1] / "printer" / "vector3_prusaslicer.ini"

# How far a measurement may be from z_bottom in limits.toml. Too high a number
# would let the bed be pushed into the nozzle, so there is little room upwards.
MOST_ABOVE, MOST_BELOW = 1.0, 5.0

# Fine-tuning after a print, in mm from the last paper test. At the paper test's
# zero the nozzle is only about 0.1 mm clear of the bed, so it may go no closer
# than that. A HIGHER nozzle is a SMALLER bed height.
STEP, MOST_HIGHER, MOST_LOWER = 0.1, 0.5, 0.1

# In the profile the whole start code is one line, with \n written out.
G92 = re.compile(r"(?m)^(start_gcode = .*?\\nG92 Z)([\d.]+)((?:(?!\\n).)*)")


class HeightProblem(ValueError):
    """The height cannot be used or saved, in plain words."""


def check(height, usual):
    """`usual` is z_bottom in limits.toml. Returns the height, or raises."""
    if not isinstance(height, (int, float)) or isinstance(height, bool) \
            or not usual - MOST_BELOW <= height <= usual + MOST_ABOVE + 1e-6:
        raise HeightProblem(f"A bed height of {height} mm is too far from the usual {usual:g} mm "
                            "to be trusted.")
    return float(height)


def measured(usual):
    """The height to use: the measured one if there is one, else `usual`."""
    try:
        return check(tomllib.loads(HEIGHT_FILE.read_text(encoding="utf-8")).get("z_bottom"), usual)
    except FileNotFoundError:
        return usual
    except (OSError, ValueError) as problem:
        raise HeightProblem(f"The measured bed height in {HEIGHT_FILE} cannot be used. Delete that "
                            f"file and do the paper test again. ({problem})") from problem


def in_profile(path=None):
    """The height in the slicer profile's start code, or None if it is not there."""
    try:
        found = G92.findall((path or PROFILE).read_text(encoding="utf-8"))
        return float(found[0][1]) if len(found) == 1 else None
    except (OSError, ValueError):
        return None


def save(height, usual):
    """Save a paper test in both places. If the app dies between them, the profile is
    the old one: the gate is already right, and the app offers to finish the job."""
    height = check(height, usual)
    profile = _changed_profile(PROFILE, height)     # first, in case it cannot be done
    _write(HEIGHT_FILE, _height_text(height))
    _write(PROFILE, profile)


def raised(usual):
    """How much higher than the last paper test the nozzle is set, in mm. Below zero
    is lower. None if there has been no paper test."""
    height = measured(usual)
    try:
        saved = tomllib.loads(HEIGHT_FILE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    return round(check(saved.get("paper_test", height), usual) - height, 2)


def nudge(by, usual):
    """Set the nozzle `by` mm higher (below zero: lower) than now, in both places.
    Returns the new bed height."""
    now = raised(usual)
    if now is None:
        raise HeightProblem("Do the paper test first.")
    new = round(now + by, 2)
    if not -MOST_LOWER <= new <= MOST_HIGHER:
        raise HeightProblem("That is too far from the paper test. Do the paper test again.")
    paper = measured(usual) + now
    height = check(round(paper - new, 2), usual)
    profile = _changed_profile(PROFILE, height)
    date = tomllib.loads(HEIGHT_FILE.read_text(encoding="utf-8")).get("measured")
    _write(HEIGHT_FILE, _height_text(height, paper, date))
    _write(PROFILE, profile)
    return height


def save_practice(height, usual):
    """The same, on copies, so that practising never changes anything real."""
    height = check(height, usual)
    profile = _changed_profile(PROFILE, height)
    _write(PRACTICE / HEIGHT_FILE.name, _height_text(height))
    _write(PRACTICE / PROFILE.name, profile)


def update_profile(height):
    _write(PROFILE, _changed_profile(PROFILE, height))


def _height_text(height, paper=None, date=None):
    return ("# Measured with the paper test in the Vector 3 app. Used instead of z_bottom in "
            "limits.toml.\n# paper_test is what the test found; z_bottom includes any fine-tuning.\n"
            f"z_bottom = {height:.2f}\npaper_test = {height if paper is None else paper:.2f}\n"
            f"measured = {date or dt.date.today()}\n")


def _changed_profile(path, height):
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as problem:
        raise HeightProblem(f"The slicer profile could not be read ({problem}).") from problem
    if len(G92.findall(text)) != 1:
        raise HeightProblem(f"Could not find the bed height (G92 Z) in the start code of {path}.")
    note = f" ; bed height, set in the Vector 3 app on {dt.date.today()}"
    return G92.sub(lambda found: f"{found[1]}{height:.2f}{note}", text)


def _write(path, text):
    """All or nothing: after a crash the file is either the old one or the new one."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with open(handle, "w", encoding="utf-8") as file:
            file.write(text)
            file.flush()
            os.fsync(file.fileno())
        if path.exists():
            shutil.copymode(path, temporary)
        os.replace(temporary, path)
    except BaseException:
        os.unlink(temporary)
        raise
