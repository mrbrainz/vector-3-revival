"""The last print, so that one that was stopped could be carried on later. Nothing uses it yet.

    from . import unfinished
    unfinished.begin(name, job, printer, practice)      # it starts. `name` is its own, used once
    unfinished.sent(name, line)                         # now and then: PrintRun.line
    unfinished.ended(name, line, ending.kind, ending.bed)

    found = unfinished.find("PLA", printer, limits)     # Found. Reads and checks the whole file
    found.why_not                                       # "" or why it cannot be carried on
    found.spot, found.places, found.job.steps           # see pause.py: the next step is spot.at

- Only the newest print is kept: a copy of its file as it was read, and a small file about it.
  Both go when the next one starts. Practice has a place of its own, so it is never taken for a
  real print, and never costs one.
- Nothing here raises, and begin(), sent() and ended() give False if the disk refused. They all wait
  for the disk, so record.py calls them on its own thread.
- Old news is worse than none: the part would be higher than the app thinks, with the nozzle going
  down into it. So what cannot be kept up to date is removed, and removing needs no room.
- `sure` is False if nobody could say how the print ended: the app died, or the Mac. Then it got at
  least as far as this, as a rule by no more than EVERY seconds more.
- One thing cannot be known: if the disk was stuck, or refused to change anything at all, and then
  the app was closed, this may be older news, even of the print before. So before anything moves,
  the person must say that this is the part on the bed, and look how high it is.

The place is never the very end. What the printer still had in hand at a Stop was never printed, so
it is far enough back that everything before it is certainly there.
"""
import datetime as dt
import hashlib
import json
import os
import tempfile
import threading
from bisect import bisect_right
from dataclasses import replace
from pathlib import Path
from typing import NamedTuple

from . import pause, printjob
from .chosen import SETTINGS, write
from .gate import Gate, Limits

FOLDER = SETTINGS / "unfinished"
FILE, ABOUT = "print.gcode", "print.json"
NOT_KNOWN = "not known"         # how it ended, and where the bed is: nothing has said so
EVERY = 10.0                    # seconds between two calls of sent()
# How far back at least. The app is never more than 5 s ahead by its own sum, but a real printer is
# slower than that. The published firmware holds 8 commands and makes each move at once; the one in
# this printer is not known, so three times as many.
BACK_SECONDS, BACK_MOVES = 10.0, 24
MOST_ABOVE = 0.3                # mm of plastic that may stand higher than the place: about a layer

NOTHING = "There is no print to carry on with."
GOING_ON = "That print is still going on."
DONE = "The last print was finished."
OTHER_PRINTER = "The last print was made on another printer, or the app cannot tell which one."
OTHER_PLASTIC = "The last print was made with {}, and {} is chosen now."
OTHER_HEIGHT = "The bed height has changed since that print."
OTHER_FILE = "The app's copy of that file is not the same as what was printed."
NO_PLASTIC = "That print had not laid down any plastic yet. Print it from the beginning."
TOO_EARLY = "The first layer of that print was not finished. Print it from the beginning."
TOO_TALL = "That part is too tall: the bed cannot go down far enough to make room under the nozzle."
TOO_FAR = "There is no safe place close to where that print ended."

_one_at_a_time = threading.RLock()
_now = {}                       # by folder: the Kept of the print going on, while it is up to date
_not_removed = set()            # folders with old news that the disk would not remove


class Kept(NamedTuple):
    name: str
    file: str               # as the person knows it
    material: str
    printer: str            # Device.key, or "" if not known
    began: str
    z_bottom: float         # what the check went by, as in printjob.Job
    saved: float | None
    copy: str               # a checksum of the file...
    steps: str              # ...and of every command that was made from it
    line: int = 0           # the last one sent, counted as in the lines checked
    at: str = ""            # when that was
    ended: str = NOT_KNOWN  # as in printjob.py and past_prints.py
    bed: str = NOT_KNOWN    # as in printjob.py. Not known: the nozzle may be stuck in the part


class Found(NamedTuple):
    why_not: str = ""
    kept: Kept | None = None
    job: printjob.Job | None = None
    places: pause.Places | None = None
    spot: pause.Spot | None = None
    sure: bool = False          # else it may have got further than this: see above


# ---- while it prints. Each waits for the disk ----------------------------------
def begin(name, job, printer="", practice=False):
    """Forgets the print before, whatever happens then."""
    folder = _folder(practice)
    with _one_at_a_time:
        _now.pop(folder, None)
        if not _remove(folder):
            return False
        try:
            for half in folder.glob(f".{FILE}.*"):      # the app died while it was copying
                half.unlink()
            kept = Kept(name, job.name, job.material, printer, _time(), job.z_bottom, job.saved,
                        _sum(job.source), _sum_of(job.steps), at=_time())
            _write_bytes(folder / FILE, job.source)
            return _keep(folder, kept)
        except Exception:       # whatever it is, it must not disturb what the app is doing
            _remove(folder)
            return False


def sent(name, line):
    return _change(name, line=line, at=_time())


def ended(name, line, kind, bed):
    done = _change(name, line=line, at=_time(), ended=kind, bed=bed)
    with _one_at_a_time:
        for folder in [folder for folder, kept in _now.items() if kept.name == name]:
            del _now[folder]
    return done


