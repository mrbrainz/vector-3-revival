"""The only part of the app that talks to the printer.

Wraps Printrun's printcore. printcore opens the port and does the reading and
writing; this adds what the Vector 3 needs on top:

- Waits for the board to restart after connecting, which takes 11-15 s. Sends
  nothing until then: that would hold the board up.
- Then asks what it is (M115). Until it has answered like a known Vector 3, the
  safety gate lets nothing heat or move.
- Sends one command at a time and waits for its reply. Left alone, printcore
  sends everything at once when it is not printing.
- If a reply never comes (usually the hood is up), sends nothing more until it
  does. Commands sent with the hood up are all run when it closes.
- Understands the printer's error replies, which hide the final "ok".
- Sends print files with line numbers and checksums, and repeats any line the
  printer says arrived damaged. It does not use printcore's own print mode,
  which hangs on those error replies and loses the first line if the
  line-number reset is damaged.

Every command, print files included, also passes the safety gate (gate.py) at
the last step before the port.

Use it through safety.Supervisor, which adds Stop and the heater watchdog. On
its own, the link refuses to turn any heater on.
"""
import datetime as dt
import pathlib
import re
import threading
import time
from dataclasses import dataclass, field

from printrun.printcore import printcore

from .gate import Gate, Refused

BAUD = 115200
DISCONNECTED = "disconnected"
STARTING = "starting"
READY = "ready"
NOT_ANSWERING = "not answering"

# One plain command. Comments and colons are refused because the published
# firmware misreads them: a colon ends a command, and after a line that is only a
# comment it ignores everything until it is reset.
COMMAND = re.compile(r"[GMT]\d[^\r\n;:]*")
RESEND = re.compile(r"Resend:\s*(\d+)")
NO_NUMBER = "No Line Number"    # damage hid the line number; no "ok" follows this one
MOST_TRIES = 10         # times to send a line that keeps arriving damaged
HEAT_OFF = ("M104 S0", "M140 S0")
TEMPS = re.compile(r"T:\s*(-?\d+).*?B:\s*(-?\d+)")


class LinkError(Exception):
    """Base for everything that can go wrong here."""


class Busy(LinkError):
    """Another command is still being answered."""


class CannotConnect(LinkError):
    """The port would not open, or the printer never started."""


class NotConnected(LinkError):
    """There is no working connection."""


class ConnectionLost(NotConnected):
    """The cable was pulled, or the port closed, in the middle of something."""


class NotAnswering(LinkError):
    """No reply in time. The command may still run later."""


class PrinterRestarted(LinkError):
    """The board reset itself: heaters are off and its position is unknown."""


class PrintEnded(LinkError):
    """The print was ended from outside, by Stop or a new connection."""


class PrinterFault(LinkError):
    """The printer replied with an error code."""

    def __init__(self, code, text, lines):
        super().__init__(f"EC:{code} {text}".strip())
        self.code, self.text, self.lines = code, text, lines


class _GatedCore(printcore):
    """printcore, with the safety gate at the one place everything is sent from."""

    def __init__(self, gate, vet, refused):
        self._gate, self._vet, self._refused = gate, vet, refused
        super().__init__()

    def _send(self, command, lineno=0, calcchecksum=False):
        # A line being sent again was checked, and counted, the first time.
        again = not calcchecksum and lineno in self.sentlines and command == self.sentlines[lineno]
        if not again:
            try:
                self._vet(command)
                self._gate.sending(command)
            except Refused as reason:
                self._refused(command, reason)
                if calcchecksum:            # part of a print: stop the print here
                    self.printing = False
                return
        super()._send(command, lineno, calcchecksum)

    def _listen_until_online(self):
        """Wait for `start` in silence.

        printcore would send M105 every 4 s. Anything sent while the board is
        starting holds it up. On one printer that made it 11 to over 25 s, against a
        steady 11 to 15 s.
        """
        while not self.online and self._listen_can_continue():
            line = self._readline()
            if line is None:                # unreadable, or the port has gone
                time.sleep(0.05)
            elif line.startswith(tuple(self.greetings)):
                self.online = True


@dataclass
class Temperatures:
    nozzle: int
    bed: int | None     # None while the printer's bed reading cannot be trusted


@dataclass
class _Request:
    command: str
    lines: list = field(default_factory=list)
    numbered: bool = False
    done: bool = False
    failure: Exception | None = None


