"""Past prints: what was printed, how it ended, and how it turned out. Only on this Mac.

    from . import past_prints
    about = dict(file="cube.gcode", printer=device.label, start=start, bed_height=133.36,
                 nozzle=190, bed=50)
    key = past_prints.begin(**about)                # when the print starts
    key = past_prints.add(**about, taken=1260, filament_mm=1520.5, ended=ending.kind)   # after
    past_prints.answer(key, past_prints.GOOD)       # or NOT_RIGHT, or NO_ANSWER for Skip
    past_prints.note(key, "Corners lifted a little")
    past_prints.delete(key)                         # for good: ask the person first
    prints, unreadable = past_prints.read()         # newest first, each a PastPrint

- `start` is a datetime from when the print began. The same start on the same printer is the
  same print, so give begin() and add() exactly the same one. add() then completes what
  begin() opened, and also works if begin() could not keep it. Adding it again changes nothing.
- A print that add() never completed (the app died, say) stays in the list, with `ended`
  NOT_KNOWN. So does the one printing now: tell it apart by its key.
- If the print ended because the person closed the app, give add() ended=CLOSED, not the kind
  that printjob.py gave.
- An ending this version does not know (a newer one wrote it), or none at all, is NOT_KNOWN in
  read(). The word itself stays in the file, also after answer() and note().
- `filament_mm` is the length used up to the end, not what the whole file needs. It is an
  estimate, as the feeder can slip: say "about". None is not known, there and in `taken`,
  `bed_height`, `nozzle` and `bed`. Show it as "not known", never as 0.
- `reason` is why the print failed or was stopped: `ending.reason`, as printjob.py gave it. "" is
  not known, as in every print from before it was kept: then say nothing about it. Whatever is
  wrong with it, the print itself is kept.
- Both wait for the disk: call begin() before the first command is sent, and add() once the
  heaters are off.
- Nothing here raises. begin() and add() give "" if the print could not be kept; answer(),
  note() and delete() give False if they could not be done. Say so, and carry on.
- `unreadable` is how many could not be read this time (1 if it is the whole folder), so an
  empty list with unreadable > 0 does not mean that nothing was ever printed.
- put_aside() is how many damaged ones have been put aside since the app was opened, whoever
  found them: read(), or begin(), add(), answer() or note(). `unreadable` counts one only in the
  read() that finds it, so don't add the two up.

Each print has its own small file in the settings folder, prints/<key>.json, so damage to
one never costs another. A damaged one is renamed to end in .damaged, and left there.
"""
import datetime as dt
import hashlib
import json
import math
import os
import re
import threading
from dataclasses import asdict, dataclass, fields, replace
from typing import NamedTuple

from .chosen import SETTINGS, write

FOLDER = SETTINGS / "prints"
CLOSED = "closed"               # the person closed the app. Only here, not in printjob.py
ENDINGS = ("finished", "cancelled", "stopped", "failed", CLOSED)        # others: printjob.py
NOT_KNOWN = "not known"         # it began, and nothing has said how it ended
GOOD, NOT_RIGHT, NO_ANSWER = "good", "not right", ""
KEY = re.compile(r"\d{8}T\d{6}Z-[0-9a-f]{8}")

_one_at_a_time = threading.RLock()
_aside = set()                  # the keys of those put aside since the app was opened


@dataclass(frozen=True)
class PastPrint:
    key: str
    file: str
    printer: str
    start: dt.datetime              # with its time zone, as it was then
    taken: float | None             # seconds. None in any of these: not known
    bed_height: float | None        # mm
    nozzle: float | None            # °C
    bed: float | None
    ended: str                      # one of ENDINGS, or NOT_KNOWN
    filament_mm: float | None = None        # used, an estimate
    turned_out: str = NO_ANSWER
    note: str = ""
    plastic: str = ""               # such as "PLA", or "" if not known: older ones never say
    reason: str = ""                # why it failed or was stopped, or "" if not known


class Past(NamedTuple):
    prints: list
    unreadable: int


def begin(*, file, printer, start, bed_height, nozzle, bed, plastic=""):
    """Keep a print that starts now. Returns its key, or "" if it could not be kept."""
    return _keep(file, printer, start, None, bed_height, nozzle, bed, NOT_KNOWN, None,
                 plastic=plastic)


def add(*, file, printer, start, taken, bed_height, nozzle, bed, ended, filament_mm, reason="",
        plastic=""):
    """Keep a print that has ended. Returns its key, or "" if it could not be kept."""
    if ended == NOT_KNOWN:
        return ""
    return _keep(file, printer, start, taken, bed_height, nozzle, bed, ended, filament_mm, reason,
                 plastic)


