"""A pretend Vector 3, for testing without the real printer.

Each behaviour below is marked with where it comes from:
  [seen]   recorded from one real printer (its diary is printer/NOTES.md)
  [source] read in the published V3 firmware. That printer reports a
           different version string, so treat these as likely, not certain.
  [guess]  a reasonable assumption, never checked

Two layers:
  FakePrinter  the printer itself. Runs on simulated time: call advance(seconds).
  FakePort     puts a FakePrinter behind a virtual serial port, in real time
               (or faster, with speed=...).

Try it by hand:  python -m vector3.fake_printer --speed 10
"""
import argparse
import contextlib
import fcntl
import glob
import os
import pty
import re
import select
import shutil
import sys
import tempfile
import termios
import threading
import time
import tty
from collections import deque

from . import pretend

TICK = 0.05                     # seconds of simulated time per step
AMBIENT = 21.0
SD_SECONDS = 2.1                # [seen] looking for an SD card, deaf meanwhile
BOOT_SECONDS = 11.0             # [seen] 11-15 s
BYTES_PER_TICK = int(115200 / 10 * TICK)
RX_BUFFER = 128                 # [guess] usual size for this kind of board
LINE_LIMIT = 95                 # [source] MAX_CMD_SIZE - 1
COMMAND_SLOTS = 8               # [source] BUFSIZE
MAX_FEED = dict(X=3000, Y=3000, Z=350, E=10000)  # [source] mm/min
SOFT_MAX = dict(X=140, Y=140, Z=130)             # [source] checked on every move
HOMED_Z = 120.0                 # [seen] what the firmware calls the bottom
BED_BOTTOM = 134.1              # [seen] true gap between nozzle and bed there
PORT_WAITS = 0.05, 0.1, 0.2, 0.4, 0.8     # seconds before each new try at making a port
NAME_TRIES = 5                  # at asking the Mac what it called a new port
FRAME = 140.0                   # [source] X/Y travel
COLD = 170.0                    # [guess] below this PLA does not flow

OK, HOTEND_LOW, HOTEND_HIGH = 0, 1, 3
ERROR_TEXT = {HOTEND_LOW: "Hotend", HOTEND_HIGH: "Extruder High"}  # 1 [seen], 3 [source]
M115 = ("FIRMWARE_NAME:rp3d.com FIRMWARE_URL:http://rp3d.com/  PROTOCOL_VERSION:1.0 "
        "MACHINE_TYPE:rp3d EXTRUDER_COUNT:1 UUID:00000000-0000-0000-0000-000000000000")


class Heater:
    """Simple heating model, tuned to the logged heat tests."""

    def __init__(self, power, loss, lag, smooth, delay=0.0, jump=0.0):
        self.power, self.loss, self.lag, self.smooth = power, loss, lag, smooth
        self.delay = delay      # heat also takes this long from the heater to the sensor
        self.jump = jump        # [seen] the reading leaps from about 119 to 141
        self.temp, self.heat, self.arriving, self.target = AMBIENT, 0.0, 0.0, 0.0
        self.stuck_on = False   # a shorted part: full power whatever the target
        self.broken = False     # heater does nothing
        self.stuck_at = None    # sensor frozen at this reading
        self.unplugged = False  # sensor reads 0

    @property
    def reading(self):
        if self.unplugged:
            return 0
        return int(self._shown() if self.stuck_at is None else self.stuck_at)

    def _shown(self):
        if self.temp <= 119:
            return self.temp
        if self.temp <= 122:
            return self.temp + (self.temp - 119) / 3 * self.jump
        return self.temp + max(0.0, self.jump * (1 - (self.temp - 122) / 60))

    def step(self):
        out = 0.0
        if self.target > 0:
            gap = self.target - self.reading
            if self.smooth:     # nozzle: settles on the target
                hold = self.loss * (self.target - AMBIENT) / self.power
                out = min(1.0, max(0.0, hold + gap * 0.5))
            else:               # bed: simply on or off
                out = 1.0 if gap > 0 else 0.0
        if self.broken:
            out = 0.0
        if self.stuck_on:
            out = 1.0
        self.heat += (self.power * out - self.heat) * TICK / self.lag
        if self.delay:
            self.arriving += (self.heat - self.arriving) * TICK / self.delay
        else:
            self.arriving = self.heat
        self.temp += (self.arriving - self.loss * (self.temp - AMBIENT)) * TICK


