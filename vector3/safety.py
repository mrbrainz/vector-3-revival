"""Stop, and the heater watchdog.

Supervisor is what the app uses to work with the printer. It owns the link and:

- checks the temperatures about once a second and stops on any sign of trouble
- gives one stop() that works whatever the printer is doing
- runs a separate guard program (guard.py) that turns the heaters off if this
  app crashes or freezes
- turns no heater of a real printer on before Stop has been proven on it (proof.py),
  except for the short Stop test itself: begin_trial()

How stop() works. While the printer homes or waits for heat it reads nothing,
so "heater off" would sit in a queue. If it does not confirm within about two
seconds, the USB port is closed and opened again. That restarts the board,
which turns both heaters off.

Who has the port. Two programs on one port would restart the printer under each
other, so it is always exactly one of them: the app between connect() and
close(), the guard if close() could not turn the heaters off. To try again
(connect(), close() or stop()) the app asks for the port and waits until the
guard says it has let go. The guard never stops watching, so if the app dies at
any point the guard turns the heaters off. A lock file covers the rest: the app
and its guard share it, so an app started after a crash cannot use the port
until the old guard has finished.

When the heaters count as off. The gate notes "heater off" when it is sent, but
it may never arrive. So once both are set to off, the watchdog sends "off" again
itself, and only when the printer has answered both does it treat it as cold.
Until then everything is watched as if a heater were on.

None of this replaces the printer's power switch. If stop() cannot confirm,
it says so.
"""
import os
import select
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from . import computer, proof
from .gate import NOT_CHECKED, Gate, Refused
from .link import DISCONNECTED, CannotConnect, LinkError, PrinterFault, PrinterLink

GUARD = Path(__file__).with_name("guard.py")
POWER_SWITCH = "SWITCH THE PRINTER OFF AT ITS POWER SWITCH NOW."
REHEAT_BELOW = 100      # C, see too_warm()


@dataclass(frozen=True)
class Stopped:
    reason: str
    heaters_off: bool       # confirmed by the printer, by it restarting, or never on
    how: str                # "asked", "restarted", "never on" or "failed"

    @property
    def message(self):
        if self.how == "never on":
            return f"{self.reason} The heaters were not on."
        if self.heaters_off:
            return f"{self.reason} Heaters are off. The nozzle and bed stay hot for a while."
        return f"{self.reason} Could not confirm the heaters are off. {POWER_SWITCH}"


def too_warm(nozzle):
    """Why the nozzle cannot be heated again yet, or "".

    While the heat is off, the printer's own control winds itself down. Switched
    on again above about 110 C it gives little or no heat at first: on one printer
    the reading fell from 177 to 160 C and took 40 s to turn, which looks just like
    a broken heater. Below that it starts at full power. The published firmware fits this.
    """
    if nozzle is None or nozzle < REHEAT_BELOW:
        return ""
    return (f"The nozzle is still at {nozzle} °C. Wait until it is under {REHEAT_BELOW} °C: the "
            "printer is slow to heat up again from warm. This takes a few minutes.")


