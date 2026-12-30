"""Each quirk of the real Vector 3, checked on the pretend one."""
import errno
import os
import pty
import signal
import subprocess
import sys
import termios
import time
import tty

import pytest
import serial

from vector3 import fake_printer
from vector3.fake_printer import BED_BOTTOM, FakePort, FakePrinter


@pytest.fixture
def printer():
    p = FakePrinter()
    p.advance(14)
    assert p.take_output() == b"start\r\nSD init fail\r\nPrinterHeight: 120.00\r\n"
    return p


def send(p, *lines, wait=0.5):
    p.take_output()
    p.feed("".join(line + "\n" for line in lines).encode())
    p.advance(wait)
    return p.take_output().decode().splitlines()


def numbered(n, command):
    body, total = f"N{n} {command}", 0
    for c in body:
        total ^= ord(c)
    return f"{body}*{total}"


# ---- starting up and simple replies ----------------------------------------
def test_commands_while_starting_hold_it_up():
    p = FakePrinter()
    for _ in range(7):
        p.feed(b"M105\n")
        p.advance(3.8)
    assert p.take_output() == b""
    p.advance(14)
    assert p.take_output().startswith(b"start")


def test_silent_until_start_and_early_commands_are_lost():
    p = FakePrinter()
    p.feed(b"M104 S190\n")
    p.advance(10)
    assert p.take_output() == b""
    p.advance(2)
    assert p.take_output().startswith(b"start")
    assert p.executed == [] and p.nozzle.target == 0


def test_first_readings_are_wrong(printer):
    """As the real printer did on 2026-12-15."""
    replies = [send(printer, "M105")[0] for _ in range(4)]
    assert replies == ["ok T:2 B:2", "ok T:21 B:2", "ok T:21 B:2", "ok T:21 B:21"]


def test_reply_formats(printer):
    assert send(printer, "M114") == ["X:0.00Y:0.00Z:0.00E:0.00", "ok"]
    assert send(printer, "M119") == ["x_min:L y_min:L z_max:L ", "ok"]
    assert send(printer, "M115")[0].startswith("FIRMWARE_NAME:rp3d.com")


def test_reset_turns_heaters_off_and_forgets_position(printer):
    send(printer, "M104 S190", "M140 S50", "G28", wait=60)
    warm = printer.nozzle.temp
    assert warm > 100 and printer.position["Z"] == 120
    printer.reset()
    assert printer.nozzle.target == printer.bed.target == 0
    assert printer.position["Z"] == 0 and not printer.homed
    assert printer.nozzle.temp == warm
    assert printer.fan == 200


# ---- heat ------------------------------------------------------------------
def test_heating_matches_the_logged_tests(printer):
    send(printer, "M104 S190", "M140 S50")
    began, nozzle_at, bed_at, peak, bed_peak = printer.clock, None, None, 0, 0
    while printer.clock < began + 300:
        printer.advance(1)
        now = printer.clock - began
        if nozzle_at is None and printer.nozzle.reading >= 190:
            nozzle_at = now
        if bed_at is None and printer.bed.reading >= 50:
            bed_at = now
        peak = max(peak, printer.nozzle.reading)
        bed_peak = max(bed_peak, printer.bed.reading)
    # Real printer: 190 after about 89 s with a 198 peak; bed 50 after about 130 s.
    assert 80 <= nozzle_at <= 100 and 195 <= peak <= 200
    assert 115 <= bed_at <= 145 and 51 <= bed_peak <= 54
    assert abs(printer.nozzle.reading - 190) <= 3


@pytest.mark.parametrize("wait, target", [("M109 S190", "nozzle"), ("M190 S50", "bed")])
def test_heat_waits_cannot_be_interrupted(printer, wait, target):
    lines = send(printer, wait, "M104 S0", "M140 S0", wait=20)
    assert printer.executed == [wait]
    assert getattr(printer, target).target > 0
    assert "ok" not in lines and any(line.startswith("T:") for line in lines)
    printer.advance(160)
    assert printer.executed[-1] == "M140 S0"
    assert printer.nozzle.target == printer.bed.target == 0


def test_frozen_sensor_lets_the_nozzle_run_away(printer):
    send(printer, "M104 S190", wait=30)
    printer.freeze_nozzle_sensor()
    shown = printer.nozzle.reading
    printer.advance(120)
    assert printer.nozzle.reading == shown and printer.nozzle.temp > 220


def test_broken_heater_never_warms(printer):
    printer.nozzle.broken = True
    send(printer, "M104 S190", wait=60)
    assert printer.nozzle.reading == 21