class FakePrinter:
    """Feed it bytes, advance() time, read bytes back with take_output()."""

    def __init__(self):
        self.nozzle = Heater(power=2.53, loss=0.0048, lag=4.2, smooth=True, delay=6.2, jump=22)
        self.bed = Heater(power=0.29, loss=0.002, lag=12.0, smooth=False)
        self.hood_down = True
        self.silent = False             # board hung: no replies, nothing runs
        self.corrupt_next = False       # damage the next numbered line
        self.about = M115               # change these two to pretend to be something else
        self.height = "PrinterHeight: 120.00"
        # Where things really are, whatever the firmware believes.
        # Z is the true gap between nozzle and bed.
        self.actual = dict(X=40.0, Y=30.0, Z=60.0)
        # What went wrong or happened, for tests to check.
        self.executed = []              # every command the firmware ran
        self.bed_crash_mm = 0.0         # how far the bed was driven into the nozzle
        self.frame_hits = 0
        self.cold_extrudes = 0
        self.extruded_mm = 0.0
        self.jam_mm = self.dirty_mm = 0.0   # see jam_up()
        self.jam_melts = 0.0
        self.ground_mm = 0.0            # the feeder turned, and nothing moved
        self.dirty_out_mm = 0.0         # burnt plastic that came out
        self.lost_bytes = 0
        self.clock = 0.0
        self._leftover = 0.0
        self.reset()

    # ---- things that happen to the printer -------------------------------
    def reset(self):
        """What opening the USB port does. [seen] Temperatures carry on."""
        self.nozzle.target = self.bed.target = 0.0
        self.status = OK
        self.fan = 200                  # [source] FAN_INIT; nozzle fan on [seen]
        self.position = dict(X=0.0, Y=0.0, Z=0.0, E=0.0)
        self.homed = set()
        self.motors_on = False
        self.relative = self.relative_e = False
        self.feed_rate = 1500.0
        self.last_line = 0
        self._wire, self._rx, self._out = deque(), deque(), bytearray()
        self._line, self._comment = bytearray(), False
        self._queue = deque()
        self._temp_reads = 0
        self._owed = 0.0                # simulated time used but not yet passed
        self._booting = True
        self._heard = False             # something arrived while starting up
        self._listening = False
        self._program = self._firmware()

    def hood_up(self):
        self.hood_down = False

    def close_hood(self):
        self.hood_down = True

    def unplug_nozzle(self):
        self.nozzle.unplugged = True

    def plug_in_nozzle(self):
        self.nozzle.unplugged = False

    def freeze_nozzle_sensor(self):
        """Sensor stops following the heat, so the nozzle can run away."""
        self.nozzle.stuck_at = self.nozzle.reading

    def jam_up(self, mm=20.0, dirty=65.0, melts=218.0):
        """A piece is stuck, with `mm` to go. It only moves when pushed from `melts` C on, and never
        when pulled. After it, `dirty` mm come out before it is clean. [seen] on 2026-12-23: the
        8 pushes of 3 mm that freed it began at 220 C, and 24 more made it clean. Pulling, also at
        about 217 C, did not help. That less heat is never enough is a [guess]."""
        self.jam_mm, self.dirty_mm, self.jam_melts = mm, dirty, melts

    @property
    def comes_out(self):
        """What the person would see at the next push: "nothing", "dirty" or "clean"."""
        return "nothing" if self.jam_mm > 0 else "dirty" if self.dirty_mm > 0 else "clean"

    def _push(self, mm):
        """Filament pushed down through a hot nozzle."""
        if self.jam_mm > 0 and self.nozzle.temp < self.jam_melts:
            self.ground_mm += mm
            return
        stuck = min(mm, self.jam_mm)
        dirty = min(mm - stuck, self.dirty_mm)
        self.jam_mm -= stuck
        self.dirty_mm -= dirty
        self.dirty_out_mm += dirty
        self.extruded_mm += mm - stuck

    def slip_z(self, mm):
        """The sticky spot: the bed ends up `mm` lower than the firmware thinks."""
        self.actual["Z"] = min(BED_BOTTOM, self.actual["Z"] + mm)

    # ---- outside interface -----------------------------------------------
    def feed(self, data):
        self._wire.extend(data)

    def take_output(self):
        data = bytes(self._out)
        self._out.clear()
        return data

    def advance(self, seconds):
        self._leftover += seconds
        while self._leftover >= TICK - 1e-9:
            self._leftover -= TICK
            self._tick()

    @property
    def busy(self):
        return bool(self._wire or self._rx or self._queue or not self._listening)

    # ---- inside ----------------------------------------------------------
    def _tick(self):
        self.clock += TICK
        self.nozzle.step()
        self.bed.step()
        self._receive()
        if self.silent:
            return
        if not self._booting:
            self._check_nozzle_sensor()
        next(self._program)

    def _receive(self):
        for _ in range(min(BYTES_PER_TICK, len(self._wire))):
            byte = self._wire.popleft()
            if self._booting:
                self._heard = True      # anything sent before `start` is lost [seen]
                continue
            if len(self._rx) >= RX_BUFFER and self._listening and not self.silent:
                self._read_commands()
            if len(self._rx) >= RX_BUFFER:
                self.lost_bytes += 1
            else:
                self._rx.append(byte)

    def _check_nozzle_sensor(self):
        reading = self.nozzle.reading
        if reading <= 5:                # [seen] EC:1 when unplugged
            self.status = HOTEND_LOW
        elif reading >= 270:            # [source] MAXTEMP
            self.status = HOTEND_HIGH
        else:
            return
        self.nozzle.target = 0.0        # [source]
        self.motors_on = False

    def _say(self, text):
        self._out += text.encode("ascii") + b"\r\n"

    def _clear_to_send(self):
        if self.status != OK:
            # [seen] The "ok" is glued to the error text, so a reader looking
            # for a line that starts with "ok" never finds one.
            self._say(f"EC:{self.status}")
            self._say(f", {ERROR_TEXT[self.status]}ok")
        else:
            self._say("ok")

    def _pass_time(self, seconds):
        """Firmware is busy and not reading new commands."""
        self._owed += seconds
        self._listening = False
        while self._owed >= TICK:
            self._owed -= TICK
            yield

    def _firmware(self):
        # [seen] Commands sent during the wait hold it up, sometimes for over 25 s.
        # How it decides is not known, so this is the worst case: it starts again.
        self._heard = True
        while self._heard:
            self._heard = False
            waited = 0.0
            while waited < BOOT_SECONDS and not self._heard:
                yield
                waited += TICK
        self._booting = False
        self._say("start")
        yield from self._pass_time(SD_SECONDS)
        self._say("SD init fail")
        self._say(self.height)
        while True:
            # [seen] Hood up: ignored until it closes, then the lot is run.
            self._listening = self.hood_down and len(self._queue) < 3
            if self._listening:
                self._read_commands()
            if self._queue:
                command = self._queue.popleft()
                self.executed.append(command)
                yield from self._run(command)
                yield from self._pass_time(0.002)
            else:
                yield

    def _read_commands(self):
        """[source] get_command(), quirks included."""
        while self._rx and len(self._queue) < COMMAND_SLOTS:
            char = chr(self._rx.popleft())
            if char not in "\r\n:" and len(self._line) < LINE_LIMIT:
                if char == ";":
                    self._comment = True
                if not self._comment:
                    self._line.append(ord(char))
                continue
            # A colon ends a command too, even inside a comment.
            if not self._line:
                # Bug kept on purpose: after a line that is ONLY a comment,
                # comment mode never ends, so everything is ignored until a reset.
                continue
            line = self._line.decode("ascii", "replace")
            self._line.clear()
            self._comment = False
            if not self._accept(line):
                continue
            if "G" in line and self._number(line, "G") in (0, 1):
                self._say("ok")         # moves are confirmed BEFORE they happen
            self._queue.append(line)

    def _accept(self, line):
        """Line number and checksum check. [source]"""
        if "N" not in line:
            if "*" in line:
                self._say(f"Error: No Line Number with checksum, Last Line:{self.last_line}")
                return False
            return True
        if self.corrupt_next:
            self.corrupt_next = False
            body, star, check = line.partition("*")
            line = body[:-1] + chr(ord(body[-1]) ^ 1) + star + check
        number = int(self._number(line, "N"))
        if number != self.last_line + 1 and "M110" not in line:
            problem = "Serial Error: Line Number is not Last Line Number+1"
        elif "*" not in line:
            problem = "Error: No Checksum with line number"
        else:
            body, _, check = line.partition("*")
            total = 0
            for c in body:
                total ^= ord(c)
            digits = re.match(r"\s*(\d+)", check)
            if digits and int(digits.group(1)) == total:
                self.last_line = number
                return True
            problem = "Error: checksum mismatch"
        self._say(f"{problem}, Last Line:{self.last_line}")
        self._rx.clear()                # anything waiting is thrown away
        self._say(f"Resend:{self.last_line + 1}")
        self._clear_to_send()
        return False

    @staticmethod
    def _number(line, letter):
        """First number after `letter`: None if no letter, 0 if no number."""
        at = line.find(letter)
        if at < 0:
            return None
        found = re.match(r"\s*([-+]?(?:\d+\.?\d*|\.\d+))", line[at + 1:])
        return float(found.group(1)) if found else 0.0

    # ---- commands --------------------------------------------------------
    def _run(self, line):
        line = line.partition("*")[0]
        g, m = self._number(line, "G"), self._number(line, "M")
        s = self._number(line, "S")
        if g is not None:
            if g in (0, 1):
                yield from self._g1(line)
                return                  # its "ok" went out when it arrived
            if g == 4:
                yield from self._pass_time((self._number(line, "P") or 0) / 1000 + (s or 0))
            elif g == 28:
                yield from self._g28(line)
            elif g in (90, 91):
                self.relative = g == 91
            elif g == 92:
                for axis in "XYZE":
                    value = self._number(line, axis)
                    if value is not None:
                        self.position[axis] = value
        elif m is not None:
            if m == 105:
                # [seen] The first readings after a reset are wrong: one of the
                # nozzle, three of the bed.
                self._temp_reads += 1
                nozzle = 2 if self._temp_reads <= 1 else self.nozzle.reading
                bed = 2 if self._temp_reads <= 3 else self.bed.reading
                self._say(f"ok T:{nozzle} B:{bed}")
                return
            if m == 104 and s is not None:
                self.nozzle.target = s
                if self.status == HOTEND_LOW:   # [source] blocks like M109 after an error
                    yield from self._wait_for_nozzle()
            elif m == 109 and s is not None:
                self.nozzle.target = s
                yield from self._wait_for_nozzle()
            elif m == 140 and s is not None:
                self.bed.target = s
            elif m == 190:
                if s is not None:
                    self.bed.target = s
                yield from self._wait_for_bed()
            elif m == 106:
                self.fan = 255 if s is None else int(min(255, max(0, s)))
            elif m == 107:
                self.fan = 0
            elif m in (82, 83):
                self.relative_e = m == 83
            elif m == 84 and s is None:
                self.motors_on = False
            elif m == 114:
                self._say("".join(f"{a}:{self.position[a]:.2f}" for a in "XYZE"))
            elif m == 115:
                self._say(self.about)
            elif m == 119:
                self._say("x_min:%s y_min:%s z_max:%s " % (
                    "H" if self.actual["X"] <= 0 else "L",
                    "H" if self.actual["Y"] <= 0 else "L",
                    "H" if self.actual["Z"] >= BED_BOTTOM else "L"))
        elif "T" not in line:
            self._say("Unknown command:")
            self._say(line)
        self._clear_to_send()

    def _wait_for_nozzle(self):
        """[source] Reads nothing while waiting, so nothing can interrupt it."""
        self.status = OK
        self._check_nozzle_sensor()
        elapsed = 0.0
        while self.nozzle.reading < self.nozzle.target and self.status == OK:
            yield from self._pass_time(TICK)
            elapsed += TICK
            if elapsed >= 1:
                elapsed = 0.0
                self._say(f"T:{self.nozzle.reading}")

    def _wait_for_bed(self):
        """[source] As above, and an error does not end this wait either."""
        elapsed = 0.0
        while self.bed.reading < self.bed.target:
            yield from self._pass_time(TICK)
            elapsed += TICK
            if elapsed >= 1:
                elapsed = 0.0
                self._say(f"T:{self.nozzle.reading} B:{self.bed.reading}")

    def _g28(self, line):
        axes = [a for a in "XYZ" if a in line] or list("XYZ")
        for axis in axes:
            end = BED_BOTTOM if axis == "Z" else 0.0
            speed = 350 if axis == "Z" else 1500    # [source]
            if self.status == OK:
                self.motors_on = True
                yield from self._glide({axis: end - self.actual[axis]}, speed)
            self.position[axis] = HOMED_Z if axis == "Z" else 0.0
            self.homed.add(axis)

    def _g1(self, line):
        target = dict(self.position)
        for axis in "XYZE":
            value = self._number(line, axis)
            if value is not None:
                relative = self.relative or (axis == "E" and self.relative_e)
                target[axis] = value + (self.position[axis] if relative else 0)
        feed = self._number(line, "F")
        if feed:
            self.feed_rate = max(10.0, feed)
        for axis, top in SOFT_MAX.items():
            target[axis] = min(target[axis], top)
        change = {a: target[a] - self.position[a] for a in "XYZE"}
        # Switches are checked during ordinary moves as well. [seen]
        for axis, room in (("X", -self.actual["X"]), ("Y", -self.actual["Y"])):
            change[axis] = max(change[axis], min(0.0, room))
        change["Z"] = min(change["Z"], max(0.0, BED_BOTTOM - self.actual["Z"]))
        if self.status == OK and any(change.values()):
            self.motors_on = True
            if change["E"] > 0:
                if self.nozzle.temp < COLD:
                    self.cold_extrudes += 1
                else:
                    self._push(change["E"])
            yield from self._glide(change, self.feed_rate)
        for axis in "XYZE":
            self.position[axis] += change[axis]

    def _glide(self, change, feed):
        """Move for real, taking the right amount of time."""
        length = sum(v * v for a, v in change.items() if a != "E") ** 0.5
        minutes = (length or abs(change.get("E", 0.0))) / feed
        for axis, distance in change.items():
            minutes = max(minutes, abs(distance) / MAX_FEED[axis])
        begin = {a: self.actual[a] for a in change if a != "E"}
        seconds = minutes * 60
        steps = max(1, int(seconds / TICK))
        for step in range(1, steps + 1):
            yield from self._pass_time(seconds / steps)
            if not self.motors_on:      # nozzle unplugged part-way: motors cut
                return
            for axis, at in begin.items():
                self._put(axis, at + change[axis] * step / steps)

    def _put(self, axis, where):
        if axis == "Z":
            if where < -1e-6:
                self.bed_crash_mm = max(self.bed_crash_mm, -where)
            self.actual["Z"] = min(BED_BOTTOM, max(0.0, where))
        else:
            if where > FRAME + 1e-6:
                self.frame_hits += 1
            self.actual[axis] = min(FRAME, max(0.0, where))


