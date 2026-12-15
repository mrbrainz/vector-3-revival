"""TEMPORARY: stands in for safety.Supervisor until B05 is merged. Then delete it.

Same interface, far less protection: no watchdog and no crash guard, and
stop() cannot cut in while the printer is busy. Pretend printer only.
"""
import threading
from dataclasses import dataclass

from .gate import Refused
from .link import DISCONNECTED, LinkError


@dataclass(frozen=True)
class Stopped:
    reason: str
    heaters_off: bool

    @property
    def message(self):
        if self.heaters_off:
            return f"{self.reason} Heaters are off. The nozzle and bed stay hot for a while."
        return (f"{self.reason} Could not confirm the heaters are off. "
                "SWITCH THE PRINTER OFF AT ITS POWER SWITCH NOW.")


class Supervisor:
    def __init__(self, port, link, on_event, poll=1.0, guard_args=()):
        self.port, self.link, self.gate = port, link, link.gate
        self.on_event, self.poll = on_event, poll
        self.danger, self.last_stop = False, None
        self._stopping = threading.Lock()
        self._quit = threading.Event()
        self._thread = None

    def connect(self):
        self.link.connect(self.port)
        self.danger = False
        self._quit.clear()
        self._thread = threading.Thread(target=self._watch, daemon=True)
        self._thread.start()

    def close(self):
        self._quit.set()
        if self._thread:
            self._thread.join()
        result = self.stop("Closing.")
        self.link.disconnect()
        return result

    def stop(self, reason="Stopped by you."):
        with self._stopping:
            self.on_event("stopping", reason)
            hot = self._hot()
            try:
                if self.link.state == DISCONNECTED:
                    self.link.disconnect()              # tidy up after a pulled cable
                    self.link.connect(self.port)        # restarts the board
                self.link.ask("M104 S0", timeout=1.0)
                self.link.ask("M140 S0", timeout=1.0)
                hot = False
            except LinkError:
                pass
            self.danger = hot
            self.last_stop = Stopped(reason, not hot)
            self.on_event("stopped", self.last_stop)
            return self.last_stop

    def carry_on(self):
        if self.danger:
            raise Refused("The heaters may still be on.")

    def expect_busy(self, seconds):
        pass

    def _hot(self):
        state = self.gate.state
        return self.danger or state.nozzle_target > 0 or state.bed_target > 0

    def _watch(self):
        while not self._quit.wait(self.poll):
            if self.danger:
                self.stop("Still trying to turn the heaters off.")
            elif self.link.state == DISCONNECTED:
                if self._hot():
                    self.stop("Lost the connection to the printer.")
            else:
                try:
                    self.on_event("temperatures", self.link.temperatures())
                except LinkError:
                    pass
