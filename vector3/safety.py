"""Stop, and the heater watchdog.

Supervisor is what the app uses to work with the printer. It owns the link and:

- checks the temperatures about once a second and stops on any sign of trouble
- gives one stop() that works whatever the printer is doing
- runs a separate guard program (guard.py) that turns the heaters off if this
  app crashes or freezes

How stop() works. While the printer homes or waits for heat it reads nothing,
so "heater off" would sit in a queue. If it does not confirm within about two
seconds, the USB port is closed and opened again. That restarts the board,
which turns both heaters off.

None of this replaces the printer's power switch. If stop() cannot confirm,
it says so.
"""
import os
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from .gate import Gate, Refused
from .link import DISCONNECTED, Busy, LinkError, PrinterFault, PrinterLink

GUARD = Path(__file__).with_name("guard.py")
POWER_SWITCH = "SWITCH THE PRINTER OFF AT ITS POWER SWITCH NOW."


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


class HeaterWatch:
    """Judges one heater from its readings. No clock or printer of its own."""

    def __init__(self, name, over, idle, rise, fall, fall_seconds):
        self.name, self.over, self.idle = name, over, idle
        (self.step, self.window), self.fall, self.fall_seconds = rise, fall, fall_seconds
        self.target = None
        self.missing = 0

    def check(self, now, reading, target):
        """A description of the problem, or None."""
        if target != self.target:
            self.target = target
            self.lowest = self.best = reading
            self.best_at, self.low_since, self.reached = now, None, False
        if reading < 5:
            self.missing += 1
            if self.missing < 2:
                return None
            return f"The {self.name} sensor is not reading. Is it unplugged?"
        self.missing = 0
        # After turning down, the reading only has to fall, not be there already.
        self.lowest = min(self.lowest, reading)
        if reading > max(target, self.lowest, self.idle) + self.over:
            return f"The {self.name} is too hot: {reading} C when set to {target:g} C."
        if target <= 0:
            return None
        if not self.reached:
            if reading >= target - 3:
                self.reached = True
            elif reading >= self.best + self.step:
                self.best, self.best_at = reading, now
            elif now - self.best_at > self.window:
                return f"The {self.name} is not heating up properly ({reading} C)."
        elif reading >= target - self.fall:
            self.low_since = None
        elif self.low_since is None:
            self.low_since = now
        elif now - self.low_since > self.fall_seconds:
            return f"The {self.name} has cooled to {reading} C when set to {target:g} C."
        return None


