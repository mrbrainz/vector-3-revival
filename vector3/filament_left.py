"""How much filament is left, for each plastic: an estimate, kept only on this Mac.

    from . import filament_left
    filament_left.new_spool("PLA", 100)             # grams, from its label
    filament_left.correct("PLA", 62)                # the person knows better, or put on a used spool
    filament_left.forget("PLA")                     # not known again
    left = filament_left.read("PLA")                # Left(grams, mm, size, plastic, too_high)
    filament_left.enough(left, summary.filament_mm) # ENOUGH, CLOSE, NOT_ENOUGH or CANNOT_TELL

    filament_left.begin(name, "PLA")                # a print starts. `name` is its own, used once
    filament_left.count(name, "PLA", run.fed_mm)    # it has ended, however it did
    filament_left.look_back()                       # once, when the app has been opened

- PLA and ABS each have their own, whatever printer is used: the spool belongs to the person.
- count() takes the total length that was really pushed out, in mm, and not what the whole file
  needs. It takes it off once: the same name again changes nothing. A loading only needs count().
  Only for a real printer: practice uses none.
- `grams` and `mm` are None until the person has said what is on the spool, or if the file was
  damaged. Show that as "not known", never as 0. 0 means it should be empty by now.
- `too_high` is "", or why it may be less than this: DIED (the app stopped during a print, so
  nobody knows what that used) or NOT_COUNTED (the disk refused). It stays until the person
  corrects the amount or puts on a new spool.
- Always say "about": the feeder can slip, and what was pushed in by hand is not counted.
- `size` is what new_spool() was told, None if it never was. It is only there to offer again
  for the next spool.
- Nothing here raises. new_spool(), correct() and forget() give False if it could not be kept, if
  the amount makes no sense, or while a print is going on: say so, and carry on.
- All of them but enough() wait for the disk, so the app calls them on the thread of record.py.
  Its `spools` has what read() last gave, for the window.

It is in filament.json in the settings folder. A damaged one is renamed to end in .damaged,
and left there. If something was used and a full disk refuses to keep that, the file is renamed to
say so, as in filament.json.PLA.uncounted: a new name needs no room. It is read as before, with
`too_high` for that plastic, and gets its old name back at the next change that is kept.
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
LEAST, MOST = 1, 5000           # grams that a person can enter
MARGIN = 5                      # grams. A guess: for a feeder that slips and what went in by hand
DIED, NOT_COUNTED = "died", "not counted"
ENOUGH, CLOSE, NOT_ENOUGH, CANNOT_TELL = "enough", "close", "not enough", "cannot tell"
UNCOUNTED = ".uncounted"
REMEMBERED = 20                 # names of what was counted last

_one_at_a_time = threading.RLock()
_now = set()                    # the name of the print that is going on
_unmarked = None                # (name, plastic) of the print going on, if the disk refused its mark
_missed = {}                    # by plastic: why it may be too high, while the disk will not keep it


class Left(NamedTuple):
    grams: float | None = None
    mm: float | None = None
    size: float | None = None       # grams, of the whole spool
    plastic: str = "PLA"
    too_high: str = ""


class _Kept(NamedTuple):
    """What is in the file."""
    spools: dict                    # plastic: Left, only for what is known
    going: tuple | None = None      # (name, plastic) of the print that began and was not counted yet
    counted: tuple = ()             # names, the last one at the end


def read(plastic):
    """What should be left, or a Left where nothing is known."""
    try:
        with _one_at_a_time:
            kept = _load()
            left = (kept if _now else _uncounted(kept)).spools.get(plastic)     # look_back() may be refused
            if left and plastic in _missed:
                left = left._replace(too_high=left.too_high or _missed[plastic])
    except Exception:           # whatever it is, it must not disturb what the app is doing
        left = None
    return left or Left(plastic=plastic)


def read_all():
    """By plastic."""
    return {plastic: read(plastic) for plastic in GRAMS_PER_CM3}


def grams(mm, plastic):
    return math.pi * (DIAMETER / 2) ** 2 * mm / 1000 * GRAMS_PER_CM3[plastic]


def enough(left, mm):
    """Whether a print that needs this length can be made with what is left. Asks no disk."""
    if left.grams is None or mm is None:
        return CANNOT_TELL
    needs = grams(mm, left.plastic)
    if needs > left.grams:
        return NOT_ENOUGH
    return CLOSE if left.too_high or needs > left.grams - MARGIN else ENOUGH


# ---- what the person says ------------------------------------------------------
def new_spool(plastic, amount):
    """A full spool has been put on."""
    return _say(plastic, amount, lambda _: amount)


def correct(plastic, amount):
    """What is really left, as the person says. It may be more than was thought."""
    return _say(plastic, amount, lambda old: old.size if old else None)


def _say(plastic, amount, size):
    def change(kept):
        if not _is_amount(amount) or not LEAST <= amount <= MOST or _now:
            return None
        kept = _uncounted(kept)             # it is over, and may be about the other plastic
        return _with(kept, _left(amount, size(kept.spools.get(plastic)), plastic))
    return _keep(change, plastic)


def forget(plastic):
    """The person does not know either."""
    def change(kept):
        if _now:
            return None
        kept = _uncounted(kept)
        return kept._replace(spools={each: left for each, left in kept.spools.items() if each != plastic})
    return _keep(change, plastic)


# ---- what the printer uses -----------------------------------------------------
def begin(name, plastic):
    """Leaves a mark, so that the next start of the app knows if this print was never counted."""
    def change(kept):
        return _uncounted(kept)._replace(going=(name, plastic))
    global _unmarked
    _now.clear()
    _now.add(name)
    with _one_at_a_time:
        _unmarked = None
        if _keep(change):
            return True
        if _set_aside(plastic):             # not if it was so before: that is not about this print
            _unmarked = name, plastic
        return False


def count(name, plastic, mm):
    """Take off a length that has been pushed out. It never goes below 0."""
    def change(kept):
        if not _is_amount(mm):
            return None
        if name in kept.counted:
            return kept
        old, was_marked = kept.spools.get(plastic), kept.going and kept.going[0] == name
        if old is None and not was_marked:
            return kept                     # a loading, and nothing is known: nothing to keep
        kept = kept._replace(going=None if was_marked else kept.going,
                             counted=(*kept.counted, name)[-REMEMBERED:])
        if old is None:
            return kept
        return _with(kept, _left(max(0, old.grams - grams(mm, plastic)), old.size, plastic, old.too_high))
    global _unmarked
    _now.discard(name)
    with _one_at_a_time:
        kept = _keep(change)
        _unmarked = None
        return kept or _miss(plastic)


def look_back():
    """A print that began and was never counted: the app ended before it did."""
    return _keep(_uncounted)


def _uncounted(kept):
    if not kept.going:
        return kept
    _, plastic = kept.going
    kept, old = kept._replace(going=None), kept.spools.get(plastic)
    if old is None or old.too_high:
        return kept
    return _with(kept, old._replace(too_high=_missed.get(plastic, DIED)))


def _miss(plastic):
    _missed.setdefault(plastic, NOT_COUNTED)
    _set_aside(plastic)
    return False


def _set_aside(plastic):
    """For the next start of the app, if the disk is too full to write anything. True if this is news."""
    try:
        source = _where()
        already = _named(source)
        if plastic in already or not source.exists():
            return False
        source.read_bytes()                 # one that may not be read is left as it is
        others = [each for each in _asides() if each != source]
        os.rename(source, FILE.with_name(f"{FILE.name}.{'+'.join(sorted((*already, plastic)))}{UNCOUNTED}"))
        _remove(others)
        return True
    except OSError:
        return False


def _asides():
    return sorted(FILE.parent.glob(f"{FILE.name}.*{UNCOUNTED}"))


def _where():
    """The file as it is called now."""
    return FILE if FILE.exists() else next(iter(_asides()), FILE)


def _named(path):
    """The plastics that its name says something is missing for."""
    return () if path == FILE else tuple(path.name[len(FILE.name) + 1:-len(UNCOUNTED)].split("+"))


def _remove(paths):
    for path in paths:
        try:
            path.unlink()
        except OSError:
            pass                            # FILE goes before it


# ---- the file ------------------------------------------------------------------
def _with(kept, left):
    return kept._replace(spools={**kept.spools, left.plastic: left})


def _keep(change, said=None):
    """change() gets what was there, and gives what to keep, or None if it makes no sense. `said`:
    the plastic that the person has just told about, so what was missed no longer matters."""
    try:
        with _one_at_a_time:
            old = _load()
            new = change(old)
            if new is None:
                return False
            for plastic, why in _missed.items():        # there may be room for that now
                left = new.spools.get(plastic)
                if left and plastic != said and not left.too_high:
                    new = _with(new, left._replace(too_high=why))
            if new != old:
                write(FILE, json.dumps({
                    "spools": {plastic: {"grams": left.grams, "size": left.size, "too_high": left.too_high}
                               for plastic, left in new.spools.items()},
                    "going": new.going, "counted": new.counted}, indent=1) + "\n")
                _remove(_asides())
                _missed.clear()
            _missed.pop(said, None)
        return True
    except Exception:
        return False


def _load():
    """Raises OSError if it cannot be read just now, or is damaged and cannot be put aside."""
    source = _where()
    try:
        data = source.read_bytes()
    except FileNotFoundError:
        return _Kept({})
    try:
        kept = json.loads(data.decode("utf-8"))
        going, counted = kept["going"], kept["counted"]
        if going is not None:
            name, plastic = going
            going = name, plastic
        if not all(isinstance(each, str) for each in (*counted, *(going or ()))):
            raise ValueError("not names")
        kept = _Kept({plastic: _left(each["grams"], each["size"], plastic, each["too_high"])
                      for plastic, each in kept["spools"].items()}, going, tuple(counted))
    except (ValueError, TypeError, KeyError, AttributeError, ArithmeticError, RecursionError):
        aside, number = FILE.with_name(f"{FILE.name}.damaged"), 1
        while aside.exists():
            number += 1
            aside = FILE.with_name(f"{FILE.name}.{number}.damaged")
        os.rename(source, aside)
        return _Kept({})
    for plastic in _named(source):
        kept = _uncounted(kept)
        if _unmarked and _unmarked[1] == plastic:
            kept = kept._replace(going=_unmarked)
        elif plastic in kept.spools and not kept.spools[plastic].too_high:
            kept = _with(kept, kept.spools[plastic]._replace(too_high=NOT_COUNTED))
    return kept


def _left(amount, size, plastic, too_high=""):
    if not _is_amount(amount) or not (size is None or _is_amount(size)) \
            or plastic not in GRAMS_PER_CM3 or too_high not in ("", DIED, NOT_COUNTED):
        raise ValueError("not an amount of filament that makes sense")
    return Left(amount, amount / grams(1, plastic), size, plastic, too_high)


def _is_amount(value):
    return type(value) in (int, float) and math.isfinite(value) and value >= 0