# ---- hood, errors, hanging -------------------------------------------------
def test_hood_up_is_silent_then_runs_what_was_sent(printer):
    printer.hood_up()
    assert send(printer, "M105", "M104 S190", wait=30) == []
    assert printer.executed == [] and printer.nozzle.target == 0
    printer.close_hood()
    printer.advance(0.5)
    assert printer.executed == ["M105", "M104 S190"] and printer.nozzle.target == 190


def test_hood_up_leaves_heaters_on(printer):
    send(printer, "M104 S190", wait=5)
    printer.hood_up()
    assert send(printer, "M104 S0", wait=100) == []
    assert printer.nozzle.target == 190 and printer.nozzle.temp > 150


def test_unplugged_nozzle(printer):
    send(printer, "M104 S190", wait=5)
    printer.unplug_nozzle()
    assert send(printer, "M84") == ["EC:1", ", Hotendok"]
    assert printer.nozzle.target == 0
    before = dict(printer.actual)
    assert send(printer, "G1 X5 F600", wait=3) == ["ok"]
    assert printer.actual == before


def test_after_a_nozzle_error_m104_blocks_until_hot(printer):
    printer.unplug_nozzle()
    send(printer, "M105")
    printer.plug_in_nozzle()
    send(printer, "M104 S190", "M105", wait=20)
    assert printer.executed[-1] == "M104 S190"


def test_hung_board_says_nothing(printer):
    printer.silent = True
    assert send(printer, "M105", wait=5) == []


# ---- moving ----------------------------------------------------------------
def test_home_goes_to_the_bottom(printer):
    assert send(printer, "G28", wait=3) == []       # no reply until finished
    printer.advance(30)
    assert printer.take_output() == b"ok\r\n"
    assert printer.actual == dict(X=0, Y=0, Z=BED_BOTTOM)
    assert printer.position["Z"] == 120
    assert send(printer, "M119")[0] == "x_min:H y_min:H z_max:H "


def test_move_is_confirmed_before_it_happens(printer):
    assert send(printer, "G91", "G1 X10 F600", wait=0.2) == ["ok", "ok"]
    assert printer.actual["X"] < 42
    printer.advance(1.5)
    assert printer.actual["X"] == pytest.approx(50)


def test_switch_stops_an_ordinary_move(printer):
    send(printer, "G1 Z100 F300", wait=30)
    assert printer.actual["Z"] == BED_BOTTOM
    assert printer.position["Z"] == pytest.approx(BED_BOTTOM - 60)


def test_height_correction_and_bed_crash(printer):
    send(printer, "G28", "G92 Z134.1", "G1 Z0.3 F300", wait=60)
    assert printer.actual["Z"] == pytest.approx(0.3) and printer.bed_crash_mm == 0
    send(printer, "G1 Z-2 F300", wait=3)
    assert printer.bed_crash_mm == pytest.approx(2)


def test_slip_leaves_the_bed_too_low(printer):
    send(printer, "G28", "G92 Z134.1", "G1 Z50 F300", wait=50)
    printer.slip_z(10)
    send(printer, "G1 Z0.3 F300", wait=15)
    assert printer.position["Z"] == pytest.approx(0.3)
    assert printer.actual["Z"] == pytest.approx(10.3)


def test_feeding_cold_is_recorded(printer):
    send(printer, "G1 E5 F100", wait=4)
    assert printer.cold_extrudes == 1 and printer.extruded_mm == 0
    send(printer, "M109 S190", "G1 E10 F100", wait=120)
    assert printer.extruded_mm == pytest.approx(5)


# ---- sending print files ---------------------------------------------------
def test_damaged_line_is_asked_for_again(printer):
    assert send(printer, numbered(0, "M110")) == ["ok"]
    printer.corrupt_next = True
    reply = send(printer, numbered(1, "G1 X5 F600"))
    assert reply == ["Error: checksum mismatch, Last Line:0", "Resend:1", "ok"]
    assert send(printer, numbered(1, "G1 X5 F600")) == ["ok"]


def test_skipped_line_is_refused(printer):
    assert send(printer, numbered(5, "M105"))[1] == "Resend:1"
    assert printer.executed == []


def test_comment_only_line_deafens_the_printer_until_reset(printer):
    assert send(printer, "; hello", "M104 S190", "M105", wait=30) == []
    assert printer.executed == []
    printer.reset()
    printer.advance(14)
    assert send(printer, "M105") == ["ok T:2 B:2"]