def _keep(file, printer, start, taken, bed_height, nozzle, bed, ended, filament_mm, reason="",
          plastic=""):
    try:
        if start.tzinfo is None:
            start = start.astimezone()
        utc = start.astimezone(dt.timezone.utc)
        who = hashlib.sha256(json.dumps([utc.isoformat(), printer]).encode()).hexdigest()[:8]
        key = f"{utc:%Y%m%dT%H%M%SZ}-{who}"
        new = _checked(PastPrint(key, os.fspath(file), printer, start, taken, bed_height, nozzle,
                                 bed, ended, filament_mm, reason=_words(reason), plastic=plastic))
        if ended not in (*ENDINGS, NOT_KNOWN):
            return ""
        with _one_at_a_time:
            # A damaged one is put aside by _load(). One that has ended is never changed here.
            old = _load(key)
            if old is None:
                _save(new)
            elif old.ended == NOT_KNOWN and ended != NOT_KNOWN:
                _save(replace(new, turned_out=old.turned_out, note=old.note))
        return key
    except Exception:           # whatever it is, it must not disturb what the app is doing
        return ""


def read():
    """Every print that can be read, newest first, and how many could not be."""
    prints, unreadable = [], 0
    with _one_at_a_time:
        try:
            keys = [name.removesuffix(".json") for name in os.listdir(FOLDER)
                    if name.endswith(".json") and KEY.fullmatch(name.removesuffix(".json"))]
        except FileNotFoundError:
            return Past([], 0)
        except OSError:
            return Past([], 1)
        for key in keys:
            try:
                found = _load(key)
            except OSError:
                found = None
            if found:
                prints.append(found if found.ended in ENDINGS
                              else replace(found, ended=NOT_KNOWN))
            else:
                unreadable += 1
    return Past(sorted(prints, key=lambda one: one.start, reverse=True), unreadable)


def put_aside():
    """How many prints were damaged and put aside since the app was opened. Never waits."""
    return len(_aside)


def answer(key, turned_out):
    """How it turned out: GOOD, NOT_RIGHT or NO_ANSWER. It can be changed later."""
    return _change(key, turned_out=turned_out)


def note(key, text):
    """The person's own words. "" takes the note away."""
    return _change(key, note=text)


def delete(key):
    """For good. True also if it was already gone."""
    try:
        with _one_at_a_time:
            _path(key).unlink(missing_ok=True)
        return True
    except Exception:
        return False


def _change(key, **new):
    try:
        with _one_at_a_time:
            found = _load(key)
            if found is None:
                return False
            _save(_checked(replace(found, **new)))
        return True
    except Exception:
        return False


def _path(key):
    if not KEY.fullmatch(key):
        raise ValueError(f"not a print: {key!r}")
    return FOLDER / f"{key}.json"


def _save(one):
    kept = asdict(one)
    del kept["key"]             # it is the file's name
    kept["start"] = one.start.isoformat()
    write(_path(one.key), json.dumps(kept, indent=1) + "\n")


def _load(key):
    """The print, or None if there is none. A damaged file is put aside, so then there is none
    either. Raises OSError if it cannot be read just now, or cannot be put aside."""
    path = _path(key)
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        return None
    try:
        kept = json.loads(data.decode("utf-8"))
        # Something a newer version of the app added is no damage: it is passed over.
        kept = {each.name: kept[each.name] for each in fields(PastPrint) if each.name in kept}
        kept["reason"] = _words(kept.get("reason"))
        return _checked(PastPrint(**{"ended": NOT_KNOWN, **kept, "key": key,
                                     "start": dt.datetime.fromisoformat(kept["start"])}))
    except (ValueError, TypeError, KeyError, ArithmeticError, RecursionError):
        aside, number = path.with_name(f"{path.name}.damaged"), 1
        while aside.exists():
            number += 1
            aside = path.with_name(f"{path.name}.{number}.damaged")
        os.rename(path, aside)
        _aside.add(key)
        return None


def _words(reason):
    """Never worth losing a print over, so what is no text, or cannot be written, is left out."""
    return reason.encode("utf-8", "ignore").decode() if isinstance(reason, str) else ""


def _checked(one):
    """The same print, or an error if a page could not show it."""
    def number(value):
        return type(value) in (int, float) and math.isfinite(value)

    texts = one.file, one.printer, one.ended, one.plastic, one.note
    right = (all(isinstance(text, str) for text in texts)
             and isinstance(one.start, dt.datetime) and one.start.utcoffset() is not None
             and all(value is None or number(value)
                     for value in (one.bed_height, one.nozzle, one.bed))
             and all(value is None or number(value) and value >= 0
                     for value in (one.taken, one.filament_mm))
             and one.turned_out in (GOOD, NOT_RIGHT, NO_ANSWER))
    if not right:
        raise ValueError("not a print that makes sense")
    return one
