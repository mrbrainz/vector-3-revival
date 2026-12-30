"""Which plastic was last in the nozzle, also after the app was closed.

ABS that is left in the nozzle does not melt at the heat for PLA, and blocks it. So the app asks
before PLA is chosen after ABS (panels/material.py), and for that it has to remember.

    last_in = LastIn(on_trouble=say)
    last_in.going_in("ABS", port)       # just before the first push, and before a print
    last_in.read(port)                  # "ABS", "PLA", or "" if it is not known
    last_in.came_clean("PLA", port)     # the person says that the ABS is out

- It is not the plastic that is chosen. Choosing or heating changes nothing here, nor does pulling
  filament back: some of it always stays in the nozzle.
- PLA never goes over ABS by itself. Only the person can say that the ABS is out.
- Each printer has its own, and practice has one apart. A file that is damaged or cannot be read
  counts as not known.
- going_in() and came_clean() never raise, and do not wait for the disk, so they hold up neither a
  print nor Stop. Only for ABS, going_in(..., wait=0.5) waits that long at most, so that ABS is on
  the disk before the first push. Never do that in the window's thread.
- If it cannot be saved, on_trouble() gets the words, once, and the app still
  knows it until it is closed.
"""
import threading
import time
import tomllib

from . import bed_height, ports
from .chosen import SETTINGS, write

STAYS = "ABS"                       # does not melt at the heat for the others
KNOWN = ("PLA", STAYS)
FOLDER = SETTINGS / "last_plastic"
PRACTICE = bed_height.PRACTICE / "last_plastic.toml"
NOT_SAVED = {
    STAYS: (f"The app could not save that {STAYS} is in the printer. If you close the app, choose {STAYS} first "
            "the next time."),
    "PLA": "The app could not save which plastic is in the printer. It may ask you again the next time.",
}


def _file(port):
    """For the printer at this port, or for the chosen one if there is no port yet. None: no printer."""
    if port and not ports.is_real(port):
        return PRACTICE
    key = bed_height.printer_key()
    return FOLDER / f"{key}.toml" if key else None


def _load(path):
    try:
        plastic = tomllib.loads(path.read_text(encoding="utf-8")).get("plastic")
    except (OSError, ValueError):
        return ""
    return plastic if plastic in KNOWN else ""


def _forget(path):
    """A full disk still lets go of a file. Without it nothing is known, so the app will ask."""
    try:
        path.unlink(missing_ok=True)
    except OSError:
        try:
            path.write_bytes(b"")
        except OSError:
            pass


class LastIn:
    def __init__(self, on_trouble=lambda words: None):
        self._on_trouble = on_trouble
        self._lock = threading.Lock()       # guards the four below. Never held for the disk
        self._now = {}                      # by file. What counts, saved or not
        self._out = set()                   # the files where the person said that the ABS is out
        self._saved = {}                    # by file, as last written
        self._told = set()                  # what on_trouble() has already heard
        self._disk = threading.Lock()       # one at a time
        self._saving = []                   # threads

    @staticmethod
    def place(port):
        return _file(port)

    def read(self, port):
        path = _file(port)
        if path is None:
            return ""
        with self._lock:
            if path in self._now:
                return self._now[path]
        found = _load(path)
        if found:
            with self._lock:
                self._saved.setdefault(path, found)
                return self._now.setdefault(path, found)
        return ""

    def going_in(self, plastic, port, wait=0.0):
        path = _file(port)
        if path is None or plastic not in KNOWN:
            return
        with self._lock:
            now = self._now.get(path)
            if now == STAYS != plastic or now == plastic == self._saved.get(path):
                return
            if plastic == STAYS:
                self._out.discard(path)
            self._now[path] = plastic
        saving = self._save_soon(path)
        if plastic == STAYS:
            saving.join(wait)

    def came_clean(self, plastic, port):
        path = _file(port)
        if path is None or plastic not in KNOWN:
            return
        with self._lock:
            self._out.add(path)
            self._now[path] = plastic
        self._save_soon(path)

    def finish(self, wait=2.0):
        """The app closes: give the disk a moment."""
        end = time.monotonic() + wait
        for thread in self._saving:
            thread.join(max(0.0, end - time.monotonic()))

    def _save_soon(self, path):
        # A daemon, so that a stuck disk cannot keep a closed app alive.
        thread = threading.Thread(target=self._save, args=(path,), name="last plastic", daemon=True)
        self._saving = [each for each in self._saving if each.is_alive()] + [thread]
        thread.start()
        return thread

    def _save(self, path):
        with self._disk:                    # whoever comes last saves what counts then
            kept = _load(path)
            with self._lock:
                if kept == STAYS and path not in self._out:
                    self._now[path] = kept  # nobody had looked before
                plastic = self._now[path]
            try:
                if kept != plastic:
                    write(path, "# The plastic that was last in the nozzle of this printer.\n"
                                f'plastic = "{plastic}"\n')
            except OSError:
                if plastic == STAYS:
                    _forget(path)           # or the next time it would still say what was in before
                with self._lock:
                    self._saved.pop(path, None)
                    new = (path, plastic) not in self._told
                    self._told.add((path, plastic))
                if new:
                    self._on_trouble(NOT_SAVED[plastic])
            else:
                with self._lock:
                    self._saved[path] = plastic
