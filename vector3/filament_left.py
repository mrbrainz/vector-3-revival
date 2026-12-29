"""How much filament is left on the spool: an estimate, kept only on this Mac.

    from . import filament_left
    filament_left.new_spool(100)                    # grams, from its label
    filament_left.used(ending_mm)                   # after a print or a loading, once for each
    filament_left.correct(62)                       # the person knows better, in grams
    left = filament_left.read()                     # Left(grams, mm, size, plastic)
    if left.mm is not None and left.mm < summary.filament_mm: ...    # may not be enough

- used() takes the length really pushed out, in mm: for a print that stopped partway, up to
  there and not what the whole file needs. Only for a real printer: practice uses none.
- `grams` and `mm` are None until the person has said what is on the spool, or if the file
  was damaged. Show that as "not known", never as 0. 0 means it should be empty by now.
- Always say "about": the feeder can slip, and what was pushed in by hand is not counted.
- `size` is what new_spool() was told, None if it never was. It is only there to offer again
  for the next spool.
- Nothing here raises. new_spool(), used() and correct() give False if it could not be kept:
  say so, and carry on. used() gives True when nothing is known, as there is nothing to keep.
- They wait for the disk: call them once the heaters are off.

It is in filament.json in the settings folder. A damaged one is renamed to end in .damaged,
and left there.
"""
import json
import math
import os
import threading
from typing import NamedTuple

from .chosen import SETTINGS, write
from .filecheck import GRAMS_PER_CM3

FILE = SETTINGS / "filament.json"
DIAMETER = 1.75                 # mm, the only size this printer takes

_one_at_a_time = threading.RLock()


class Left(NamedTuple):
    grams: float | None = None
    mm: float | None = None
    size: float | None = None       # grams, of the whole spool
    plastic: str = "PLA"


NOT_KNOWN = Left()


def read():
    """What should be left, or NOT_KNOWN."""
    try:
        with _one_at_a_time:
            return _load()
    except Exception:           # whatever it is, it must not disturb what the app is doing
        return NOT_KNOWN


def new_spool(grams, plastic="PLA"):
    """A full spool has been put on."""
    return _keep(lambda _: _left(grams, grams, plastic) if grams > 0 else None)


def correct(grams):
    """What is really left, as the person says. It may be more than was thought."""
    return _keep(lambda old: _left(grams, old.size, old.plastic))


def used(mm):
    """Take off a length that has been pushed out. It never goes below 0."""
    def less(old):
        if not _is_amount(mm):
            return None
        if old.grams is None:
            return old
        return _left(max(0, old.grams - _grams(mm, old.plastic)), old.size, old.plastic)
    return _keep(less)


def _keep(change):
    """change() gets what was there, and gives what to keep, or None if it makes no sense."""
    try:
        with _one_at_a_time:
            old = _load()
            new = change(old)
            if new is None:
                return False
            if new != old:
                write(FILE, json.dumps({"grams": new.grams, "size": new.size,
                                        "plastic": new.plastic}, indent=1) + "\n")
        return True
    except Exception:
        return False


def _load():
    """Raises OSError if it cannot be read just now, or is damaged and cannot be put aside."""
    try:
        data = FILE.read_bytes()
    except FileNotFoundError:
        return NOT_KNOWN
    try:
        kept = json.loads(data.decode("utf-8"))
        return _left(kept["grams"], kept["size"], kept["plastic"])
    except (ValueError, TypeError, KeyError, ArithmeticError, RecursionError):
        aside, number = FILE.with_name(f"{FILE.name}.damaged"), 1
        while aside.exists():
            number += 1
            aside = FILE.with_name(f"{FILE.name}.{number}.damaged")
        os.rename(FILE, aside)
        return NOT_KNOWN


def _left(grams, size, plastic):
    if not _is_amount(grams) or not (size is None or _is_amount(size)) \
            or plastic not in GRAMS_PER_CM3:
        raise ValueError("not an amount of filament that makes sense")
    return Left(grams, grams / _grams(1, plastic), size, plastic)


def _is_amount(value):
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def _grams(mm, plastic):
    return math.pi * (DIAMETER / 2) ** 2 * mm / 1000 * GRAMS_PER_CM3[plastic]