class Supervisor:
    """Connects, watches and stops.

    on_event(kind, detail) is called from background threads:
      "temperatures", Temperatures     every good reading
      "stopping", reason               Stop has begun
      "stopped", Stopped               Stop has finished
      "restarted", text                the printer restarted by itself
    `clock`, `poll` and `guard_args` exist so tests can run fast.
    """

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
        self._still_heating = False     # it heats even though it is set to off
        self._stops = 0
        self._restarts_seen = 0
        limits = self.gate.limits
        self._rules = limits.watchdog
        self._watches = [
            HeaterWatch(name, limits.cutoff[f"{name}_over"], limits.cutoff[f"{name}_idle"],
                        self._rules[f"{name}_rise"], self._rules[f"{name}_fall"],
                        self._rules["fall_seconds"]) for name in ("nozzle", "bed")]
        self._stopping = threading.Lock()
        self._guard = None
        self._guard_lock = threading.Lock()
        self._awake = None
        self._quit = threading.Event()
        self._thread = None
        self._heard_at = self._busy_until = 0.0

    # ---- starting and finishing ------------------------------------------
    def connect(self):
        self.gate.stopped = False
        self.link.connect(self.port)
        self._heard_at = self.clock()
        self.danger = self._maybe_hot = self._still_heating = False
        self._restarts_seen = self.link.restarts
        self._start_guard()
        self.link.before_heating = self._before_heating
        self._quit.clear()
        self._thread = threading.Thread(target=self._watch, name="watchdog", daemon=True)
        self._thread.start()

    def close(self):
        """Heaters off, then disconnect. Returns a Stopped."""
        self._quit.set()
        if self._thread and self._thread is not threading.current_thread():
            self._thread.join()
        return self._finish(self.stop("Closing."))

    def _finish(self, result):
        self.link.before_heating = None
        self.link.disconnect()
        with self._guard_lock:
            if self._guard:
                # Without "bye" the guard takes over and keeps trying.
                self._tell_guard("bye" if result.heaters_off else "hot")
                try:
                    self._guard.stdin.close()
                except OSError:
                    pass                    # the guard had already gone
                self._guard = None
        self._keep_mac_awake(False)
        return result

    # ---- stop ------------------------------------------------------------
    def stop(self, reason="Stopped by you."):
        """Heaters and motors off, whatever is going on. Safe from any thread.

        Afterwards only heat-off commands are allowed until carry_on().
        """
        self.gate.stopped = True            # first: blocks every other sender
        with self._stopping:
            self._stops += 1
            self.on_event("stopping", reason)
            if self._ask_off():
                how = "asked"
            elif self._restart_board():
                how = "restarted"
            else:
                how = "failed" if self._maybe_hot else "never on"
            if self._still_heating:
                how = "failed"
            result = Stopped(reason, how != "failed", how)
            self.danger = self._maybe_hot = not result.heaters_off
            self.last_stop = result
            self.on_event("stopped", result)
            return result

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
                self.link.connect(self.port)
            except LinkError:
                self._beat()
                continue
            # The board has just started, so the heaters are off. Say it anyway.
            for command in ("M104 S0", "M140 S0"):
                try:
                    self.link.ask(command, timeout=1.0)
                except LinkError:
                    break                   # hood up: no reply, but still restarted
            self._heard_at = self.clock()
            return True
        return False

    # ---- the watchdog ----------------------------------------------------
    def _watch(self):
        while not self._quit.wait(self.poll):
            if not threading.main_thread().is_alive():
                # The app has ended without close(). Printrun's threads keep the
                # program running, so nothing else would turn the heat off.
                self._finish(self.stop("The app ended."))
                return
            self._beat()
            if self._still_heating:
                continue                # nothing more we can do: power switch
            if self.danger:
                self.stop("Still trying to turn the heaters off.")
                continue
            if self._stopping.locked():
                continue
            self._keep_mac_awake(self._maybe_hot)
            stops = self._stops
            problem = self._problem(self.gate.state.heating)
            if not problem or stops != self._stops:
                continue                # fine, or somebody else is stopping it
            if self.gate.stopped:
                # Already confirmed off, yet getting hotter: a fault in the
                # printer itself that no command can fix.
                self._still_heating = True
            self.stop(problem)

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
        # A sensor fault only matters, and only stops things, with heat on.
        for watch, reading, target in ((self._watches[0], temps.nozzle, state.nozzle_target),
                                       (self._watches[1], temps.bed, state.bed_target)):
            if reading is None:
                continue
            problem = watch.check(now, reading, target)
            if problem and (heating or reading >= 5):
                return problem
        if heating:
            if self._guard is None or self._guard.poll() is not None:
                return "The crash guard stopped running."
            idle = time.monotonic() - self.link.last_command_at
            if idle > self._rules["unused_minutes"] * 60:
                return "Heat was left on with nothing happening."
        return None

    # ---- the crash guard -------------------------------------------------
    def _start_guard(self):
        with self._guard_lock:
            if self._guard and self._guard.poll() is None:
                return
            self._guard = subprocess.Popen(
                [sys.executable, str(GUARD), self.port, str(os.getpid()), *self.guard_args],
                stdin=subprocess.PIPE, text=True, start_new_session=True)

    def _tell_guard(self, word):
        """Call with _guard_lock held. True if the guard is there to hear it."""
        try:
            self._guard.stdin.write(word + "\n")
            self._guard.stdin.flush()
            return self._guard.poll() is None
        except (OSError, ValueError, AttributeError):
            return False

    def _beat(self):
        with self._guard_lock:
            self._tell_guard("hot" if self._maybe_hot else "cold")

    def _before_heating(self):
        """The guard must know about heat BEFORE the printer does."""
        if self._thread is None or not self._thread.is_alive() or self._quit.is_set():
            raise Refused("The heater watchdog is not running.")
        with self._guard_lock:
            if not self._tell_guard("hot"):
                raise Refused("The crash guard is not running, so heating is not allowed.")
            if not self._maybe_hot:
                self._heard_at = self.clock()   # silence only counts from now
            self._maybe_hot = True

    def _keep_mac_awake(self, wanted):
        if wanted and self._awake is None and sys.platform == "darwin":
            self._awake = subprocess.Popen(["caffeinate", "-ims", "-w", str(os.getpid())])
        elif not wanted and self._awake is not None:
            self._awake.terminate()
            self._awake.wait()
            self._awake = None
