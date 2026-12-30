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
from . import bed_height, cooling, ports
from .gate import Refused
from .last_in import STAYS, LastIn
from .safety import Stopped, Supervisor

# What the printer says about once a second while it waits to reach a temperature.
PROGRESS = re.compile(r"T:\s*(-?\d+)(?:\s+B:\s*(-?\d+))?")

# What safety.py says when guard.py has ended, before heating and while a heater is on.
GUARD_ENDED = ("The crash guard is not running, so heating is not allowed.",
               "The crash guard stopped running.")
NO_GUARD = "The app's crash guard is not running."
WHY_GUARD = ("It turns the heaters off if the app stops working, so the app does not heat without "
             "it.")
IF_AGAIN = "If this comes back, close the app and open it again."
GUARD_GONE = (f"{NO_GUARD} {WHY_GUARD} Go to Printer, press Disconnect, then connect again. "
              f"{IF_AGAIN}")
FIRST_READING = "Keep the hood down for a moment."          # normal just after connecting, but not for longer
FIRST_READING_SECONDS = 10
NO_READING = "The app cannot read the nozzle now. Treat it as hot."
MEANWHILE = "The heat is off, so you can do something else meanwhile."     # only when that is sure
# What the same words become once the person has done the first and then the second half of it.
GUARD_HAD = "The app's crash guard had stopped."
GUARD_NEXT = f"{GUARD_HAD} {WHY_GUARD} Now go to Printer and connect again."
GUARD_BACK = "The app's crash guard had stopped, so {}. The guard is running again now."
GUARD_AND_PRINT = "The app's crash guard had stopped, so the app stopped the print."


@dataclass(frozen=True)
class Reading:
    nozzle: int
    bed: int | None             # None: no new bed reading this time
    nozzle_target: float
    bed_target: float
    homed: bool


def about_guard(text):
    """The same text, but it also says what to do if the crash guard has ended."""
    for reason in GUARD_ENDED:
        text = text.replace(reason, GUARD_GONE)
    return text


def in_plain_words(problem):
    if isinstance(problem, L.PrinterFault):
        if problem.code == 1:
            return "The printer cannot read the nozzle temperature. Its sensor may be unplugged."
        return f"The printer reported a fault: {problem}"
    if isinstance(problem, (L.LinkError, Refused, bed_height.HeightProblem)):
        return about_guard(str(problem))
    return f"Something went wrong in the app: {problem!r}"


def heat_off_work(printer):
    for command in ("M104 S0", "M140 S0"):
        try:
            printer.link.ask(command, timeout=4)
        except L.PrinterFault:
            pass                # an error reply still means it was obeyed


class Claim:
    """The printer, kept for one long job with waits for a person in between.

    Got from PrinterWorker.claim(). While it lasts, only work submitted through
    it is accepted. It lasts until release() AND until the last of that work has
    ended. Stop, a restart, a lost connection and closing release it as well.
    """

    def __init__(self, worker, name):
        self._worker, self.name = worker, name
        self.ending = False             # accepts no more work
        self.leaving = False            # only tidying up now

    def submit(self, work, doing="Working"):
        """As PrinterWorker.submit(). Cancelled if the claim has ended."""
        return self._worker._add(work, doing, self)

    def submit_last(self, work, doing="Working"):
        """For a job that is one long piece of work: released when that ends."""
        future = self.submit(work, doing)
        self._worker._release(self, leaving=False)
        return future

    def heat_off(self, doing="Turning the heat off"):
        """Accepted whoever has the printer, unless closing is already doing it."""
        return self._worker._add(heat_off_work, doing, self, always=True)

    def release(self):
        self._worker._release(self)


class Abandoned(L.CannotConnect):
    """Stop or closing cut the connecting short."""