def test_colon_in_a_comment_ends_it(printer):
    send(printer, "M105 ; note: M104 S190")
    assert printer.nozzle.target == 190


def test_too_much_at_once_while_busy_is_lost(printer):
    send(printer, "M109 S190", wait=1)
    send(printer, *["G1 X1 Y1 F600"] * 30, wait=1)
    assert printer.lost_bytes > 0


# ---- the virtual USB port --------------------------------------------------
@pytest.fixture
def port():
    with FakePort(speed=50) as p:
        yield p


def read_until(link, text, limit=5):
    got, end = b"", time.monotonic() + limit
    while text not in got and time.monotonic() < end:
        got += link.read(link.in_waiting or 1)
    assert text in got, got
    return got


def test_connecting_resets_every_time(port):
    for count in (1, 2):
        with serial.Serial(port.path, 115200, timeout=0.05) as link:
            read_until(link, b"PrinterHeight: 120.00\r\n")
            link.write(b"M105\n")
            assert b"B:2\r\n" in read_until(link, b"\r\n")
        assert port.connections == count
        time.sleep(0.05)


def test_heater_stays_on_if_the_program_vanishes_until_reconnect(port):
    with serial.Serial(port.path, 115200, timeout=0.05) as link:
        read_until(link, b"PrinterHeight: 120.00\r\n")
        link.write(b"M104 S190\n")
        read_until(link, b"ok")
    time.sleep(0.2)
    assert port.printer.nozzle.target == 190
    with serial.Serial(port.path, 115200, timeout=0.05) as link:
        read_until(link, b"start")
        assert port.printer.nozzle.target == 0


def test_usb_cable_pulled_and_put_back(port):
    link = serial.Serial(port.path, 115200, timeout=0.05)
    read_until(link, b"PrinterHeight: 120.00\r\n")
    port.unplug()
    with pytest.raises(OSError):
        for _ in range(20):
            link.write(b"M105\n")
            link.read(10)
    link.close()
    with pytest.raises(OSError):
        serial.Serial(port.path, 115200)
    port.plug_in()
    with serial.Serial(port.path, 115200, timeout=0.05) as link:
        read_until(link, b"start")


# ---- when the Mac cannot make a port (seen with many tests at once) ---------------
@pytest.fixture
def no_waiting(monkeypatch):
    monkeypatch.setattr(fake_printer, "PORT_WAITS", (0, 0, 0))


def files_open():
    return len(os.listdir("/dev/fd"))


def failing(monkeypatch, module, name, times, problem):
    """The first `times` calls fail. Returns the list of calls."""
    calls, real = [], getattr(module, name)

    def sometimes(*arguments):
        calls.append(arguments)
        if len(calls) <= times:
            raise problem
        return real(*arguments)
    monkeypatch.setattr(module, name, sometimes)
    return calls


FAULTS = [(os, "ttyname", OSError(errno.ERANGE, "Result too large")),
          (pty, "openpty", OSError("out of pty devices")),
          (tty, "setraw", termios.error(errno.EIO, "Input/output error"))]


@pytest.mark.parametrize("module, name, problem", FAULTS, ids=[fault[1] for fault in FAULTS])
def test_a_port_that_could_not_be_made_is_tried_again(monkeypatch, no_waiting, module, name,
                                                       problem):
    before = files_open()
    each = fake_printer.NAME_TRIES if name == "ttyname" else 1     # calls in one try
    calls = failing(monkeypatch, module, name, 3 * each, problem)
    with FakePort(speed=50) as port:
        assert len(calls) == 3 * each + 1
        assert files_open() == before + 2       # only the one that works, and the lock
        with serial.Serial(port.path, 115200, timeout=5) as link:
            assert link.readline()                      # it starts up, so the port works


@pytest.mark.parametrize("module, name, problem", FAULTS, ids=[fault[1] for fault in FAULTS])
def test_a_port_that_can_never_be_made_says_so_and_leaves_nothing_open(monkeypatch, no_waiting,
                                                                        module, name, problem):
    before = files_open()
    calls = failing(monkeypatch, module, name, 99, problem)
    with pytest.raises(OSError, match="could not make a port for the pretend printer, in 4 tries"):
        FakePort()
    assert len(calls) == 4 * (fake_printer.NAME_TRIES if name == "ttyname" else 1)
    assert files_open() == before


def test_a_name_that_is_not_known_yet_is_asked_for_again_on_the_same_port(monkeypatch):
    waits = []
    monkeypatch.setattr(fake_printer.time, "sleep", waits.append)
    names = failing(monkeypatch, os, "ttyname", 2, FAULTS[0][2])
    ports = failing(monkeypatch, pty, "openpty", 0, None)
    with FakePort():
        assert (len(names), len(ports), waits) == (3, 1, [])