class HeaterWatch:
    """Judges one heater from its readings. No clock or printer of its own.

    `hot` holds the rules of [hot] in limits.toml. They go by the heat that was really set, never
    by the plastic chosen: up to hot["over"] nothing here is any different.
    """

    def __init__(self, name, over, idle, rise, fall, fall_seconds, after_off=None, hot=None,
                 low=None):
        self.name, self.over, self.idle = name, over, idle
        (self.step, self.window), self.fall, self.fall_seconds = rise, fall, fall_seconds
        self.after_off = after_off      # limits for the time just after switching off
        self.hot = hot
        self.was_hot = False            # it was set to a hot one, and has not cooled since
        self.off_at = None              # when that was, while it is still recent
        self.low = low                  # the [watchdog] rules, if _check_low() is for this heater
        self.sagging_since = self.down_at = None
        self.target = None
        self.missing = 0

    def check(self, now, reading, target, fan=True, jam=None):
        """A description of the problem, or None. `fan`: the part fan is on, or may be.
        `jam`: the stricter rules of [jam] in limits.toml, while one is being cleared."""
        # First, so that nothing is ever judged by a reading that is not real.
        # After a restart the first one is often 2 C, however hot it is.
        if reading < 5:
            self.missing += 1
            if self.missing < 2:
                return None
            return f"The {self.name} sensor is not reading. Is it unplugged?"
        self.missing = 0
        if target != self.target:
            just_off = self.after_off and self.target and target <= 0
            # Turned down first, then off: still hot, and perhaps still on its way up.
            self.was_hot = self._is_hot(self.target) or (
                self.was_hot and reading > self.hot["over"])
            self.off_at, self.off_from, self.peak = now if just_off else None, reading, reading
            self.target = target
            self.lowest = self.best = self.top = reading
            self.best_at, self.low_since, self.reached = now, None, False
            self.sagging_since = None
            self.down_at = now if reading > target else None    # turned down
        # After turning down, the reading only has to fall, not be there already.
        self.lowest = min(self.lowest, reading)
        if self.off_at is not None:
            return self._check_after_off(now, reading)
        hot = self._is_hot(target)
        over = min(self.over, self.hot["nozzle_over"]) if hot else self.over
        if reading > max(target, self.lowest, self.idle) + over:
            return f"The {self.name} is too hot: {reading} C when set to {target:g} C."
        if target <= 0:
            return None
        if hot and not self.reached:
            # Heating slowly is allowed up there, so a sensor that slips out must show at once.
            self.top = max(self.top, reading)
            if reading <= self.top - self.hot["drop"]:
                return (f"The {self.name} reading fell from {self.top} C to {reading} C while it was "
                        "heating. The sensor may be loose.")
        slow = hot and self.best >= self.hot["slow_from"]
        step, window = (self.hot["nozzle_rise"] if slow else jam["nozzle_rise"] if jam else
                        (self.step, self.window))
        if not self.reached:
            if reading >= target - 3:
                self.reached = True
            elif reading >= self.best + step:
                self.best, self.best_at = reading, now
            elif now - self.best_at > window:
                if hot:
                    return f"The {self.name} only got to {self.top} C, not to {target:g} C."
                return f"The {self.name} is not heating up properly ({reading} C)."
        elif reading >= target - (jam["nozzle_fall"] if jam else self.fall):
            self.low_since = None
        elif self.low_since is None:
            self.low_since = now
        elif now - self.low_since > self.fall_seconds:
            return f"The {self.name} has cooled to {reading} C when set to {target:g} C."
        return self._check_low(now, reading, fan) if self.low else None

    def _check_low(self, now, reading, fan):
        """A little too low for too long. The sensor may be stuck there while the nozzle gets
        hotter and hotter. The part fan cools a healthy nozzle that far, so only without it."""
        rules, below = self.low, self.target - reading
        on_its_way = not self.reached or (self.down_at is not None
                                          and now - self.down_at < rules["low_waits"])
        if fan or on_its_way or below < rules["nozzle_low"] or self.target > rules["low_up_to"]:
            self.sagging_since = None
        elif self.sagging_since is None:
            self.sagging_since = now
        elif now - self.sagging_since >= rules["low_seconds"]:
            # Whether the heat is off is said after this, once it is known: see Stopped.
            return (f"The {self.name} read {reading} °C, {below:g} below its setting, for "
                    f"{rules['low_seconds']} seconds. The sensor may be loose or the heater weak. "
                    "Look at them once everything is cold. If it happens again, do not print until "
                    "you know why.")
        return None

    def _is_hot(self, target):
        return bool(self.hot and target and target > self.hot["over"])

    def _check_after_off(self, now, reading):
        """Just switched off: heat on its way to the sensor may still raise the reading.

        One printer's nozzle rose 32 C in 23 s after a Stop at 52 C. A heater
        that is stuck on looks the same at first, but does not stop climbing.
        """
        rules, since = self.after_off, now - self.off_at
        highest = self.hot["highest"] if self.was_hot else rules["highest"]
        most = min(self.off_from + rules["rise"], max(highest, self.off_from))
        wrong = reading > max(most, self.idle + self.over)
        if since <= rules["stop_climbing"]:
            self.peak = max(self.peak, reading)
        elif reading > self.idle:
            wrong = wrong or reading > self.peak + 1
            wrong = wrong or since > rules["start_falling"] and reading >= self.peak
        if wrong:
            return f"The {self.name} is switched off but still getting hotter: {reading} C."
        if since > rules["start_falling"]:
            self.off_at, self.lowest = None, reading    # from here on the usual rule
        return None