def _change(name, **what):
    with _one_at_a_time:
        for folder, kept in _now.items():
            if kept.name == name:
                return _keep(folder, kept._replace(**what))
        for folder in _not_removed - _now.keys():   # begin() gave up: perhaps the disk can do it now
            _remove(folder)
    return False


def _keep(folder, kept):
    """What is there is either right, or gone. It is tried again with the next news."""
    _now[folder] = kept
    try:
        write(folder / ABOUT, json.dumps(kept._asdict(), indent=1) + "\n")
        _not_removed.discard(folder)
        return True
    except Exception:
        _remove(folder, ABOUT)
        return False


def _remove(folder, *names):
    try:
        for name in names or (ABOUT, FILE):     # without the first, the other means nothing
            _forget(folder / name)
        _not_removed.discard(folder)
        return True
    except OSError:
        _not_removed.add(folder)
        return False


def _forget(path):
    try:
        path.unlink(missing_ok=True)
    except OSError:
        path.write_bytes(b"")       # some folders allow only this. An empty one counts as none


# ---- afterwards ------------------------------------------------------------------
def read(practice=False):
    """What is known of the last print, or None."""
    folder = _folder(practice)
    with _one_at_a_time:
        try:
            if folder in _not_removed:
                return None
            return _checked(Kept(**json.loads((folder / ABOUT).read_bytes().decode("utf-8"))))
        except (OSError, ValueError, TypeError, RecursionError):
            return None


def find(material, printer="", limits=None, practice=False):
    """Where the last print could be carried on. It takes about as long as opening the file."""
    limits = limits or Limits()
    folder, kept = _folder(practice), read(practice)
    if kept is None:
        return Found(NOTHING)
    if folder in _now:
        return Found(GOING_ON, kept)
    if kept.ended == printjob.FINISHED:
        return Found(DONE, kept)
    if not practice and (not printer or printer != kept.printer):
        return Found(OTHER_PRINTER, kept)
    if material != kept.material:
        return Found(OTHER_PLASTIC.format(kept.material, material or "nothing"), kept)
    path = folder / FILE
    job = replace(printjob.load(path, material, limits), name=kept.file)
    if _sum(job.source) != kept.copy:       # also if only a remark differs: nobody knows what else
        return Found(OTHER_FILE, kept)
    if (job.z_bottom, job.saved) != (kept.z_bottom, kept.saved):
        return Found(OTHER_HEIGHT, kept)
    if not job.steps or _sum_of(job.steps) != kept.steps:
        return Found(OTHER_FILE, kept)
    places = pause.find(job.steps, material, limits)
    spot, why_not = _place(job.steps, places, material, limits, kept.line)
    return Found(why_not, kept, job, places, spot, kept.ended != NOT_KNOWN)


def _place(steps, places, material, limits, line):
    """(the last safe place, "") or (None, why not)."""
    reached = [at for at, step in enumerate(steps) if step.line == line]
    if not reached:
        return None, NO_PLASTIC if line == 0 else OTHER_FILE
    gate = Gate(limits)
    gate.choose_material(material)
    seconds, moves, top, plastic = [0.0], [0], 0.0, False      # the first two: before each step
    for step in steps[:reached[-1] + 1]:
        moved = False
        if not step.waits:
            before = gate.state
            gate.sending(step.command)
            after = gate.state
            moved = step.command.startswith(("G0 ", "G1 "))
            if moved and step.feeds and after.position[:2] != before.position[:2]:
                plastic, top = True, max(top, after.position[2] + after.offset[2])
        seconds.append(seconds[-1] + step.seconds)
        moves.append(moves[-1] + moved)
    if not plastic:
        return None, NO_PLASTIC
    last = reached[0]
    spots = [spot for spot in places.spots if spot.at <= last
             and moves[last] - moves[spot.at] >= BACK_MOVES]
    spots = spots[:bisect_right(spots, seconds[last] - BACK_SECONDS, key=lambda spot: spot.seconds)]
    # The places end where the part gets too tall, and some files have hardly any. An older place
    # would then be a hole in the part, as deep as what was printed since.
    if spots and top - spots[-1].gap <= MOST_ABOVE + pause.SAME:
        return spots[-1], ""
    if last <= places.last_too_tall:
        return None, TOO_TALL
    return None, TOO_FAR if spots else TOO_EARLY


# ---- small things --------------------------------------------------------------------
def _folder(practice):
    return FOLDER / ("practice" if practice else "real")


def _time():
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def _sum(data):
    return hashlib.sha256(data).hexdigest()


def _sum_of(steps):
    made = hashlib.sha256()
    for step in steps:
        made.update(f"{step.line} {step.command} {step.waits} {step.target} {step.enough}\n"
                    .encode())
    return made.hexdigest()


def _write_bytes(path, data):
    """All or nothing, as chosen.write()."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with open(handle, "wb") as file:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def _checked(kept):
    texts = (kept.name, kept.file, kept.material, kept.printer, kept.began, kept.copy, kept.steps,
             kept.at, kept.ended, kept.bed)
    heights = kept.z_bottom, *(() if kept.saved is None else (kept.saved,))
    if not all(isinstance(text, str) for text in texts) or type(kept.line) is not int \
            or not all(type(height) in (int, float) for height in heights):
        raise ValueError("not a print")
    return kept