def test_it_can_be_plugged_in_later_if_that_failed(monkeypatch, no_waiting):
    with FakePort(speed=50) as port:
        port.unplug()
        with monkeypatch.context() as patch:
            failing(patch, os, "ttyname", 99, FAULTS[0][2])
            with pytest.raises(OSError):
                port.plug_in()
        assert not os.path.lexists(port.path)
        port.plug_in()
        with serial.Serial(port.path, 115200, timeout=5) as link:
            assert link.readline()


# ---- a program that was killed leaves its guard and its link -----------------------
MAKES_A_PORT = """
import time
import no_real_ports
from vector3.fake_printer import FakePort
port = FakePort()
print(port.path, flush=True)
time.sleep(60)
"""


@pytest.fixture
def other_program():
    folders = os.pathsep.join([os.getcwd(), os.path.dirname(__file__)])
    program = subprocess.Popen([sys.executable, "-c", MAKES_A_PORT], text=True,
                               stdout=subprocess.PIPE, env={**os.environ, "PYTHONPATH": folders})
    program.path = program.stdout.readline().strip()
    assert os.path.islink(program.path)
    yield program
    program.kill()
    program.wait()
    program.stdout.close()


def test_the_link_of_a_killed_program_goes_when_the_next_port_is_made(other_program):
    other_program.kill()
    other_program.wait()
    with FakePort():
        assert not os.path.lexists(os.path.dirname(other_program.path))


def test_nor_can_its_guard_reach_a_port_with_the_same_number(other_program, monkeypatch):
    """It must be gone before the new port is ready, or the guard could just be in time."""
    number = os.readlink(other_program.path)
    other_program.kill()
    other_program.wait()
    seen, link = [], os.symlink
    monkeypatch.setattr(os, "symlink", lambda name, path: (
        seen.append((name, os.path.lexists(other_program.path))), link(name, path)))
    ports = [FakePort() for _ in range(5)]
    for port in ports:
        port.close()
    assert not any(there for _, there in seen)
    if number not in dict(seen):
        pytest.skip("the Mac gave that number to another program")


@pytest.mark.parametrize("frozen", [False, True])
def test_the_link_of_a_living_program_stays(other_program, frozen):
    if frozen:
        other_program.send_signal(signal.SIGSTOP)
    with FakePort() as port:
        fake_printer.forget_dead_ports()
        assert os.path.islink(other_program.path) and os.path.islink(port.path)
    assert os.path.islink(other_program.path)


def test_a_link_nobody_can_vouch_for_is_left_alone(tmp_path, monkeypatch):
    """Made by an older copy of the app, or not one of ours at all."""
    monkeypatch.setattr(fake_printer.tempfile, "tempdir", str(tmp_path))
    old, other = tmp_path / "fake-vector3-old", tmp_path / "something-else"
    for folder in (old, other):
        folder.mkdir()
        (folder / "port").symlink_to("/dev/ttys999")
    (other / fake_printer.IN_USE).touch()
    fake_printer.forget_dead_ports()
    assert (old / "port").is_symlink() and (other / "port").is_symlink()


def test_a_port_that_is_only_just_being_made_is_left_alone(tmp_path, monkeypatch):
    monkeypatch.setattr(fake_printer.tempfile, "tempdir", str(tmp_path))
    new = tmp_path / "fake-vector3-new"
    new.mkdir()
    (new / fake_printer.IN_USE).touch()                 # made, but not locked yet
    fake_printer.forget_dead_ports()
    assert (new / fake_printer.IN_USE).exists()


def test_closing_leaves_nothing():
    before = files_open()
    port = FakePort()
    port.unplug()
    port.plug_in()
    port.close()
    assert files_open() == before and not os.path.exists(os.path.dirname(port.path))


def test_a_jam_moves_only_when_hot_and_pushed(printer):
    printer.jam_up(mm=6, dirty=3)
    printer._push(3)
    assert printer.ground_mm == 3 and printer.jam_mm == 6 and printer.comes_out == "nothing"
    printer.nozzle.temp = 225
    printer._push(5)
    assert printer.jam_mm == 1 and printer.extruded_mm == 0
    printer._push(2)
    assert printer.comes_out == "dirty" and printer.extruded_mm == 1
    printer._push(5)
    assert printer.comes_out == "clean" and printer.extruded_mm == 6 and printer.dirty_out_mm == 3