class Supervisor:
    """Connects, watches and stops.

    on_event(kind, detail) is called from background threads:
      "temperatures", Temperatures     every good reading
      "stopping", reason               Stop has begun
      "stopped", Stopped               Stop has finished
      "restarted", text                the printer restarted by itself
      "identified", text               it answered late what it is: gate.unknown
    `clock`, `poll` and `guard_args` exist so tests can run fast.
    """
    guard_patience = 45.0               # seconds prove_guard() gives it: longer than one try

    def __init__(self, port, link=None, on_event=None, poll=1.0,
                 clock=time.monotonic, guard_args=()):
        self.port = port
        self.link = link or PrinterLink(gate=Gate())
        self.gate = self.link.gate
        self.on_event = on_event or (lambda kind, detail: None)
        self.poll, self.clock, self.guard_args = poll, clock, guard_args
        self.last_stop = None
        self.danger = False             # heaters may be on and we cannot turn them off
        self._maybe_hot = False         # heat was asked for and not yet confirmed off
        self._heat_requests = 0
        self._still_heating = False     # it heats even though it is set to off
        self._stops = 0
        self._restarts_seen = 0
        limits = self.gate.limits
        self._rules = limits.watchdog
        self._watches = [
            HeaterWatch(name, limits.cutoff[f"{name}_over"], limits.cutoff[f"{name}_idle"],
                        self._rules[f"{name}_rise"], self._rules[f"{name}_fall"],
                        self._rules["fall_seconds"],
                        *((limits.after_off, limits.hot, self._rules) if name == "nozzle" else ()))
            for name in ("nozzle", "bed")]
        self._session = threading.Lock()    # one connect() or close() at a time
        self._stopping = threading.Lock()   # held while the port changes hands, too
        self._open = False              # between connect() and close(): the port is ours
        self._port = None               # self.port as it was at the last connect()
        self._port_lock = None          # shared with the guard; see _claim_port()
        self._guard = None
        self._guard_lock = threading.Lock()
        self._requests = 0
        self._awake = None
        self._quit = threading.Event()
        self._thread = None
        self._heard_at = self._busy_until = 0.0
        self._trial_until = None    # the Stop test may heat until then
        self._jam_until = 0.0       # and clearing a jam until then, while gate.jam is set

    # ---- starting and finishing ------------------------------------------
    def connect(self):
        """Open self.port and start watching.

        Raises CannotConnect if that fails, if already connected, or if a guard
        has the port and does not let go.
        """
        with self._session:
            with self._stopping:
                if self._open:
                    raise CannotConnect("Already connected.")
                new = self.port != self._port
                if not new and not self._take_port_back():
                    raise CannotConnect("The crash guard is still busy with the printer. Wait half a "
                                        f"minute, then try again. The heaters may be on. {POWER_SWITCH}")
                lock = self._port_lock
                if new or lock is None:
                    lock = self._claim_port(self.port)
                if lock is None:
                    raise CannotConnect(
                        "The printer is already in use. If the app crashed or was closed while "
                        "hot, its crash guard is still trying to turn the heaters off: wait half a "
                        "minute, then try again. If you are not sure the heaters are off, switch "
                        "the printer off at its power switch.")
                if new:                     # a guard busy with another port stays there
                    self._let_go()
                self._port, self._port_lock = self.port, lock
                self._open = True
                self.gate.stopped = False
            try:
                # First the guard, knowing if the heaters may be on. Then the port.
                if not self._beat():
                    raise CannotConnect("The crash guard could not be started.")
                self.link.connect(self._port)
            except BaseException as problem:
                with self._stopping:        # a stop() may be using the link
                    self._finish()
                if self.danger and isinstance(problem, LinkError):
                    raise CannotConnect(
                        f"{problem} The heaters may still be on. {POWER_SWITCH}") from problem
                raise
            # The board has just started, so the heaters are off.
            self._heard_at = self.clock()
            self.danger = self._maybe_hot = self._still_heating = False
            self.end_trial()
            self._restarts_seen = self.link.restarts
            for watch in self._watches:
                watch.target = None         # judge afresh, not by the last session
            self.link.before_heating = self._before_heating
            self._quit.clear()
            self._thread = threading.Thread(target=self._watch, name="watchdog", daemon=True)
            self._thread.start()

    def close(self):
        """Heaters off, then disconnect. Returns a Stopped.

        If it fails, the guard keeps trying. Call it again for another go.
        """
        with self._session:
            self._quit.set()
            if self._thread and self._thread is not threading.current_thread():
                self._thread.join()
            return self._end("Closing.")

    def _end(self, reason):
        self.gate.stopped = True
        with self._stopping:
            result = self._stop(reason)
            if self._open:
                self._finish()
            return result

    def _finish(self):
        """Let go of the port. Call with _stopping held."""
        self.link.before_heating = None
        self.link.disconnect()
        with self._guard_lock:
            if self._maybe_hot:
                # Now it is the guard's job. We keep the pipe and the lock, to
                # ask for the port back, but must not touch the port until then.
                if not self._tell_guard("yours") and self._start_guard():
                    self._tell_guard("yours")
            else:
                self._tell_guard("bye")
        if not self._maybe_hot:
            self._let_go()
        self._open = False
        self._keep_mac_awake(False)

    def _let_go(self):
        """Forget the guard. If it has work left, it carries on and keeps the lock."""
        with self._guard_lock:
            self._forget_guard()
        if self._port_lock is not None:
            os.close(self._port_lock)
            self._port_lock = None

    # ---- stop ------------------------------------------------------------
    def stop(self, reason="Stopped by you."):
        """Heaters and motors off, whatever is going on. Safe from any thread.

        Afterwards only heat-off commands are allowed until carry_on().
        """
        self.gate.stopped = True            # first: blocks every other sender
        with self._stopping:
            return self._stop(reason)

    def _stop(self, reason):
        """Call with _stopping held."""
        self.gate.stopped = True            # again: a connect() may have cleared it
        self._stops += 1
        self.on_event("stopping", reason)
        closed = not self._open
        if closed:
            how = self._stop_after_closing()
        elif self._ask_off():
            how = "asked"
        elif self._restart_board():
            how = "restarted"
        else:
            how = "failed" if self._maybe_hot else "never on"
        if self._still_heating:
            how = "failed"
        result = Stopped(reason, how != "failed", how)
        self.danger = self._maybe_hot = not result.heaters_off
        self.gate.jam = False
        if closed:
            self._finish()
        self.last_stop = result
        self.on_event("stopped", result)
        return result

    def _stop_after_closing(self):
        """The port is not ours, but the last close() may have left heat on."""
        if not self._maybe_hot:
            return "never on"
        if not self._take_port_back():
            return "failed"
        if not self._maybe_hot:
            return "restarted"              # the guard had already done it
        self._beat()                        # starts a new guard if the old one gave up
        return "restarted" if self._restart_board() else "failed"

    def carry_on(self):
        """The person has seen why it stopped and wants to continue."""
        if self.danger:
            raise Refused(f"The heaters may still be on. {POWER_SWITCH}")
        self.gate.stopped = False

    def expect_busy(self, seconds):
        """Say that the next command keeps the printer too busy to answer.

        For homing and long moves. Without this, silence with a heater on
        counts as a fault.
        """
        self._busy_until = self.clock() + seconds

    # ---- the Stop test ---------------------------------------------------
    def begin_trial(self, seconds, nozzle, bed):
        """Allow a little heat for the Stop test, before Stop has been proven.

        No hotter than this, and the watchdog stops everything after so many seconds.
        Always followed by end_trial(), once the heat is off.
        """
        self._must_be_off()
        self._busy_until = 0.0              # an earlier long move excuses no silence now
        self.gate.trial = {"nozzle": nozzle, "bed": bed}
        self._trial_until = self.clock() + seconds

    def end_trial(self):
        self._trial_until = self.gate.trial = None

    def _must_be_off(self):
        if self.gate.stopped or self._maybe_hot or self.gate.state.heating:
            raise Refused("A heater is on, or the printer is stopped.")
        if self.gate.jam:
            raise Refused("A jam is being cleared.")

    # ---- clearing a jam --------------------------------------------------
    def begin_jam(self):
        """Allow one heating by the rules of [jam] in limits.toml: hotter than PLA may be printed.

        The gate then lets nothing move but the filament, and the watchdog is stricter and
        stops everything after so many minutes. It ends as soon as the nozzle is set to off,
        with Stop, and when the printer restarts. Stop must have been proven, as for any heat.
        """
        rules = self.gate.limits.jam
        if not rules:
            raise Refused("The limits for clearing a jam are missing.")
        self._must_be_off()
        if self.gate.trial or self.link.printing:
            raise Refused("The printer is busy with something else.")
        self._busy_until = 0.0              # an earlier long move excuses no silence now
        self._jam_until = self.clock() + rules["minutes"] * 60
        self.gate.jam = True

    def end_jam(self):
        """For a try that ends before it was heated. After that, turning the heat off ends it."""
        if self.gate.state.nozzle_target > 0:
            raise Refused("Turn the heat off first.")
        self.gate.jam = False

    def prove_guard(self, quiet):
        """Go silent with the heat on, as if this app had died, and let the guard do its job.

        When a program dies, the Mac closes its port and its end of the pipe to the guard.
        This does just those two things, in that order. The guard cannot tell the
        difference, and from here on does what it does after a crash.

        Then the port is left alone until `quiet` seconds after that. Opening it restarts
        the printer too, so only a nozzle that had been cooling for a while by then shows
        that the guard did it. Raises LinkError if the guard fails, after a Stop.

        The app dying, freezing or closing at any point here changes nothing: the guard is
        already at work. Stop waits for the guard, at most guard_patience seconds.
        """
        with self._stopping:
            guard = self._guard
            if self.gate.stopped or not self._open or not self._maybe_hot \
                    or not self.gate.state.heating or guard is None or guard.poll() is not None:
                raise Refused("There is nothing for the crash guard to do.")
            self._stops += 1                # a check the watchdog has begun no longer counts
            began = self.clock()
            self.link.disconnect()
            with self._guard_lock:
                try:
                    guard.stdin.close()
                except OSError:
                    pass                    # it died just now: the wait below shows it
            try:
                done = guard.wait(self.guard_patience) == 0
            except subprocess.TimeoutExpired:
                guard.kill()                # it had its chance. A new one takes its place
                guard.wait()
                done = False
            if done:
                self._maybe_hot = False
            with self._guard_lock:
                self._forget_guard()
            self._beat()                    # starts a new guard
            if not done:
                self._stop("The crash guard did not turn the heat off.")
                raise LinkError("The crash guard did not turn the heat off.")
            while self.clock() - began < quiet:
                if self.gate.stopped or self._quit.wait(0.02):
                    break                   # Stop, or the app is closing: do not keep it waiting
            if not self._restart_board():
                raise LinkError("The crash guard has finished, but the app could not connect to the "
                                "printer again.")

    def _ask_off(self):
        if self.link.state == DISCONNECTED:
            return False
        for command in ("M104 S0", "M140 S0"):
            try:
                self.link.ask(command, timeout=1.0, patience=0.5)
            except PrinterFault:
                pass                        # an error reply still means it was obeyed
            except (LinkError, Refused):
                return False
        try:
            self.link.ask("M84", timeout=1.0, patience=0.5)
        except LinkError:
            pass
        return True

    def _restart_board(self, attempts=2):
        for _ in range(attempts):
            self.link.disconnect()
            time.sleep(0.25)                # let the port really close
            try:
                self.link.connect(self._port, identify=False)
            except LinkError:
                self._beat()
                continue
            # The board has just started, so the heaters are off. Say it anyway.
            for command in ("M104 S0", "M140 S0"):
                try:
                    self.link.ask(command, timeout=1.0)
                except LinkError:
                    break                   # hood up: no reply, but still restarted
            else:
                self._identify(timeout=1.0)
            self._heard_at = self.clock()
            return True
        return False

    # ---- the watchdog ----------------------------------------------------
    def _watch(self):
        while not self._quit.wait(self.poll):
            if not threading.main_thread().is_alive():
                # The app has ended without close(). Printrun's threads keep the
                # program running, so nothing else would turn the heat off.
                self._end("The app ended.")
                return
            self._beat()
            if self._still_heating:
                # Nothing more we can do: power switch. Keep showing how hot it is.
                # Once the printer has gone, go back to trying to reach it, so that
                # switching it on again puts things right.
                self._still_heating = self._report_temperatures()
                continue
            if self.danger:
                self.stop("Still trying to turn the heaters off.")
                continue
            stops = self._stops
            if self._stopping.locked():
                continue
            self._keep_mac_awake(self._maybe_hot)
            if self.gate.unknown == NOT_CHECKED:    # the hood was up, for instance
                self._identify(timeout=2.0, patience=0.0)
            if self._maybe_hot and not self.gate.state.heating:
                self._confirm_off()
            problem = self._problem(self.gate.state.heating or self._maybe_hot)
            if not problem or stops != self._stops:
                continue                # fine, or somebody else is stopping it
            if self.gate.stopped and not self._maybe_hot:
                # Already confirmed off, yet getting hotter: a fault in the
                # printer itself that no command can fix.
                self._still_heating = True
            self.stop(problem)

    def _identify(self, **options):
        """Until this works, the gate refuses all heat and movement."""
        try:
            self.link.identify(**options)
        except (LinkError, Refused):
            return                          # the watchdog asks again
        self.on_event("identified", self.gate.unknown)

    def _report_temperatures(self):
        """Only to show and log them. False if the printer has gone."""
        try:
            self.on_event("temperatures", self.link.temperatures(timeout=2.0, patience=0.0))
        except LinkError:
            return self.link.state != DISCONNECTED
        return True

    def _confirm_off(self):
        """Both heaters are set to off: have the printer confirm it.

        Until it does, _maybe_hot stays True and the next check tries again.
        """
        # Holding the link's turn keeps new heating from being sent in between,
        # which this would cancel. Wait for a print to end: its own lines are
        # answered one by one, and it takes "off" from here as a reason to end.
        turn = self.link._turn
        if not turn.acquire(blocking=False):
            return
        try:
            requests = self._heat_requests
            if self.gate.state.heating or self.link.printing:
                return
            for command in ("M104 S0", "M140 S0"):
                try:
                    self.link.ask(command, timeout=2.0)
                except PrinterFault:
                    pass                    # an error reply still means it was obeyed
            with self._guard_lock:
                if requests == self._heat_requests:
                    self._maybe_hot = False
        except (LinkError, Refused):
            pass
        finally:
            turn.release()

    def _problem(self, heating):
        now = self.clock()
        if self.link.restarts != self._restarts_seen:
            self._restarts_seen = self.link.restarts
            self.gate.stopped = True
            self._maybe_hot = False
            self.on_event("restarted", "The printer restarted by itself. Heaters are off.")
            return None
        try:
            temps = self.link.temperatures(timeout=2.0, patience=0.0)
        except LinkError:
            if not heating:
                return None
            if self.link.state == DISCONNECTED:
                return "Lost the connection to the printer."
            allowed = self._rules["silence_seconds"]
            if now > max(self._heard_at + allowed, self._busy_until):
                return "The printer has stopped answering while hot. Is the hood down?"
            return None
        now = self._heard_at = self.clock()
        self.on_event("temperatures", temps)
        state = self.gate.state
        jam = self.gate.limits.jam if self.gate.jam else None
        # A sensor fault only matters, and only stops things, with heat on.
        for watch, reading, target in ((self._watches[0], temps.nozzle, state.nozzle_target),
                                       (self._watches[1], temps.bed, state.bed_target)):
            if reading is None:
                continue
            problem = watch.check(now, reading, target, state.fan, jam)
            if problem and (heating or reading >= 5):
                return problem
        if heating:
            until = self._trial_until
            if until is not None and now > until:
                return "The heat was on for too long during the Stop test."
            if jam and now > self._jam_until:
                return f"The {jam['minutes']} minutes for one try at clearing the jam are over."
            guard = self._guard
            if guard is None or guard.poll() is not None:
                return "The crash guard stopped running."
            idle = time.monotonic() - self.link.last_command_at
            if idle > self._rules["unused_minutes"] * 60:
                return "Heat was left on with nothing happening."
        return None

    # ---- the crash guard -------------------------------------------------
    @staticmethod
    def _claim_port(port, patience=2.0):
        """Lock the port against other copies of the app and their guards.

        Our guard inherits the lock, so it lasts until both of us are done
        with it, crashes included. None if somebody else has it.
        """
        name = f"vector3-{os.getuid()}{str(port).replace('/', '_')}.lock"
        held = os.open(computer.LOCKS / name, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        end = time.monotonic() + patience   # a guard told "bye" needs a moment to go
        while True:
            try:
                computer.lock(held)
            except BlockingIOError:
                if time.monotonic() > end:
                    os.close(held)
                    return None
                time.sleep(0.05)
            else:
                return held

    def _take_port_back(self):
        """After a failed close: False while the guard has not let go of the port.

        If the guard turned the heaters off meanwhile, _maybe_hot becomes False.
        """
        with self._guard_lock:
            if not self._maybe_hot or self._guard is None:
                return True
            # Numbered, so that a late answer to an earlier request cannot count.
            self._requests += 1
            request = f"mine {self._requests}"
            self._tell_guard(request)
            if self._guard_answers(request):
                return True
            try:
                code = self._guard.wait(0.5)
            except subprocess.TimeoutExpired:
                self._tell_guard("yours")   # in case it hears the request late
                return False
            self._forget_guard()
            if code == 0:
                self.danger = self._maybe_hot = False
            return True

    def _guard_answers(self, request, patience=5.0):
        """Call with _guard_lock held. Its longest deaf spell is under two seconds."""
        heard, end = b"", time.monotonic() + patience
        while request.encode() not in heard.split(b"\n")[:-1]:
            left = end - time.monotonic()
            if left <= 0 or not select.select([self._guard.stdout], [], [], left)[0]:
                return False
            data = os.read(self._guard.stdout.fileno(), 4096)
            if not data:
                return False                # it has finished
            heard += data
        return True

    def _start_guard(self):
        """Call with _guard_lock held and the port claimed. True if it started."""
        self._forget_guard()
        try:
            self._guard = subprocess.Popen(
                [sys.executable, str(GUARD), self._port, str(os.getpid()), *self.guard_args],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                start_new_session=True, pass_fds=(self._port_lock,))
        except OSError:
            return False
        return True

    def _forget_guard(self):
        if self._guard:
            for pipe in (self._guard.stdin, self._guard.stdout):
                try:
                    pipe.close()
                except OSError:
                    pass                    # it had already gone
        self._guard = None

    def _tell_guard(self, word):
        """Call with _guard_lock held. True if the guard is there to hear it."""
        try:
            self._guard.stdin.write(word + "\n")
            self._guard.stdin.flush()
            return self._guard.poll() is None
        except (OSError, ValueError, AttributeError):
            return False

    def _beat(self):
        """True if the guard heard. A missing guard is replaced at once if the
        heaters may be beyond our control, or if we are only just connecting."""
        word = "hot" if self._maybe_hot else "cold"
        with self._guard_lock:
            return self._tell_guard(word) or (
                (self.danger or self._guard is None)
                and self._start_guard() and self._tell_guard(word))

    def _before_heating(self):
        """The guard must know about heat BEFORE the printer does."""
        if self._thread is None or not self._thread.is_alive() or self._quit.is_set():
            raise Refused("The heater watchdog is not running.")
        until = self._trial_until
        if until is None:
            why_not = proof.why_not_heat(self._port, self.gate.limits)
            if why_not:
                raise Refused(why_not)
        elif self.clock() > until:
            raise Refused("The time for heating in the Stop test is over.")
        if self.gate.jam and self.clock() > self._jam_until:
            raise Refused("The time for this try at clearing the jam is over.")
        with self._guard_lock:
            if not self._tell_guard("hot"):
                raise Refused("The crash guard is not running, so heating is not allowed.")
            if not self._maybe_hot:
                self._heard_at = self.clock()   # silence only counts from now
            self._maybe_hot = True
            self._heat_requests += 1

    def _keep_mac_awake(self, wanted):
        if wanted and self._awake is None and computer.MAC:
            self._awake = subprocess.Popen([*computer.STAY_AWAKE, str(os.getpid())])
        elif not wanted and self._awake is not None:
            self._awake.terminate()
            self._awake.wait()
            self._awake = None
