"""Does the printer work on background threads, so the window never freezes.

The window calls the methods here, which return at once, and hears back
through the signals. Never call the supervisor or link directly from the
window: they wait for the printer.
"""
import re
import threading
from collections import deque
from concurrent.futures import Future
from dataclasses import dataclass

from PySide6.QtCore import QObject, Signal

from . import link as L
from . import ports
from .gate import Refused
from .safety import Stopped, Supervisor

# What the printer says about once a second while it waits to reach a temperature.
PROGRESS = re.compile(r"T:\s*(-?\d+)(?:\s+B:\s*(-?\d+))?")


@dataclass(frozen=True)
class Reading:
    nozzle: int
    bed: int | None             # None: no new bed reading this time
    nozzle_target: float
    bed_target: float
    homed: bool


def in_plain_words(problem):
    if isinstance(problem, L.PrinterFault):
        if problem.code == 1:
            return "The printer cannot read the nozzle temperature. Its sensor may be unplugged."
        return f"The printer reported a fault: {problem}"
    if isinstance(problem, (L.LinkError, Refused)):
        return str(problem)
    return f"Something went wrong in the app: {problem!r}"


class Abandoned(L.CannotConnect):
    """Stop or closing cut the connecting short."""


class PrinterWorker(QObject):
    CONNECTING = "Connecting"
    state_changed = Signal(str)         # one of the states in link.py
    reading = Signal(object)            # Reading
    busy_changed = Signal(str)          # what it is doing, "" when idle
    material_changed = Signal(str)      # the material in use, "" for none
    problem = Signal(str)               # plain words, ready to show
    stopping = Signal(str)              # a stop has begun, and why
    stopped = Signal(object)            # it ended: has .heaters_off and .message
    restarted = Signal(str)             # the printer restarted by itself
    closed = Signal(str)                # "" if the heaters are off, else a warning

    def __init__(self, parent=None, poll=1.0, guard_args=(), **link_options):
        super().__init__(parent)
        link = L.PrinterLink(on_state=self._state, on_line=self._line, **link_options)
        self.supervisor = Supervisor(None, link=link, on_event=self._event, poll=poll,
                                     guard_args=guard_args)
        self.link = link
        self._open = False              # connected at some point and not closed since
        self._abandon = False           # give up on connecting
        self._stop_thread = None
        self._stop_wanted = None        # the reason, while one is still to be done
        self._bed_trusted = False
        self._close_thread = None
        self._news = threading.Condition()      # guards the four below
        self._jobs = deque()
        self._doing = ""                # what the job being run is called
        self._closing = False
        self._ending = False
        self._thread = threading.Thread(target=self._run, name="printer worker", daemon=True)
        self._thread.start()

    # ---- for the window --------------------------------------------------
    @property
    def limits(self):
        return self.link.gate.limits

    @property
    def retrying(self):
        """The heaters may be on, and the supervisor keeps trying to reach them."""
        return self._open and self.supervisor.danger

    def submit(self, work, doing="Working"):
        """Run work(supervisor) after anything already waiting. Returns a Future.

        Problems are also announced through `problem`. Do not wait for the
        Future from the window's thread. It is cancelled if the app is closing.
        """
        future = Future()
        with self._news:
            if self._closing or self._ending:
                future.cancel()
            else:
                self._jobs.append((work, doing, future))
                self._news.notify_all()
        return future

    def ask(self, command, doing="Working", timeout=10.0):
        return self.submit(lambda printer: printer.link.ask(command, timeout), doing)

    def connect_to(self, port):
        return self.submit(lambda _: self._connect(port), self.CONNECTING)

    def choose_material(self, name):
        return self.submit(lambda _: self._choose(name), "Changing material")

    def stop_printer(self, reason="Stopped by you."):
        """Heaters off now, whatever is going on. Ends with `stopped`.

        Pressing again while a stop is running adds at most one more.
        """
        with self._news:
            self._drop_jobs()
            self._stop_wanted = reason
            if self._stop_thread is None:
                self._stop_thread = threading.Thread(target=self._stop, name="stop", daemon=True)
                self._stop_thread.start()

    def carry_on(self):
        """After a stop: the person has seen why and wants to continue."""
        try:
            self.supervisor.carry_on()
        except Refused as reason:
            self.problem.emit(in_plain_words(reason))
            return False
        self._correct_window()
        return True

    def close_printer(self):
        """Heaters off, then disconnect. Accepts no more work. Ends with `closed`."""
        with self._news:
            self._closing = True
            self._drop_jobs()
        if not self.close_in_progress():
            self._close_thread = threading.Thread(target=self._close, name="closing", daemon=True)
            self._close_thread.start()

    def close_in_progress(self):
        return self._close_thread is not None and self._close_thread.is_alive()

    def stay_open(self):
        """The app is not closing after all: accept work again."""
        with self._news:
            self._closing = False
        self._correct_window()

    def finish(self):
        """End the background work, once the window has gone. May wait."""
        with self._news:
            self._ending = True
            self._drop_jobs()
            self._news.notify_all()
        if self._open and not self.close_in_progress():
            self.supervisor.close()     # not the usual way out: heaters off first
            self._open = False
        self.link.disconnect()          # also ends any wait for a reply
        self._thread.join(3)

    # ---- worker thread ---------------------------------------------------
    def _run(self):
        while True:
            with self._news:
                self._news.wait_for(lambda: self._jobs or self._ending)
                if self._ending:
                    return
                work, doing, future = self._jobs.popleft()
                self._doing = doing
            self._do(work, doing, future)

    def _do(self, work, doing, future):
        self._tell(self.busy_changed, doing)
        result = failure = None
        try:
            result = work(self.supervisor)
        except Exception as problem:    # the worker must survive anything
            failure = problem
            if not (self._closing or self._ending or isinstance(problem, Abandoned)):
                self._tell(self.problem, in_plain_words(problem))
        with self._news:
            self._doing = ""
            self._news.notify_all()
        self._tell(self.busy_changed, "")
        if failure:
            future.set_exception(failure)
        else:
            future.set_result(result)

    def _connect(self, port):
        if self.link.state != L.DISCONNECTED:
            raise L.CannotConnect("Already connected.")
        if self.retrying:
            raise L.CannotConnect("The app is already trying to reach the printer.")
        if ports.is_real(port):
            ports.check_may_connect(port)
        try:
            if self._open:              # the cable came out: end the old watch first
                self.supervisor.close()
                self._open = False
            if self._abandon:
                raise Abandoned("Stopped before connecting.")
            self._bed_trusted = False
            self.supervisor.port = port
            self.supervisor.connect()
            self._open = True
        except L.LinkError as problem:
            if self._abandon:
                raise Abandoned("Stopped while connecting.") from problem
            raise
        self._tell(self.state_changed, self.link.state)

    def _choose(self, name):
        try:
            self.link.gate.choose_material(name)
        finally:
            self._tell_material()

    # ---- stopping and closing threads -------------------------------------
    def _abandon_connecting(self):
        """If the app is busy connecting, end that now. The start-up is long."""
        self._abandon = True
        try:
            while self._doing == self.CONNECTING:
                if self.link.state == L.STARTING:
                    self.link.disconnect()
                with self._news:
                    self._news.wait_for(lambda: self._doing != self.CONNECTING, 0.1)
        finally:
            self._abandon = False

    def _stop(self):
        while True:
            with self._news:
                reason, self._stop_wanted = self._stop_wanted, None
                if reason is None:
                    self._stop_thread = None
                    return
            try:
                self._stop_once(reason)
            except Exception as problem:
                self._tell(self.problem, f"{in_plain_words(problem)} If the printer is hot or "
                           "moving, switch it off at its power switch.")

    def _stop_once(self, reason):
        if self.close_in_progress():
            return                      # already turning the heaters off
        connecting = self._doing == self.CONNECTING
        if connecting:
            self._tell(self.stopping, reason)
            self._abandon_connecting()
        if self._open:
            self.supervisor.stop(reason)
        elif self.supervisor.danger:    # a failed close: try again, and stay disconnected
            self.supervisor.close()
        elif connecting:
            self._tell(self.stopped, Stopped(reason, True, "never on"))
        else:
            self._tell(self.problem, "The app is not connected, so it has nothing to stop. If the "
                       "printer is hot or moving, switch it off at its power switch.")

    def _close(self):
        warning = ""
        try:
            self._abandon_connecting()
            if self._open or self.supervisor.danger:
                result = self.supervisor.close()
                self._open = False
                if not result.heaters_off:
                    warning = result.message
        except Exception as problem:
            warning = in_plain_words(problem)
        self._tell(self.closed, warning)

    # ---- called by the supervisor and link, from any thread --------------
    def _event(self, kind, detail):
        if kind == "temperatures":
            self._bed_trusted = detail.bed is not None
            self._tell_reading(detail.nozzle, detail.bed)
        elif kind in ("stopping", "stopped", "restarted"):
            self._tell(getattr(self, kind), detail)

    def _state(self, state):
        self._tell(self.state_changed, state)

    def _line(self, direction, text):
        found = PROGRESS.match(text) if direction == "received" else None
        if found:
            bed = int(found[2]) if found[2] and self._bed_trusted else None
            self._tell_reading(int(found[1]), bed)

    # ---- inside ----------------------------------------------------------
    def _tell_reading(self, nozzle, bed):
        state = self.link.gate.state
        self._tell(self.reading, Reading(nozzle, bed, state.nozzle_target, state.bed_target,
                                         homed=state.homed >= set("XYZ")))

    def _tell_material(self):
        chosen = self.link.gate.material
        self._tell(self.material_changed, chosen.name if chosen else "")

    def _correct_window(self):
        """Put right anything the window showed for work that was then dropped."""
        self._tell(self.busy_changed, self._doing)
        self._tell_material()

    @staticmethod
    def _tell(signal, value):
        try:
            signal.emit(value)
        except RuntimeError:
            pass                        # the window is already gone

    def _drop_jobs(self):
        """Call with self._news held."""
        while self._jobs:
            self._jobs.popleft()[2].cancel()
