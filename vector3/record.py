"""Records each print by itself, for Past prints, what it used of the filament, and how far it got.
It never holds anything up.

    recorder = Recorder()                       # one for the window
    record = Record(recorder, job, port)        # one for each print
    run = PrintRun(..., on_progress=...)        # which calls record.noticed() first
    record.run(run)                             # in place of run.run(), on the printer's thread

past_prints.py, filament_left.py and unfinished.py wait for the disk, which can be slow, full or
stuck. So everything that has to do with it runs on a thread of its own: Stop, the heaters, the
print and the window never wait for it. Nothing here raises into a print; what went wrong is in the log.
"""
import datetime as dt
import logging
import queue
import threading
import time
import uuid
from typing import NamedTuple

from PySide6.QtCore import QObject, Signal

from . import chosen, filament_left, past_prints, ports, printjob, unfinished

PRACTICE = "Pretend printer"
UNKNOWN_PRINTER = "Not known"
CLOSING = "Closing."        # why, when safety.py stops because the app is closing
BETWEEN = " / "             # two notes that both had to be kept
AT_THE_END = 2.0            # seconds at most that closing the app waits for the disk


def together(*notes):
    """All of them in one, each once."""
    return BETWEEN.join(dict.fromkeys(part for note in notes for part in note.split(BETWEEN) if part))


class Refused(NamedTuple):
    """A note that the disk refused."""
    text: str
    seen: frozenset         # the notes it was meant to replace: see Recorder.note()


class Listed(NamedTuple):
    prints: list            # newest first, each a PastPrint
    damaged: int            # how many could not be read since the app was opened


class Recorder(QObject):
    """The thread, and the list as it was last read."""
    listed = Signal(object)             # Listed. After every change, and after read()
    left = Signal(object)               # `spools`, at the same moments as `listed`
    _done = Signal(object, object)      # what to call in the window's thread, and with what

    def __init__(self):
        super().__init__()
        self.now = ""                   # the key of the print that is going on
        self.spools = {}                # what is left, by plastic: see filament_left.py
        self.unsaved = {}               # each Refused note, by key. For the window's thread
        self.deleted = set()            # keys, since the app was opened. The same
        self._notes = {}                # as last written, by key. For the recorder's thread
        self._queue = queue.SimpleQueue()
        self._thread = None
        self._finished = False
        self._over = threading.Event()  # no print is going on that still has to be closed
        self._over.set()
        self._done.connect(self._deliver)

    # ---- from any thread. All of these return at once ---------------------
    def do(self, work, then=None, quiet=False):
        """Run work() on the recorder's thread, then then(its result) on the window's. The
        result is None if it failed. False if the app is closing. `quiet`: it changes nothing
        that the window shows."""
        if self._finished:
            return False
        self._queue.put((work, then, quiet))
        return True

    def start(self):
        """From the window's thread. Until then, everything waits its turn."""
        if self._thread is None:
            # A daemon, so that a stuck disk cannot keep a closed app alive.
            self._thread = threading.Thread(target=self._work, name="past prints", daemon=True)
            self._thread.start()

    def read(self):
        self.do(lambda: None)           # the list is read after everything that is done

    def answer(self, key, turned_out, then=None):
        self.do(lambda: past_prints.answer(key, turned_out), then)

    def note(self, key, text, seen, then=None):
        """`seen`: the notes the person had before them when changing it to `text`. Only those
        are written over. If it became something else meanwhile, both are kept: no words are
        ever lost. then() gets the note as it is now, or None if it could not be saved."""
        def work():
            now = self._notes.get(key, text)
            both = text if now in (*seen, text) else together(now, text)
            if not past_prints.note(key, both):
                return None
            self._notes[key] = both
            return both
        self.do(work, then)

    def delete(self, key, then=None):
        def tell(done):
            if done:
                self.deleted.add(key)
                self.unsaved.pop(key, None)
            if then is not None:
                then(done)
        self.do(lambda: past_prints.delete(key), tell)

    def used(self, plastic, mm):
        """A loading on a real printer has pushed in this much. Call it once for each."""
        name = uuid.uuid4().hex
        self.do(lambda: filament_left.count(name, plastic, mm))

    def finish(self, wait=AT_THE_END):
        """The app closes. False if the disk was too slow to keep everything."""
        if not self._finished:
            end = time.monotonic() + wait
            self._over.wait(wait)       # a print that closing has ended tells how it ended
            self._finished = True
            self._queue.put(None)
            if self._thread is not None:
                self._thread.join(max(0.0, end - time.monotonic()))
        return self._thread is None or not self._thread.is_alive()

    def going_on(self, is_it):
        """From the printer's thread: a print begins, or has been closed."""
        (self._over.clear if is_it else self._over.set)()

    # ---- the thread ---------------------------------------------------------
    def _work(self):
        self._safely(filament_left.look_back)       # before the first print of today
        news = False
        while (job := self._queue.get()) is not None:
            work, then, quiet = job
            news = news or not quiet
            result = self._safely(work)
            if then is not None:
                self._tell(self._done, then, result)
            if news and self._queue.empty():
                news = False
                self.spools = filament_left.read_all()
                self._tell(self.left, self.spools)
                self._tell(self.listed, self._safely(_read) or Listed([], 1))

    @staticmethod
    def _safely(work):
        try:
            return work()
        except Exception:
            logging.getLogger(__name__).exception("Past prints")
            return None

    @staticmethod
    def _tell(signal, *what):
        try:
            signal.emit(*what)
        except RuntimeError:            # the window has gone
            pass

    def _deliver(self, then, result):
        try:
            then(result)
        except RuntimeError:            # what asked has gone
            pass