class PrinterLink:
    """Blocking and safe to use from several threads: calls take turns.

    on_state(state) and on_line(direction, text) are called from background
    threads. They must return quickly and must not call back into the link.
    """

    def __init__(self, log_dir="logs", start_timeout=25.0, quiet=0.5,
                 on_state=None, on_line=None, gate=None):
        self.gate = gate or Gate()
        # Called before any heater is turned on. Must raise Refused unless a
        # watchdog is running.
        self.before_heating = None
        self.restarts = 0           # times the board restarted by itself
        self.openings = 0           # times the port was opened, which restarts it too
        self.last_command_at = time.monotonic()     # temperature checks not counted
        self.log_dir = pathlib.Path(log_dir)
        self.start_timeout = start_timeout
        self.quiet = quiet              # seconds of silence that end the banner
        self.banner_wait = 4.0          # for its last line, 2.1 s after `start` [seen]
        self.on_state = on_state or (lambda state: None)
        self.on_line = on_line or (lambda direction, text: None)
        self.state = DISCONNECTED
        self._core = None
        self._log = None
        self._log_lock = threading.Lock()
        self._turn = threading.RLock()          # one caller at a time
        self._news = threading.Condition()      # guards everything below
        self._request = None
        self._started = False
        self._started_at = 0.0
        self._banner_over = False
        self._height = ""           # the last line of the banner: "PrinterHeight: ..."
        self._lost = None
        self._last_line_at = 0.0
        self._temp_reads = 0
        self._printing = False      # between begin_print and end_print
        self._number = 0            # of the next print line
        self._print_reading = None  # the newest one, until the watchdog takes it

    # ---- connecting ------------------------------------------------------
    def connect(self, port, identify=True):
        """Open the port and wait until the printer is ready for commands.

        Then ask what it is, unless identify is False because something is more
        urgent. If there is no answer, it connects but the gate stays shut: call
        identify() until it has one.
        """
        with self._turn:
            if self._core is not None:
                raise CannotConnect("Already connected.")
            self._printing = False
            self._open_log()
            with self._news:
                self._request, self._lost = None, None
                self._started, self._temp_reads = False, 0
                self._banner_over, self._height = False, ""
            self.gate.reset()
            self.gate.distrust()
            core = _GatedCore(self.gate, self._vet, self._was_refused)
            core.recvcb = self._received
            core.sendcb = lambda command, _: self._record("sent", command)
            core.errorcb = self._core_error
            self._core = core
            self.openings += 1
            self._set_state(STARTING)
            core.connect(port, BAUD)
            if core.printer is None:
                self.disconnect()
                raise CannotConnect(f"Could not open {port}. Is the USB cable plugged in?")
            try:
                self._wait_for_start()
                if identify:
                    try:
                        self.identify()
                    except (NotAnswering, PrinterRestarted):
                        pass                # usually the hood is up
            except LinkError:
                self.disconnect()
                raise
            with self._news:
                if self.state == STARTING:
                    self._set_state(READY)

    def identify(self, timeout=3.0, patience=None):
        """Ask the printer what it is and let the gate decide: see gate.unknown."""
        # Keeps the turn until the gate knows, so that the answer cannot be taken for
        # that of something connected just afterwards.
        if not self._turn.acquire(timeout=-1 if patience is None else patience):
            raise Busy("The printer is still busy with another command.")
        try:
            try:
                reply = self.ask("M115", timeout)
            except PrinterFault as fault:   # added to the reply, such as for a loose sensor
                reply = fault.lines
            self.gate.meet(self._height, reply)
        finally:
            self._turn.release()

    def _wait_for_start(self):
        deadline = time.monotonic() + self.start_timeout
        with self._news:
            while True:
                now = time.monotonic()
                if self._lost:
                    raise CannotConnect(self._lost)
                # It looks for an SD card between `start` and the last line, and
                # answers nothing meanwhile: a command sent then looks lost.
                if (self._started and now - self._last_line_at >= self.quiet
                        and (self._banner_over or now - self._started_at >= self.banner_wait)):
                    return
                if now >= deadline and not self._started:
                    raise CannotConnect("The printer did not start up. Is it switched on?")
                self._news.wait(0.05)

    def disconnect(self):
        """Close the port at once, even if another thread is waiting for a reply.

        Does not turn heaters off: Supervisor does that first.
        """
        with self._news:
            self._lost = self._lost or "Disconnected."
            self._fail(ConnectionLost(self._lost))
        with self._turn:
            self._printing = False
            core, self._core = self._core, None
            if core is not None:
                core.disconnect()
            self._set_state(DISCONNECTED)
            with self._log_lock:
                if self._log:
                    self._log.close()
                    self._log = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.disconnect()

    # ---- commands --------------------------------------------------------
    def _vet(self, command):
        """Raise Refused if the command may not be sent right now."""
        self.gate.check(command)
        if command.startswith(("M104", "M109", "M140", "M190")) and not command.endswith(" S0"):
            if self.before_heating is None:
                raise Refused("No heater watchdog is running.")
            self.before_heating()
        if command != "M105":
            self.last_command_at = time.monotonic()

    def ask(self, command, timeout=10.0, patience=None):
        """Send one command and return the lines of its reply.

        G0 and G1 are confirmed before the move happens, so a reply to those
        does not mean the printer has finished moving.

        Raises Refused if the safety gate does not allow the command, and Busy
        if another command is still running after `patience` seconds (None =
        wait as long as it takes).
        """
        command = self._plain(command)
        if not self._turn.acquire(timeout=-1 if patience is None else patience):
            raise Busy("The printer is still busy with another command.")
        try:
            if self._printing:
                if not self.gate.stopped and command not in HEAT_OFF:
                    raise Busy("The printer is busy with a print.")
                # Somebody else is turning the heat off, so the print is over for
                # good, even if "carry on" comes before it has noticed.
                self._printing = False
            return self._ask(command, timeout)
        finally:
            self._turn.release()

    @staticmethod
    def _plain(command):
        command = command.strip()
        if not COMMAND.fullmatch(command) or not command.isascii():
            raise ValueError(f"Not a single plain command: {command!r}")
        return command

    def _ask(self, command, timeout):
        with self._news:
            self._check_free()
            self._vet(command)                  # raises Refused
            request = self._request = _Request(command)
            self._core.send_now(command)
            return self._reply(request, timeout)

    def _check_free(self):
        """Call with self._news held. Raises unless a command can be sent now."""
        if self._lost:
            raise ConnectionLost(self._lost)
        if self._core is None or self.state == DISCONNECTED:
            raise NotConnected("Not connected to the printer.")
        if self._request is not None:
            raise NotAnswering(
                f"Still waiting for a reply to {self._request.command}. Is the hood fully down?")

    def _reply(self, request, timeout):
        """Call with self._news held. Waits for the reply and returns its lines."""
        deadline = time.monotonic() + timeout
        while not request.done and request.failure is None:
            left = deadline - time.monotonic()
            if left <= 0:
                # Keep the request: its late reply is what clears it.
                self._set_state(NOT_ANSWERING)
                raise NotAnswering(f"No reply to {request.command}. Is the hood fully down?")
            self._news.wait(left)
        if request.failure is not None:
            raise request.failure
        try:
            self._raise_fault(request.lines)
        except PrinterFault:
            self.gate.forget_position()     # a fault cuts the motors
            raise
        return request.lines

    @staticmethod
    def _raise_fault(lines):
        for at, line in enumerate(lines):
            found = re.match(r"EC:(\d+)", line)
            if found:
                text = lines[at + 1] if at + 1 < len(lines) else ""
                raise PrinterFault(int(found.group(1)),
                                   text.removesuffix("ok").strip(" ,"), lines)

    def temperatures(self, timeout=3.0, patience=None):
        if self._printing:
            # The print asks for them itself, between lines. Each reading is
            # handed out once, so a print that gets stuck looks like silence.
            reading, self._print_reading = self._print_reading, None
            if reading is None:
                raise Busy("No new temperatures from the print yet.")
            return reading
        return self._understand(self.ask("M105", timeout, patience))

    @property
    def settling(self):
        """Just restarted: either sensor may read about 2 C for a few seconds."""
        return self._temp_reads <= 5

    def _understand(self, lines):
        found = TEMPS.search(" ".join(lines))
        if not found:
            raise LinkError(f"Could not understand the temperatures: {lines}")
        self._temp_reads += 1
        # The first two bed readings after a restart were always wrong on one printer,
        # often a third too.
        bed = int(found.group(2))
        if self._temp_reads <= 2 or bed < 5 and self.settling and not self.gate.state.heating:
            bed = None
        return Temperatures(int(found.group(1)), bed)

    # ---- printing ---------------------------------------------------------
    # One numbered line at a time, each waiting for its reply, all from the one
    # thread that called begin_print. Until end_print, other callers can only
    # turn the heat off, which also ends the print.
    def begin_print(self):
        with self._turn:
            if self._printing:
                raise Busy("The printer is busy with a print.")
            self._numbered(-1, "M110 N-1", 10.0)    # start counting lines from 0
            self._number, self._print_reading = 0, None
            self._printing = True

    def print_line(self, command, timeout=10.0):
        """Send one command as part of the print. Returns the lines of its reply."""
        command = self._plain(command)
        with self._turn:
            if not self._printing:
                raise PrintEnded("The print was ended.")
            lines = self._numbered(self._number, command, timeout)
            self._number += 1
            return lines

    def print_temperatures(self, timeout=10.0):
        """Ask for the temperatures during a print, and pass them to the watchdog."""
        reading = self._print_reading = self._understand(self.print_line("M105", timeout))
        return reading

    @property
    def printing(self):
        """A print is going on, sent from here or by printcore itself."""
        core = self._core
        return self._printing or bool(core and (core.printing or core.paused))

    def end_print(self):
        self._printing = False

    def _numbered(self, number, command, timeout):
        for attempt in range(MOST_TRIES):
            if attempt and self.gate.stopped:   # the gate does not look at repeats
                raise PrintEnded("The print was ended.")
            with self._news:
                self._check_free()
                request = self._request = _Request(command, numbered=True)
            core = self._core
            if attempt and number in core.sentlines:    # the gate has counted it already
                core._send(core.sentlines[number], number, False)
            else:
                core._send(command, number, True)       # may refuse: see _was_refused
            with self._news:
                lines = self._reply(request, timeout)
            text = " ".join(lines)
            wanted = RESEND.search(text)
            if not wanted and NO_NUMBER not in text:
                core.sentlines.clear()          # printcore would keep every line
                core.sent.clear()
                return lines
            if wanted and number >= 0 and int(wanted[1]) != number:
                raise LinkError("The printer has lost count of the lines in the print.")
        raise LinkError("Commands keep arriving damaged. Check the USB cable.")

    # ---- called by printcore's threads -----------------------------------
    def _received(self, raw):
        line = raw.strip()
        self._record("received", line)
        with self._news:
            self._last_line_at = time.monotonic()
            if line.startswith("PrinterHeight"):
                self._height = line
            if line == "start":
                restarted = self._started
                self._started, self._started_at = True, self._last_line_at
                if restarted:
                    self.restarts += 1
                    self._temp_reads = 0
                    self._printing = False
                    self.gate.reset()
                    self._fail(PrinterRestarted("The printer restarted by itself."))
                    self._request = None
                    self._set_state(READY)
            elif line.startswith("PrinterHeight") and self._request is None:
                self._banner_over = True
            elif self._request is not None:
                request = self._request
                request.lines.append(line)
                after_error = len(request.lines) > 1 and request.lines[-2].startswith("EC:")
                if (line.startswith("ok") or (after_error and line.endswith("ok"))
                        or (request.numbered and NO_NUMBER in line)):
                    request.done = True
                    self._request = None
                    if self.state == NOT_ANSWERING:
                        self._set_state(READY)
            self._news.notify_all()

    def _core_error(self, message):
        message = str(message).strip()
        self._record("problem", message)
        if message.startswith(("Can't read", "Can't write")):
            with self._news:
                self._lost = "Lost the connection to the printer. Check the USB cable."
                self._fail(ConnectionLost(self._lost))
                self._request = None
                self._set_state(DISCONNECTED)

    def _was_refused(self, command, reason):
        """printcore tried to send something the gate does not allow."""
        self._record("refused", f"{command}  ({reason})")
        with self._news:
            if self._request is not None and self._request.command == command:
                self._fail(reason)
                self._request = None

    def _fail(self, failure):
        """Call with self._news held."""
        if self._request is not None:
            self._request.failure = failure
        self._news.notify_all()

    # ---- log and notifications -------------------------------------------
    def _set_state(self, state):
        if state != self.state:
            self.state = state
            self._record("state", state)
            self.on_state(state)

    def _open_log(self):
        self.log_dir.mkdir(parents=True, exist_ok=True)
        path = self.log_dir / f"link_{dt.datetime.now():%Y%m%d_%H%M%S_%f}.log"
        with self._log_lock:
            self._log = open(path, "w", encoding="utf-8")
        self.log_path = path

    def _record(self, direction, text):
        with self._log_lock:
            if self._log:
                self._log.write(f"{dt.datetime.now():%H:%M:%S.%f} {direction:8} {text}\n")
                self._log.flush()
        self.on_line(direction, text)