FOLDER, IN_USE = "fake-vector3-", "in-use"


def forget_dead_ports():
    """Take away the links of pretend ports whose program was killed.

    The crash guard of such a program goes on trying its link, for up to 10 minutes. The Mac
    gives the port's number out again, so the guard would restart somebody else's pretend
    printer. Each FakePort keeps a lock for as long as its program lives, frozen or not.
    Without a lock file it cannot be known, so that one is left alone.
    """
    for mark in glob.glob(os.path.join(glob.escape(tempfile.gettempdir()), f"{FOLDER}*", IN_USE)):
        folder = os.path.dirname(mark)
        link = os.path.join(folder, "port")
        with contextlib.suppress(OSError), open(mark) as file:
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)        # fails while it is in use
            if os.path.islink(link):        # none yet: it is only just being made
                os.unlink(link)
                shutil.rmtree(folder, ignore_errors=True)


class FakePort:
    """Runs a FakePrinter behind a virtual serial port at `.path`.

    Connecting resets the printer, as on the real one. Disconnecting does not,
    so heaters left on stay on.
    """

    def __init__(self, printer=None, speed=1.0):
        self.printer = printer or FakePrinter()
        self.speed = speed
        self._folder = tempfile.TemporaryDirectory(prefix=FOLDER)
        self._in_use = open(os.path.join(self._folder.name, IN_USE), "w")
        fcntl.flock(self._in_use, fcntl.LOCK_EX)
        self.path = os.path.join(self._folder.name, "port")
        self.lock = threading.RLock()   # hold this to inspect the printer safely
        self.connections = 0
        self._master = None
        self._connected = False
        self._stop = threading.Event()
        try:
            self.plug_in()
        except OSError:
            self._in_use.close()
            raise
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def plug_in(self):
        with self.lock:
            if self._master is not None:
                return
            # The Mac now and then fails at this when many are made at once.
            for wait in (*PORT_WAITS, None):
                try:
                    self._master = self._make_port()
                    return
                except (OSError, termios.error) as problem:
                    if wait is None:
                        raise OSError("The Mac could not make a port for the pretend printer, in "
                                      f"{len(PORT_WAITS) + 1} tries. Close other programs and try "
                                      f"again. ({problem})") from problem
                    time.sleep(wait)

    def _make_port(self):
        """One try. Returns our end of it, or raises and leaves nothing open."""
        master, slave = pty.openpty()
        try:
            tty.setraw(slave)
            os.set_blocking(master, False)
            name = self._name(slave)
            forget_dead_ports()     # now, as one of them may have had this very number
            if os.path.islink(self.path):
                os.unlink(self.path)
            pretend.add(self.path, name)        # first, so that it is never taken for a real one
            os.symlink(name, self.path)
        except BaseException:
            os.close(master)
            raise
        finally:
            os.close(slave)
        return master

    @staticmethod
    def _name(slave):
        """With many programs making ports, the Mac may not know the name at first (Errno 34),
        but does when asked again at once."""
        for _ in range(NAME_TRIES - 1):
            try:
                return os.ttyname(slave)
            except OSError:
                pass
        return os.ttyname(slave)

    def unplug(self):
        """Pull the USB cable out. The printer itself stays powered."""
        with self.lock:
            if self._master is not None:
                os.close(self._master)
                self._master = None
                self._connected = False
                os.unlink(self.path)

    def close(self):
        self._stop.set()
        self._thread.join(2)
        self.unplug()
        self._folder.cleanup()
        self._in_use.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def _loop(self):
        before = time.monotonic()
        while not self._stop.wait(0.001):
            with self.lock:
                self._exchange()
                now = time.monotonic()
                self.printer.advance((now - before) * self.speed)
                before = now

    def _exchange(self):
        if self._master is None:
            self.printer.take_output()
            return
        poller = select.poll()
        poller.register(self._master, select.POLLIN)
        events = dict(poller.poll(0)).get(self._master, 0)
        if events & select.POLLHUP:
            self._connected = False
            self.printer.take_output()
            return
        if not self._connected:
            self._connected = True
            self.connections += 1
            self.printer.reset()
        if events & select.POLLIN:
            self.printer.feed(os.read(self._master, 4096))
        data = self.printer.take_output()
        if data:
            try:
                os.write(self._master, data)
            except OSError:
                pass                    # nobody is reading, or the port closed just now


def main():
    parser = argparse.ArgumentParser(description="Run a pretend Vector 3.")
    parser.add_argument("--speed", type=float, default=1.0, help="10 = ten times faster")
    args = parser.parse_args()
    with FakePort(speed=args.speed) as port:
        p = port.printer
        actions = {"hood up": p.hood_up, "hood down": p.close_hood,
                   "unplug nozzle": p.unplug_nozzle, "plug nozzle": p.plug_in_nozzle,
                   "freeze sensor": p.freeze_nozzle_sensor, "jam": p.jam_up,
                   "unplug usb": port.unplug, "plug usb": port.plug_in}
        print(f"Pretend printer at: {port.path}")
        print("Type one of:", ", ".join(actions), "- or status, quit")
        for line in sys.stdin:
            word = line.strip().lower()
            if word == "quit":
                break
            with port.lock:
                if word in actions:
                    actions[word]()
                print(f"nozzle {p.nozzle.temp:.0f}/{p.nozzle.target:.0f}  "
                      f"bed {p.bed.temp:.0f}/{p.bed.target:.0f}  "
                      f"gap {p.actual['Z']:.1f} mm  hood {'down' if p.hood_down else 'UP'}")


if __name__ == "__main__":
    main()
