"""What has been proven on each printer: the Stop test, and how far its first-time setup is.

Kept in this person's settings folder, by the printer's USB identity (chosen.py):
- stop_tests/<printer>.toml: Stop and the crash guard worked on this very printer. Until
  that file is there and whole, no heater of a real printer may be turned on, except by
  the Stop test itself (stop_test.py). Supervisor checks it at every heating command, and
  PrintRun before a print.
- setup/<printer>.toml: the steps only the person can vouch for. These lock nothing.

The pretend printer is never locked: nothing real heats, and practice is how to learn.
What is done on it goes in the practice folder and counts for no real printer.
"""
import datetime as dt
import json
import tomllib

from . import bed_height, ports
from .chosen import SETTINGS, write

TESTS = SETTINGS / "stop_tests"
MARKS = SETTINGS / "setup"
PRACTICE_TEST = bed_height.PRACTICE / "stop_test.toml"
PRACTICE_MARKS = bed_height.PRACTICE / "setup.toml"
VERSION = 1             # raise it if the test ever proves something more: all must then repeat it

# Everything that must have been seen. All but one by the app itself.
FACTS = (
    "stop_restarted_it_while_the_bed_moved",    # the only way to reach it while it homes
    "bed_was_not_at_the_bottom",                # asked of the switch there, afterwards
    "person_saw_the_bed_stop",
    "stop_was_confirmed_while_hot",             # the printer answered "heat off"
    "both_heaters_cooled_or_stayed_level",
    "guard_turned_the_heat_off",
    "heat_confirmed_off_at_the_end",
)
TEST_FIRST = ("Stop has not been proven on this printer yet, so the app will not heat it or print on "
              "it. Do the Stop test first, in the First-time setup panel. It takes about ten "
              "minutes, once for each printer.")
LEVELLED, PROFILE, FILAMENT = "levelled", "profile_imported", "filament_loaded"


class NotProven(ValueError):
    """The Stop test cannot be recorded, in plain words."""


# ---- the Stop test -----------------------------------------------------------
def passed(key):
    """Whether this printer has passed. Anything odd about the file means no."""
    return bool(key) and _whole(TESTS / f"{key}.toml", key)


def practised():
    return _whole(PRACTICE_TEST, "practice")


def _whole(path, key):
    try:
        kept = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return (kept.get("version") == VERSION and kept.get("printer") == key
            and all(kept.get(fact) is True for fact in FACTS))


def save(key, facts, readings, practice):
    """Record a pass. `key` is the printer it was done on, `facts` what was seen."""
    missing = [fact for fact in FACTS if facts.get(fact) is not True]
    if missing:
        raise NotProven(f"The Stop test is not complete ({', '.join(missing)}).")
    if not practice and (not key or key != bed_height.printer_key()):
        raise NotProven(bed_height.SWITCHED)
    path, key = (PRACTICE_TEST, "practice") if practice else (TESTS / f"{key}.toml", key)
    lines = ["# The Stop test passed on this printer. Delete this file to do it again.",
             f"version = {VERSION}", f"printer = {json.dumps(key)}", f"passed = {dt.date.today()}",
             *(f"{fact} = true" for fact in FACTS),
             *(f"{name} = {json.dumps(value)}" for name, value in readings.items())]
    write(path, "\n".join(lines) + "\n")


def forget(key, practice):
    """The test is being done again: the earlier pass no longer counts."""
    (PRACTICE_TEST if practice else TESTS / f"{key}.toml").unlink(missing_ok=True)


# ---- what is locked until then -------------------------------------------------
def why_not_heat(port, limits):
    """Why no heater may be turned on at this port, or "" if it may."""
    if not ports.is_real(port):
        return ""
    key = bed_height.printer_key()
    if not key:
        return bed_height.CHOOSE_FIRST
    if limits.printer != key:
        return bed_height.SWITCHED
    return "" if passed(key) else TEST_FIRST


def why_not_print(port, limits):
    """Why nothing may be printed at this port, or "" if it may."""
    if not ports.is_real(port):
        return ""
    return why_not_heat(port, limits) or bed_height.why_not_print(limits)


# ---- the rest of the setup -----------------------------------------------------
def marks(practice):
    """The steps that are done, as a set of names.

    A printer that was measured before there was a setup has been in use, so its
    owner is not asked again about what they must have done already.
    """
    key = bed_height.printer_key()
    if not practice and not key:
        return set()
    path = PRACTICE_MARKS if practice else MARKS / f"{key}.toml"
    try:
        kept = tomllib.loads(path.read_text(encoding="utf-8"))
        done = {name for name in (LEVELLED, PROFILE, FILAMENT) if kept.get(name) is True}
    except FileNotFoundError:
        if not practice and bed_height.is_measured():
            return {LEVELLED, PROFILE, FILAMENT}
        done = set()
    except (OSError, ValueError):
        done = set()
    if measured(practice):
        done.add(LEVELLED)          # the paper test is only saved if the points agree
    return done


def mark(name, practice):
    key = bed_height.printer_key()
    if not practice and not key:
        return
    done = marks(practice) | {name}
    write(PRACTICE_MARKS if practice else MARKS / f"{key}.toml",
          "# Steps of the first-time setup that are done.\n"
          + "".join(f"{each} = true\n" for each in sorted(done)))


def measured(practice):
    return ((bed_height.PRACTICE / bed_height.OLD_HEIGHT.name).exists() if practice
            else bed_height.is_measured())