class PrinterWorker(QObject):
    CONNECTING = "Connecting"
    state_changed = Signal(str)         # one of the states in link.py
    reading = Signal(object)            # Reading
    busy_changed = Signal(str)          # what it is doing, "" when idle
    material_changed = Signal(str)      # the material in use, "" for none
    problem = Signal(str)               # plain words, ready to show
    not_saved = Signal(str)             # which plastic is in the printer. Shown until the person closes it
    stopping = Signal(str)              # a stop has begun, and why
    stopped = Signal(object)            # it ended: has .heaters_off and .message
    restarted = Signal(str)             # the printer restarted by itself
    bed_lowered = Signal()              # the printer has confirmed that the bed is at the bottom
    claimed = Signal(str)               # the job that has the printer to itself, "" for none
    press_first_changed = Signal()      # other words in press_first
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
        self.stopped_for_test = False   # by a STOP that the Stop test asked for: panels/setup.py says so
        self._bed_trusted = False
        self._no_guard = False          # as the window last heard it
        self._close_thread = None
        self._lent = self._take_back = False    # see lend_material()
        self.last_in = LastIn(on_trouble=lambda words: self._tell(self.not_saved, words))
        self._nozzle = cooling.Nozzle()         # since the app was opened, whatever heated it
        self._nozzle_was_read = False           # since the printer was connected
        self._ready_at = None                   # when it was, to wait for the first reading
        self.clock = cooling.clock
        self._news = threading.Condition()      # guards the six below, and what is lent
        self._jobs = deque()            # (work, doing, future, claim or None)
        self._claim = None              # at most one at a time
        self._running = None            # the claim that the job being run belongs to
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
    def doing(self):
        """What the job being run is called, "" when idle."""
        return self._doing

    @property
    def closing(self):
        """The app is closing, because somebody asked it to."""
        return self._closing

    @property
    def retrying(self):
        """The heaters may be on, and the supervisor keeps trying to reach them."""
        return self._open and self.supervisor.danger

    @property
    def heater_stuck(self):
        """It gets hotter although it is set to off, so no command helps. The supervisor then
        tries nothing more until the USB link is gone. Only for what the pages say."""
        return self.retrying and self.supervisor._still_heating

    @property
    def guard_gone(self):
        """Connected, but the crash guard has ended: nothing will heat until the person
        connects again. Only for what the pages say. safety.py decides by itself."""
        guard = self.supervisor._guard
        return (self.link.state in (L.READY, L.NOT_ANSWERING) and not self.supervisor.danger
                and (guard is None or guard.poll() is not None))

    def as_it_is_now(self, text, so):
        """Words that were kept when the crash guard ended, without asking for what is done.
        `so`: what the app did because of it."""
        return text if self.guard_gone else text.replace(
            GUARD_GONE, GUARD_BACK.format(so) if self.link.state in (L.READY, L.NOT_ANSWERING)
            else GUARD_NEXT)

    def submit(self, work, doing="Working"):
        """Run work(supervisor) after anything already waiting. Returns a Future.

        Problems are also announced through `problem`. Do not wait for the
        Future from the window's thread. It is cancelled if the app is closing,
        and fails at once with Refused while a Claim has the printer.
        """
        return self._add(work, doing)

    def claim(self, name):
        """Keep the printer for one long job, such as "The paper test".

        Returns a Claim, or None after saying why not through `problem`.
        Anything submitted earlier still goes first.
        """
        with self._news:
            why_not = self._why_no_claim()
            if not why_not:
                self._claim = Claim(self, name)
                self._tell(self.claimed, name)
                return self._claim
        self._tell(self.problem, why_not)
        return None

    def too_soon_for_hands(self, hood=""):
        """Why nobody should reach near the nozzle yet, in plain words, or "". For a page that is
        about to ask for it, and can wait. After a cold start only until the first reading.
        `hood`: more words about it."""
        nozzle = self._nozzle
        if self.link.gate.state.nozzle_target > 0:
            return "The nozzle is being heated."
        if left := nozzle.seconds_left(self.clock()):
            safe = self.link.state == L.READY and not (
                nozzle.odd or self.link.gate.state.heating or self.supervisor.danger
                or self.supervisor._maybe_hot)
            return ("The nozzle was hot a short while ago, and a sensor can be wrong. Wait about "
                    f"{cooling.in_minutes(left)} more{hood}." + (f" {MEANWHILE}" if safe else ""))
        if not self._nozzle_was_read:           # it can still be hot from before
            ready_at = self._ready_at
            soon = ready_at is not None and self.clock() - ready_at < FIRST_READING_SECONDS
            return FIRST_READING if soon and self.link.state == L.READY else NO_READING
        if nozzle.odd:
            return "The nozzle reading does not look right. Treat the nozzle as hot."
        if nozzle.degrees is not None and nozzle.degrees >= cooling.NOZZLE_COOL:
            return f"Wait until the nozzle is under {cooling.NOZZLE_COOL} °C{hood}."
        return ""

    def in_the_way(self):
        """Why nothing new can start now, in plain words, or "" if it can."""
        claim = self._claim
        if claim is None:
            return ""
        if claim.leaving:
            return f"{claim.name} is just finishing. Wait a moment."
        return (f"{claim.name} is using the printer, so nothing else can. Finish it first, or "
                "press STOP.")

    def ask(self, command, doing="Working", timeout=10.0):
        return self.submit(lambda printer: printer.link.ask(command, timeout), doing)

    def connect_to(self, port):
        return self.submit(lambda _: self._connect(port), self.CONNECTING)

    def use_chosen_height(self):
        """Another printer has been chosen: go by its height, or by none."""
        return self.submit(lambda _: self._use_chosen_height(), "Looking up the bed height")

    def disconnect_printer(self):
        """Heaters off and let go of the port. The app stays open."""
        return self.submit(lambda _: self._disconnect(), "Disconnecting")

    def choose_material(self, name, nozzle=None):
        """`nozzle`: which_nozzle when the person chose. It may be another one by the time it is done."""
        nozzle = nozzle or self.which_nozzle
        future = self.submit(lambda _: self._choose(name, nozzle), "Changing material")
        if future.done() and (future.cancelled() or future.exception()):
            self._tell_material()       # the window already shows the new one
        return future

    @property
    def last_plastic(self):
        """What was last in the nozzle of the connected printer, or else of the chosen one:
        "ABS", "PLA", or "" if it is not known: then ask before PLA. See last_in.py."""
        return self.last_in.read(self._port_now())

    @property
    def which_nozzle(self):
        """Changes with the printer and with connecting: a question about one is not about the next."""
        return self.last_in.place(self._port_now()), self.link.state == L.DISCONNECTED

    def plastic_goes_in(self, plastic, wait=0.0):
        """Just before filament of this plastic is pushed through the nozzle. Give a wait only on this
        thread, never on the window's: see last_in.py."""
        self.last_in.going_in(plastic, self._port_now(), wait)

    def came_clean(self, plastic):
        """The person says that what was in the nozzle before is out."""
        self.last_in.came_clean(plastic, self._port_now())

    def _port_now(self):
        return None if self.link.state == L.DISCONNECTED else self.supervisor.port

    def lend_material(self, name):
        """For a test that heats while nobody has chosen a plastic: the gate wants one. Call it
        on the worker's thread, and take_back_material() when the test is over, however it ended."""
        with self._news:
            if self.link.gate.material is not None:
                if self._lent:
                    self._take_back = False     # still lent, as the heat was not off yet
                return
            self.link.gate.choose_material(name)
            self._lent, self._take_back = True, False
        self._tell_material()

    def take_back_material(self):
        """Nothing is chosen again, once the heat is off. What the person chose stays."""
        self._take_back = True
        self._settle_material()

    def _settle_material(self):
        with self._news:                        # so that a choice of this moment is not lost
            if (not (self._lent and self._take_back) or self.link.gate.state.heating
                    or self.supervisor.danger or self.supervisor._maybe_hot):
                return
            self._lent = self._take_back = False
            self.link.gate.material = None      # so nothing can heat until the person has chosen
        self._tell_material()

    def stop_printer(self, reason="Stopped by you."):
        """Heaters off now, whatever is going on. Ends with `stopped`.

        Pressing again while a stop is running adds at most one more.
        """
        with self._news:
            self._drop_jobs()
            self._end_claim()
            self._stop_wanted = reason
            if self._stop_thread is None:
                self._stop_thread = threading.Thread(target=self._stop, name="stop", daemon=True)
                self._stop_thread.start()

    def stop_is_for_test(self, yes):
        """The Stop test tells whether it asked for this STOP itself."""
        if self.stopped_for_test != yes:
            self.stopped_for_test = yes
            self.press_first_changed.emit()

    @property
    def press_first(self):
        """What to press after a stop, for a page that has to wait for it. The Stop test asks for a STOP
        itself and then goes on by itself, so Carry on is not on the screen."""
        return ('The Stop test is not over yet. Press "Back to the Stop test" first.' if self.stopped_for_test else
                "The printer is stopped. Press Carry on first.")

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
            self._end_claim()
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
            self._end_claim()
            self._news.notify_all()
        if self._open and not self.close_in_progress():
            self.supervisor.close()     # not the usual way out: heaters off first
            self._open = False
        self.link.disconnect()          # also ends any wait for a reply
        self._thread.join(3)
        self.last_in.finish()

    # ---- worker thread ---------------------------------------------------
    def _run(self):
        while True:
            with self._news:
                self._news.wait_for(lambda: self._jobs or self._ending)
                if self._ending:
                    return
                work, doing, future, self._running = self._jobs.popleft()
                self._doing = doing
            self._do(work, doing, future)

    def _do(self, work, doing, future):
        wanted = future.set_running_or_notify_cancel()
        self._tell(self.busy_changed, doing)
        result = failure = None
        try:
            if wanted:
                result = work(self.supervisor)
        except Exception as problem:    # the worker must survive anything
            failure = problem
            if not (self._closing or self._ending or isinstance(problem, Abandoned)):
                self._tell(self.problem, in_plain_words(problem))
        with self._news:
            self._doing, self._running = "", None
            self._settle_claim()
            self._news.notify_all()
        self._tell(self.busy_changed, "")
        if not wanted:
            return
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
        bed_height.use(self.limits)         # whatever happened since the app was opened
        chosen, last = self.link.gate.material, self.last_in.read(port)
        if chosen and self._must_ask(chosen.name, last):
            self.link.gate.material = None  # it was chosen for another printer: ask for this one
            self._tell_material()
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

    def _use_chosen_height(self):
        if self.link.state == L.DISCONNECTED:       # _connect() does it otherwise
            self.link.gate.forget_position()        # it was worked out from the old height
            bed_height.use(self.limits)
            bed_height.refresh_profile(self.limits.usual_z_bottom)

    def _disconnect(self):
        result = self.supervisor.close()
        self._open = False
        if not result.heaters_off:
            raise L.LinkError(result.message)

    def _must_ask(self, name, last):
        """Whether a plastic chosen for no printer yet, or another one, could block this nozzle."""
        return name != STAYS and last != name and bool(last or self.limits.materials[STAYS].unlocked)

    def _choose(self, name, nozzle):
        try:
            if nozzle != self.which_nozzle and self._must_ask(name, self.last_plastic):
                return                      # chosen just before it was connected: ask for this one
            with self._news:
                self.link.gate.choose_material(name)
                self._lent = False          # from now on it is the person's own choice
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
        if kind in ("stopping", "restarted"):
            # Whoever caused it: the job cannot go on, not even after Carry on.
            with self._news:
                self._drop_jobs(self._claim)
                self._end_claim()
        if kind == "temperatures":
            self._bed_trusted = detail.bed is not None
            self._tell_reading(detail.nozzle, detail.bed)
            self._settle_material()
            if self._no_guard != self.guard_gone:
                self._no_guard = not self._no_guard
                self._tell(self.state_changed, self.link.state)     # what may be done has changed
        elif kind in ("stopping", "stopped", "restarted"):
            self._tell(getattr(self, kind), detail)
            self._settle_material()
        elif kind == "bed lowered":
            try:
                self.bed_lowered.emit()
            except RuntimeError:
                pass                        # the window is already gone
        elif kind == "identified":
            self._tell(self.state_changed, self.link.state)     # what may be done has changed

    def _state(self, state):
        if state in (L.DISCONNECTED, L.STARTING):
            self._nozzle_was_read, self._ready_at = False, None
            self._end_claim()           # its waiting work fails by itself, and says why
        elif state == L.READY and self._ready_at is None:
            self._ready_at = self.clock()
        self._tell(self.state_changed, state)

    def _line(self, direction, text):
        found = PROGRESS.match(text) if direction == "received" else None
        if found:
            bed = int(found[2]) if found[2] and self._bed_trusted else None
            self._tell_reading(int(found[1]), bed)

    # ---- one long job at a time --------------------------------------------
    def _add(self, work, doing, claim=None, always=False):
        """The one place where work is let in."""
        future, refusal = Future(), ""
        with self._news:
            current = claim is not None and claim is self._claim and not claim.ending
            if self._closing or self._ending or not (claim is None or current or always):
                future.cancel()
            elif claim is None and self._claim is not None:
                refusal = self.in_the_way()
            else:
                self._jobs.append((work, doing, future, claim))
                self._news.notify_all()
        if refusal:
            future.set_exception(Refused(refusal))
            self._tell(self.problem, refusal)
        return future

    def _why_no_claim(self):
        """Call with self._news held.

        What is checked here also ends a claim, through _event or _state, and is
        set before those are called. So a claim cannot slip in between.
        """
        if self._claim is not None:
            return self.in_the_way()
        if self._closing or self._ending:
            return "The app is closing."
        if self._stop_thread is not None:
            return "The app is stopping the printer. Wait until that is done."
        if self.link.gate.stopped:
            return self.press_first
        if self.link.state in (L.DISCONNECTED, L.STARTING):
            return "Connect to the printer first."
        return self.link.gate.unknown

    def _release(self, claim, leaving=True):
        with self._news:
            claim.ending = True
            claim.leaving = claim.leaving or leaving
            self._settle_claim()

    def _end_claim(self):
        """Whoever has the printer loses it, once the work already let in has ended."""
        with self._news:
            if self._claim is not None:
                self._claim.ending = self._claim.leaving = True
                self._settle_claim()

    def _settle_claim(self):
        """Free the printer once the claim has ended and so has all its work.

        Call with self._news held.
        """
        claim = self._claim
        if claim is None or not claim.ending or self._running is claim \
                or any(job[3] is claim for job in self._jobs):
            return
        self._claim = None
        self._tell(self.claimed, "")

    # ---- inside ----------------------------------------------------------
    def _tell_reading(self, nozzle, bed):
        state = self.link.gate.state
        self._nozzle.read(nozzle, self.clock(), state.nozzle_target)
        if self.link.settling and not state.heating:
            # Not a broken sensor, only one that is not ready yet.
            nozzle, bed = (each if each is None or each >= 5 else None for each in (nozzle, bed))
        self._nozzle_was_read = self._nozzle_was_read or nozzle is not None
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

    def _drop_jobs(self, only=...):
        """Cancel waiting work: all of it, or only what belongs to this claim.

        Call with self._news held.
        """
        dropped = [job for job in self._jobs if only is ... or job[3] is not None and job[3] is only]
        for job in dropped:
            self._jobs.remove(job)
        for job in dropped:
            job[2].cancel()