def _read():
    # Each damaged one is counted once. put_aside() also knows of those that were first found
    # while saving or answering; read() of those that could not even be put aside.
    before = past_prints.put_aside()
    prints, unreadable = past_prints.read()
    after = past_prints.put_aside()
    return Listed(prints, after + max(0, unreadable - (after - before)))


class Record:
    """One print. noticed() and run() belong to the printer's thread."""

    def __init__(self, recorder, job, port, on_kept=None, clock=time.monotonic):
        """on_kept(key) is called in the window's thread once the print has ended and is kept,
        with "" if it could not be. Never if the print did not start."""
        self._recorder, self._job, self._port, self._clock = recorder, job, port, clock
        self._on_kept = on_kept and (lambda key: on_kept(key or ""))
        self._line = 0              # the last one sent, as in Progress...
        self._saved_at = 0.0        # ...and when it was last handed to unfinished.py
        self._saving = False        # only one at a time: a slow disk gets no queue of them
        self._ending = None
        self._start = None          # when it began, by the calendar...
        self._began = 0.0           # ...and by the clock
        self._printer = None
        self._name = uuid.uuid4().hex       # for the count of the filament
        self._real = ports.is_real(port)    # practice uses none
        self._first_stop = None     # (why, whether the app was closing) of the first one

    def stopping(self, reason, closing):
        """A stop begins, whoever caused it. Only the first says why the print ended: the app
        can be closed after something went wrong, and then it did not end the print.

        Call it on the thread that reports the stop: the print ends only after that.
        """
        if self._first_stop is None:
            self._first_stop = reason, closing

    def noticed(self, progress=None):
        """The first news of a print comes once it may start, and before anything is sent."""
        if progress is not None:
            self._line = progress.line
        if self._start is not None and not self._saving \
                and self._clock() - self._saved_at >= unfinished.EVERY:
            self._saving, self._saved_at = True, self._clock()
            self._recorder.do(self._how_far, quiet=True)
        if self._start is None:
            self._start, self._began = dt.datetime.now().astimezone(), self._clock()
            self._recorder.going_on(True)
            self._recorder.do(self._open)

    def run(self, print_run):
        kind, reason = printjob.FAILED, ""
        try:
            ending = print_run.run()
            kind, reason = ending.kind, ending.reason
            # Whether it was a fault or somebody's STOP, printjob.py knows best.
            if kind == printjob.FAILED and self._first_stop == (CLOSING, True):
                kind, reason = past_prints.CLOSED, ""       # which says it all
            self._ending = ending
            return ending
        finally:
            if self._start is not None:         # not refused before it began
                taken, fed = max(0.0, self._clock() - self._began), print_run.fed_mm
                if self._real:
                    self._recorder.do(lambda: filament_left.count(self._name, self._job.material, fed))
                self._recorder.do(lambda: self._close(kind, taken, reason, fed), self._on_kept)
                self._recorder.going_on(False)

    # ---- on the recorder's thread ---------------------------------------------
    def _about(self):
        if self._printer is None:
            self._printer = printer_name(self._port)    # once: it is part of which print it is
        summary, height = self._job.check.summary, self._job.height
        return dict(file=self._job.name, printer=self._printer, start=self._start,
                    bed_height=height.sliced if height.used is None else height.used,
                    nozzle=max(summary.nozzle_temps, default=None),
                    bed=max(summary.bed_temps, default=None), plastic=self._job.material)

    def _open(self):
        # First, and it never raises: the print before must be forgotten, whatever fails after it.
        unfinished.begin(self._name, self._job, printer_key(self._port), not self._real)
        if self._real:
            filament_left.begin(self._name, self._job.material)
        self._recorder.now = past_prints.begin(**self._about())

    def _how_far(self):
        try:
            unfinished.sent(self._name, self._line)     # as it is now, not when this was asked
        finally:
            self._saving = False

    def _close(self, kind, taken, reason, fed):
        self._recorder.now = ""
        end = self._ending
        unfinished.ended(self._name, end.line if end else self._line, kind,
                         end.bed if end else unfinished.NOT_KNOWN)
        return past_prints.add(**self._about(), taken=taken, ended=kind, filament_mm=fed,
                               reason=reason)


def printer_name(port):
    if not ports.is_real(port):
        return PRACTICE
    try:
        return chosen.remembered().label
    except Exception:           # none chosen, or the file cannot be read
        return UNKNOWN_PRINTER


def printer_key(port):
    """Which real printer it is, or "" if that is not known, or for practice."""
    try:
        return chosen.remembered().key if ports.is_real(port) else ""
    except Exception:           # as above
        return ""
