"""Printing a file, against the pretend printer."""
import os
import re
import signal
import subprocess
import sys
import threading
import time
from dataclasses import replace
from pathlib import Path

import pytest

from vector3 import link as L
from vector3 import printjob as P
from vector3.fake_printer import BED_BOTTOM, FakePort, FakePrinter
from vector3.gate import FIRMWARE_Z_CAP, Gate, Refused, clean
from vector3.link import PrinterLink
from vector3.safety import Supervisor

SPEED = 25
ROOT = Path(__file__).parents[1]
CUBE = ROOT / "tests" / "fixtures" / "cube_first_print.gcode"
START = """M140 S50
M104 S190
M107
G21
G90
M82
G28
G92 Z130
M190 S50
M109 S190
G92 E0
G1 X2 Y2 F3000
G1 Z0.3 F150
"""
END = """G92 E0
M107
M104 S0
M140 S0
G91
G1 E-2 F1800
G1 Z5 F150
G90
G28 X Y
M84
"""


def moves(*numbers):
    return "".join(f"G1 X{20 + at % 2 * 40} Y{10 + at % 80} E{at / 10:.1f} F3000\n"
                   for at in range(*numbers))


BODY, LONG = moves(1, 70), moves(1, 1500)


class Watched(FakePrinter):
    """Remembers how hot it was, and where, at each command it ran."""

    def __init__(self):
        self.seen = []
        super().__init__()

    def _run(self, line):
        self.seen.append((line, self.nozzle.reading, self.bed.reading, dict(self.actual)))
        return super()._run(line)


def plain(line):
    """Without line number and checksum."""
    return re.sub(r"^N-?\d+ ", "", line.split("*")[0])


def wait_for(check, limit=30):
    end = time.monotonic() + limit
    while not check():
        assert time.monotonic() < end, "timed out"
        time.sleep(0.003)


@pytest.fixture
def port():
    with FakePort(Watched(), speed=SPEED) as made:
        made.printer.bed.temp, made.printer.nozzle.temp = 47, 170    # a short warm-up
        yield made


def supervise(port, folder, speed=SPEED, **options):
    link = PrinterLink(log_dir=folder, start_timeout=5, quiet=0.1, gate=Gate())
    link.gate.choose_material("PLA")
    options = {"poll": 0.04, "clock": lambda: time.monotonic() * speed, **options}
    return Supervisor(port.path, link, guard_args=("--quiet",), **options)


@pytest.fixture
def boss(port, tmp_path):
    made = supervise(port, tmp_path)
    made.connect()
    guard = made._guard
    yield made
    port.printer.silent, port.printer.hood_down = False, True
    made.close()
    try:
        guard.wait(1)
    except subprocess.TimeoutExpired:       # still trying, as it should; not in a test
        guard.kill()


def job_from(tmp_path, text=START + BODY + END, material="PLA"):
    path = tmp_path / "part.gcode"
    path.write_text(text)
    return P.load(path, material)


class Running:
    def __init__(self, boss, job, **options):
        self.news = []
        self.run = P.PrintRun(boss, job, True, on_progress=self.news.append, **options)
        self.ending = None
        self.thread = threading.Thread(target=self._work)
        self.thread.start()

    def _work(self):
        self.ending = self.run.run()

    def phase(self):
        return self.news[-1].phase if self.news else None

    def wait(self, limit=40):
        self.thread.join(limit)
        assert not self.thread.is_alive()
        return self.ending


def is_off(port):
    return port.printer.nozzle.target == port.printer.bed.target == 0


# ---- preparing: what is sent is what was checked ---------------------------
def wanted(path):
    """The file's commands, with the two that heat and wait made into plain heating."""
    found = [clean(line) for line in path.read_text().splitlines()]
    return [c.replace("M109", "M104").replace("M190", "M140") for c in found if c]


def test_the_cube_is_prepared_whole_and_in_order():
    job = P.load(CUBE, "PLA")
    assert job.check.ok and len(job.check.warnings) == 1
    assert [s.command for s in job.steps if not s.waits] == wanted(CUBE)
    waits = [(at, s.waits, s.target) for at, s in enumerate(job.steps) if s.waits]
    assert [w[1:] for w in waits] == [("bed", 50), ("nozzle", 190)]
    assert waits[-1][0] < min(at for at, s in enumerate(job.steps) if s.command.startswith("G1"))
    assert 30 * 60 < sum(s.seconds for s in job.steps) < 40 * 60     # the slicer says 36 min 35 s


def prepared(tmp_path, text):
    job = job_from(tmp_path, text)
    assert job.check.ok, job.check.text()
    return [f"wait {s.waits} {s.target:g}" if s.waits else s.command for s in job.steps]


def test_a_missing_wait_is_added_before_the_nozzle_goes_to_the_bed(tmp_path):
    steps = prepared(tmp_path, "M140 S50\nM104 S190\nG28\nG92 Z134.1\nG1 X5 Y5 F3000\nG1 Z1 F150\n"
                     "G1 X9 E1\nG1 X10 E2\nM84\n")
    assert steps == ["M140 S50", "M104 S190", "G28", "G92 Z134.1", "wait bed 50", "wait nozzle 190",
                     "G1 X5 Y5 F3000", "G1 Z1 F150", "G1 X9 E1", "G1 X10 E2", "M84"]


def test_only_the_missing_wait_is_added(tmp_path):
    steps = prepared(tmp_path, "G28\nG92 Z134.1\nG1 X5 F3000\nM190 S50\nM104 S190\nG1 X9 E1\nM84\n")
    assert steps == ["G28", "G92 Z134.1", "G1 X5 F3000", "M140 S50", "wait bed 50", "M104 S190",
                     "wait nozzle 190", "G1 X9 E1", "M84"]


def test_waits_later_in_the_file_stay_where_they_are(tmp_path):
    steps = prepared(tmp_path, "M109 S190\nG28\nG92 Z134.1\nG1 Z1 F150\nG1 X9 E1\nM104 S200\nG1 X8 E2\nM109 S205\n"
                     "G1 X9 E3\nM104 S100\nG1 X5\nM104 S200\nG1 X9 E4\nM104 S0\nM84\n")
    assert steps == ["M104 S190", "wait nozzle 190", "G28", "G92 Z134.1", "G1 Z1 F150", "G1 X9 E1",
                     "M104 S200", "G1 X8 E2", "M104 S205", "wait nozzle 205", "G1 X9 E3", "M104 S100", "G1 X5",
                     "M104 S200", "wait nozzle 200", "G1 X9 E4", "M104 S0", "M84"]


@pytest.mark.parametrize("text, words", [
    (START.replace("S190", "S250") + BODY + END, "too hot"),
    (START + BODY + "G1 X5.0000000000000000000000000000000000000 Y5.00000000000000000000000000000000"
     "0000000 E1\n" + END, "too long"),
    (START + BODY, "its own start but no end"),
    (BODY + END, "its own end but no start"),
    (START.replace("G92 Z130\n", "") + BODY + END, "in the air above the bed"),
    ("GCDE" + START + BODY, "binary"),
    ("", "nothing to print"),
])
def test_a_refused_file_has_nothing_to_send(tmp_path, boss, port, text, words):
    job = job_from(tmp_path, text)
    assert words in job.check.text() and not job.check.ok and not job.steps
    before = len(port.printer.executed)
    with pytest.raises(Refused):
        P.PrintRun(boss, job, True).run()
    assert not set(port.printer.executed[before:]) - {"M105"}


def test_a_missing_file_is_refused(tmp_path):
    assert "could not be opened" in P.load(tmp_path / "none.gcode", "PLA").check.text()


def test_will_not_start_unless_everything_is_in_order(tmp_path, boss):
    job = job_from(tmp_path)
    assert job.check.warnings                       # no brim
    with pytest.raises(Refused, match="warnings"):
        P.PrintRun(boss, job).run()
    boss.gate.material = None
    with pytest.raises(Refused, match="checked for PLA"):
        P.PrintRun(boss, job, True).run()
    boss.gate.choose_material("PLA")
    boss.stop()
    with pytest.raises(Refused, match="Carry on"):
        P.PrintRun(boss, job, True).run()


# ---- printing ---------------------------------------------------------------
def carried_out(printer):
    """What the printer ran since the last line-number reset, without temperature checks."""
    ran = [plain(line) for line in printer.executed]
    last = max(at for at, line in enumerate(ran) if line.startswith("M110"))
    return [line for line in ran[last + 1:] if line != "M105"]


def test_the_whole_cube_prints_after_a_cable_drop_with_damaged_lines(tmp_path):
    """The done_when of B13. Compares what the printer ran with the file, command by command."""
    with FakePort(Watched(), speed=200) as port:
        printer = port.printer
        boss = supervise(port, tmp_path, poll=0.1, clock=time.monotonic)
        boss.connect()
        fast = {"clock": lambda: time.monotonic() * 200}
        job = P.load(CUBE, "PLA")
        try:
            first = Running(boss, job, **fast)
            wait_for(lambda: first.phase() == P.PRINTING and first.news[-1].percent >= 5)
            port.unplug()
            ending = first.wait()
            assert ending.kind == P.FAILED and "cannot be continued" in ending.detail
            assert "Lost the connection" in ending.detail and "POWER SWITCH" in ending.detail
            port.plug_in()
            wait_for(lambda: boss.last_stop.heaters_off)
            assert is_off(port)

            boss.carry_on()
            printer.corrupt_next = True             # damages the line-number reset itself
            second, damaged = Running(boss, job, **fast), 1
            while second.thread.is_alive():
                time.sleep(0.2)
                if not printer.corrupt_next:
                    printer.corrupt_next, damaged = True, damaged + 1
            assert second.wait(1).kind == P.FINISHED
            assert len(re.findall("Resend:", boss.link.log_path.read_text())) >= min(50, damaged - 1)

            expected = [*P.PRELUDE, *wanted(CUBE), "M104 S0", "M140 S0", "G28 Z",
                        "G28 Y", "G1 Y135 F3000", "M107", "M84"]
            ran = carried_out(printer)
            assert ran[:len(expected)] == expected
            # Afterwards only the watchdog, having the heat-off confirmed.
            assert set(ran[len(expected):]) <= {"M104 S0", "M140 S0"}
            assert is_off(port) and not printer.motors_on
            assert printer.cold_extrudes == printer.bed_crash_mm == printer.frame_hits == 0
            assert printer.lost_bytes == 0
            percents = [p.percent for p in second.news if p.phase == P.PRINTING]
            assert percents == sorted(percents) and percents[-1] >= 95
        finally:
            port.plug_in()
            boss.close()


def test_nothing_moves_over_the_bed_or_feeds_until_it_is_hot(tmp_path, port, boss):
    port.printer.bed.temp, port.printer.nozzle.temp = 40, 100
    running = Running(boss, job_from(tmp_path))
    assert running.wait().kind == P.FINISHED
    ran = [plain(line) for line, *_ in port.printer.seen]
    assert not {"M109 S190", "M190 S50"} & set(ran)
    moves = [seen for seen in port.printer.seen if plain(seen[0]).startswith("G1")]
    assert moves[0][1] >= 188 and moves[0][2] >= 48
    assert port.printer.cold_extrudes == 0
    phases = list(dict.fromkeys(news.phase for news in running.news))
    assert phases == [P.GETTING_READY, P.HOMING, P.WARMING["bed"], P.WARMING["nozzle"],
                      P.RAISING, P.PRINTING, P.FINISHING]


def test_what_is_sent_is_what_was_checked_even_if_the_file_changes(tmp_path, port, boss):
    job = job_from(tmp_path)
    (tmp_path / "part.gcode").write_text("M104 S205\nG28\nG1 X1 E1\n")
    assert Running(boss, job).wait().kind == P.FINISHED
    ran = carried_out(port.printer)
    assert ran[:5] == list(P.PRELUDE) and "M104 S205" not in ran
    assert [c for c in ran if " E" in c and c.startswith("G1 X")] == BODY.splitlines()


def test_what_was_left_set_before_does_not_matter(tmp_path, port, boss):
    for command in ("G28", "G91", "M83", "M104 S205", "G1 E3 F600"):
        boss.link.ask(command, timeout=10)
    assert Running(boss, job_from(tmp_path)).wait().kind == P.FINISHED
    assert port.printer.frame_hits == 0 and abs(port.printer.position["E"] + 2) < 0.01


def test_a_file_that_ends_without_tidying_up(tmp_path, port, boss):
    assert Running(boss, job_from(tmp_path, START + BODY + "G28 X\n")).wait().kind == P.FINISHED
    assert is_off(port) and not port.printer.motors_on
    assert port.printer.actual["Z"] == BED_BOTTOM


# ---- damaged lines ----------------------------------------------------------
def test_a_damaged_reset_and_first_line(tmp_path, port, boss):
    boss.link.temperatures()                # the first one after a restart is wrong
    port.printer.corrupt_next = True
    boss.link.begin_print()
    port.printer.corrupt_next = True
    boss.link.print_line("G91")
    boss.link.print_line("G90")
    port.printer.corrupt_next = True
    assert boss.link.print_temperatures().nozzle >= 20
    boss.link.end_print()
    assert [c for c in carried_out(port.printer)] == ["G91", "G90"]


def test_a_line_that_loses_its_number(port, boss):
    """The printer complains about this one without asking for it again."""
    accept, spoiled = port.printer._accept, []

    def spoil(line):
        if "G91" in line and not spoiled:
            spoiled.append(line)
            line = line.lstrip("N")
        return accept(line)
    boss.link.begin_print()
    port.printer._accept = spoil
    boss.link.print_line("G91", timeout=2)
    boss.link.print_line("G90", timeout=2)
    assert spoiled and carried_out(port.printer) == ["G91", "G90"]


def test_a_line_that_never_gets_through_ends_the_print(tmp_path, port, boss):
    running = Running(boss, job_from(tmp_path))
    wait_for(lambda: running.phase() == P.PRINTING)
    accept = port.printer._accept

    def spoil(line):
        port.printer.corrupt_next = "M104 S0" not in line and "M140 S0" not in line
        return accept(line)
    port.printer._accept = spoil
    ending = running.wait()
    assert ending.kind == P.FAILED and "damaged" in ending.detail and is_off(port)


def test_a_damaged_line_is_not_repeated_after_stop(port, boss):
    boss.link.begin_print()
    accept = port.printer._accept

    def stop_meanwhile(line):
        boss.gate.stopped = True
        port.printer.corrupt_next = True
        return accept(line)
    port.printer._accept = stop_meanwhile
    with pytest.raises(L.PrintEnded):
        boss.link.print_line("M104 S190")
    port.printer._accept = accept
    port.printer.corrupt_next = False
    assert port.printer.nozzle.target == 0


def test_nobody_else_can_send_anything_during_a_print(tmp_path, port, boss):
    running = Running(boss, job_from(tmp_path))
    wait_for(lambda: running.phase() == P.PRINTING)
    for command in ("G1 X5 F3000", "M104 S200", "G28", "M84"):
        with pytest.raises(L.Busy):
            boss.link.ask(command)
    assert running.wait().kind == P.FINISHED


# ---- where a print can be when something happens ------------------------------
def at_homing(port, running):
    wait_for(lambda: "G28" in map(plain, port.printer.executed))


def at_bed(port, running):
    wait_for(lambda: running.phase() == P.WARMING["bed"])


def at_nozzle(port, running):
    wait_for(lambda: running.phase() == P.WARMING["nozzle"])


def at_descent(port, running):
    wait_for(lambda: "G1 Z0.3 F150" in map(plain, port.printer.executed))
    time.sleep(0.1)


def at_printing(port, running):
    wait_for(lambda: running.phase() == P.PRINTING)
    time.sleep(0.2)


def at_finishing(port, running):
    wait_for(lambda: running.phase() == P.FINISHING)


PLACES = [at_homing, at_bed, at_nozzle, at_descent, at_printing, at_finishing]
in_every_phase = pytest.mark.parametrize("place", PLACES, ids=lambda p: p.__name__[3:])


@in_every_phase
def test_cancel(tmp_path, port, boss, place):
    port.printer.bed.temp, port.printer.nozzle.temp = 35, 120
    running = Running(boss, job_from(tmp_path))
    place(port, running)
    running.run.cancel()
    ending = running.wait()
    printer = port.printer
    assert ending.kind == P.CANCELLED and ending.heaters_off and is_off(port)
    assert not printer.motors_on and printer.bed_crash_mm == 0
    assert printer.actual["Z"] == BED_BOTTOM and "lowered to the bottom" in ending.detail
    after = [plain(line) for line in printer.executed]
    after = after[len(after) - after[::-1].index("M104 S0") - 1:]
    assert not [c for c in after if c.startswith("G1 X")]
    assert not boss.gate.stopped and boss.last_stop is None         # not the same as Stop
    assert port.connections == 1


def test_cancel_before_anything_is_known_moves_nothing(tmp_path, port, boss):
    where = dict(port.printer.actual)
    run = P.PrintRun(boss, job_from(tmp_path), True)
    run.cancel()
    ending = run.run()
    assert ending.kind == P.CANCELLED and "not moved" in ending.detail
    assert port.printer.actual == where


def test_the_bed_is_never_raised_by_cancelling_near_the_top_count(tmp_path, port, boss):
    """After G92 Z134.1 the printer counts above its own cap, and any move would raise the bed."""
    running = Running(boss, job_from(tmp_path, START.replace("Z130", "Z134.1") + BODY + END))
    at_bed(port, running)
    running.run.cancel()
    assert running.wait().kind == P.CANCELLED
    # Homed again before the bed comes forward, so the sideways move cannot raise it.
    assert port.printer.actual["Z"] > 134 and port.printer.actual["Y"] == 135
    assert boss.gate.state.position[2] <= FIRMWARE_Z_CAP


@in_every_phase
def test_stop(tmp_path, port, boss, place):
    running = Running(boss, job_from(tmp_path))
    place(port, running)
    result = boss.stop()
    boss.carry_on()                     # at once: the old print must not go on
    ending = running.wait()
    assert result.heaters_off and ending.kind == P.STOPPED and ending.heaters_off
    ran = len(port.printer.executed)
    time.sleep(0.3)
    assert set(port.printer.executed[ran:]) <= {"M105"} and is_off(port)


def test_stop_while_cancelling(tmp_path, port, boss):
    running = Running(boss, job_from(tmp_path))
    at_descent(port, running)
    running.run.cancel()
    assert boss.stop().heaters_off
    assert running.wait().kind == P.STOPPED and is_off(port)


# ---- every other ending turns the heat off -----------------------------------
def fails(running, port, words):
    ending = running.wait()
    assert ending.kind == P.FAILED and words in ending.detail, ending
    assert "cannot be continued" in ending.detail
    assert ending.heaters_off and is_off(port)
    return ending


def test_the_gate_refuses_a_line(tmp_path, port, boss):
    job = job_from(tmp_path)
    steps = list(job.steps)
    steps.insert(60, P.Step(60, "M104 S250"))       # as if the check had missed it
    running = Running(boss, replace(job, steps=tuple(steps)))
    fails(running, port, "too hot for PLA")
    assert "M104 S250" not in map(plain, port.printer.executed)


@pytest.mark.parametrize("place", [at_bed, at_printing])
def test_the_nozzle_sensor_comes_loose(tmp_path, port, boss, place):
    running = Running(boss, job_from(tmp_path))
    place(port, running)
    port.printer.unplug_nozzle()
    ending = running.wait()
    assert ending.kind == P.FAILED and "unplugged" in ending.detail and is_off(port)


@pytest.mark.parametrize("place", [at_homing, at_bed, at_descent, at_printing])
def test_the_cable_comes_out(tmp_path, port, boss, place):
    running = Running(boss, job_from(tmp_path))
    place(port, running)
    port.unplug()
    ending = running.wait()
    assert ending.kind == P.FAILED and not ending.heaters_off
    for words in ("Lost the connection", "POWER SWITCH", "no longer knows", "cannot be continued"):
        assert words in ending.detail
    ran = len(port.printer.executed)
    port.plug_in()
    wait_for(lambda: boss.last_stop.heaters_off)
    assert is_off(port)
    time.sleep(0.3)
    assert set(map(plain, port.printer.executed[ran:])) <= {"M105", "M115", "M104 S0", "M140 S0", "M84"}


@pytest.mark.parametrize("place", [at_bed, at_printing])
def test_the_printer_restarts_by_itself(tmp_path, port, boss, place):
    running = Running(boss, job_from(tmp_path))
    place(port, running)
    with port.lock:
        port.printer.reset()
    fails(running, port, "restarted by itself")


@pytest.mark.parametrize("place", [at_homing, at_bed, at_descent, at_printing])
def test_the_printer_goes_silent(tmp_path, port, boss, place):
    """Homing and long moves are allowed for, but only for as long as they should take."""
    running = Running(boss, job_from(tmp_path))
    place(port, running)
    began = boss.clock()
    port.printer.hood_up()
    with port.lock:
        port.printer._program = iter(lambda: None, 1)       # stops in the middle of a command
    ending = running.wait()
    assert ending.kind == P.FAILED and is_off(port)
    assert "answering" in ending.detail
    assert boss.clock() - began < 160               # pretend seconds, 14 or more to restart


def test_a_heater_fails_during_the_print(tmp_path, port, boss):
    running = Running(boss, job_from(tmp_path, START + LONG + END))
    at_printing(port, running)
    port.printer.nozzle.broken = True
    port.printer.nozzle.temp = 150
    fails(running, port, "cooled")


def test_a_heater_that_stops_just_short(tmp_path, port, boss, monkeypatch):
    """Close enough for the watchdog, never close enough to print."""
    monkeypatch.setitem(boss.gate.limits.watchdog, "unused_minutes", 2)
    running = Running(boss, job_from(tmp_path))
    at_nozzle(port, running)
    port.printer.nozzle.stuck_at = 187
    fails(running, port, "did not reach 190 C and stay there in 2 minutes. The last reading was 187 C.")


def test_a_reading_that_cannot_be_trusted_is_left_out_of_the_words(
        tmp_path, port, boss, monkeypatch):
    monkeypatch.setitem(boss.gate.limits.watchdog, "unused_minutes", 2)
    read = P.PrintRun._read
    monkeypatch.setattr(P.PrintRun, "_read", lambda self: replace(read(self), bed=None))
    ending = Running(boss, job_from(tmp_path)).wait()
    assert "The bed did not reach 50 C and stay there in 2 minutes. Heaters" in ending.detail


def test_a_mistake_in_the_app(tmp_path, port, boss):
    def tell(progress):
        if progress.phase == P.PRINTING:
            raise ZeroDivisionError
    running = Running(boss, job_from(tmp_path))
    running.run.on_progress = tell
    fails(running, port, "wrong in the app")


@in_every_phase
def test_closing_the_app(tmp_path, port, boss, place):
    running = Running(boss, job_from(tmp_path))
    place(port, running)
    connections = port.connections
    assert boss.close().heaters_off and is_off(port)
    assert running.wait().kind == P.FAILED
    time.sleep(0.2)
    assert boss.link.state == L.DISCONNECTED and port.connections <= connections + 1


APP = """
import os, sys, time
from vector3 import pretend
pretend.add(sys.argv[1], os.readlink(sys.argv[1]))          # as if this app had started it: see ports.is_real()
from vector3 import printjob
from vector3.gate import Gate
from vector3.link import PrinterLink
from vector3.safety import Supervisor
link = PrinterLink(log_dir=sys.argv[2], start_timeout=5, quiet=0.1, gate=Gate())
link.gate.choose_material("PLA")
s = Supervisor(sys.argv[1], link, poll=0.04, clock=lambda: time.monotonic() * 25,
               guard_args=("--quiet", "--patience", "1.5"))
s.connect()
job = printjob.load(sys.argv[2] + "/part.gcode", "PLA")
printjob.PrintRun(s, job, True, on_progress=lambda p: print(p.phase, flush=True)).run()
"""


@pytest.mark.parametrize("phase", [P.WARMING["bed"], P.PRINTING])
@pytest.mark.parametrize("how", [signal.SIGKILL, signal.SIGSTOP])
def test_the_app_crashes_or_freezes(tmp_path, port, how, phase):
    job_from(tmp_path, START + LONG + END)
    app = subprocess.Popen([sys.executable, "-c", APP, port.path, str(tmp_path)], cwd=ROOT,
                           stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    while app.stdout.readline().strip() != phase:
        assert app.poll() is None
    assert port.printer.nozzle.target == 190
    os.kill(app.pid, how)
    wait_for(lambda: is_off(port))
    app.wait(20)
    wait_for(lambda: subprocess.run(["pgrep", "-f", f"guard.py {port.path}"],
                                    stdout=subprocess.DEVNULL).returncode == 1)


# ---- the watchdog, the Mac and the clock ---------------------------------------
def test_homing_and_the_long_move_are_no_false_alarm(tmp_path, port, boss):
    """At an honest clock: homing takes about 25 s here, and the first move 52 s."""
    port.printer.actual["Z"] = 0
    readings = []
    boss.on_event = lambda kind, detail: kind == "temperatures" and readings.append(boss.clock())
    running = Running(boss, job_from(tmp_path))
    assert running.wait().kind == P.FINISHED
    assert boss.last_stop is None
    gaps = [b - a for a, b in zip(readings, readings[1:])]
    assert 40 < max(gaps) < 70 and sorted(gaps)[-4] < 12


def test_the_mac_stays_awake_while_printing(tmp_path, port, boss):
    running = Running(boss, job_from(tmp_path))
    at_printing(port, running)
    assert boss._awake is not None and boss._awake.poll() is None
    assert running.wait().kind == P.FINISHED


def clocked(tmp_path, boss, total=2000.0, slicer=3000, before=0.0):
    """A print by a clock of our own: at(seconds since the first plastic, seconds of
    movement done) is what it says of the time left, and whether it is sure."""
    now = [0.0]
    minutes = f"; estimated printing time (normal mode) = {slicer // 60}m {slicer % 60}s\n"
    run = P.PrintRun(boss, job_from(tmp_path, START + BODY + minutes), True, clock=lambda: now[0])
    run._total, run._began, run._before, run._phase = total, 0.0, before, P.PRINTING

    def at(seconds, done):
        now[0] = seconds
        return run._time_left(done)
    return run, at


def test_time_left_starts_with_the_slicer_and_learns(tmp_path, boss):
    run, at = clocked(tmp_path, boss)
    run._began, run._phase = None, P.GETTING_READY
    assert at(0, 0) == (3000, False)
    run._began, run._phase = 0.0, P.PRINTING    # the slicer says 1.5 times what we worked out
    assert at(0, 0) == (3000, False)
    assert at(2000, 1000)[0] == pytest.approx(2000)     # really going at half the speed
    run._waited = 1000.0                        # unless half of it was spent warming up
    assert at(2000, 1000)[0] == pytest.approx(1000)
    run._phase = P.FINISHING
    assert at(3000, 2000) == (None, False)


@pytest.mark.parametrize("before", (0, 100, 400))
def test_moves_before_the_first_plastic_do_not_make_it_look_fast(tmp_path, boss, before):
    """The clock starts with the plastic, so those moves say nothing about the pace."""
    _, at = clocked(tmp_path, boss, 2000 + before, 2000 + before, before)
    for printed in range(0, 2000, 100):
        assert at(printed, before + printed)[0] == pytest.approx(2000 - printed)


def test_it_is_sure_once_it_knows_the_pace(tmp_path, boss):
    _, as_planned = clocked(tmp_path, boss, 3000)
    assert not as_planned(290, 290)[1]                  # not in the first tenth
    assert as_planned(310, 310)[1]
    _, slow = clocked(tmp_path, boss, 3000)
    assert not slow(1.3 * 590, 590)[1]                  # far from what the slicer said...
    assert slow(1.3 * 610, 610)[1]                      # ...until ten minutes of it
    _, short = clocked(tmp_path, boss, 600, 600)
    assert not short(1.3 * 290, 290)[1]
    assert short(1.3 * 310, 310)[1]                     # or half of a short print


def test_it_stays_sure(tmp_path, boss):
    _, at = clocked(tmp_path, boss, 3000)
    assert at(310, 310)[1]
    assert at(600, 320)[1]                              # even if it then goes slowly


def test_the_time_left_does_not_wobble_up_but_a_slow_print_shows(tmp_path, boss):
    _, at = clocked(tmp_path, boss, 3000)
    first = at(1000, 1000)[0]
    assert first == pytest.approx(2000)
    assert at(1020, 1001)[0] == first                   # 2 % more is only wobble
    assert at(1200, 1010)[0] == pytest.approx(1200 / 1010 * 1990)
    assert at(1210, 1100)[0] == pytest.approx(1.1 * 1900)


def test_the_time_left_is_true_on_the_pretend_printer(tmp_path, port, boss):
    now, told, ends = boss.clock, [], []
    send = boss.link.print_line

    def print_line(command, *options, **more):
        if command.startswith("M84"):   # comes after a homing, which is waited for
            ends.append(now())
        return send(command, *options, **more)
    boss.link.print_line = print_line
    running = Running(boss, job_from(tmp_path, START + moves(1, 500) + END))
    running.run.on_progress = lambda news: told.append((now(), news))
    assert running.wait(60).kind == P.FINISHED
    end = ends[0]
    judged = [(end - at, news) for at, news in told
              if news.phase == P.PRINTING and news.percent >= 10 and end - at > 60]
    assert len(judged) > 10
    for left, news in judged:
        if news.left_is_sure:
            assert news.seconds_left == pytest.approx(left, rel=0.15, abs=20), news
        else:                                           # "at least": never too much
            assert 0.8 * left <= news.seconds_left <= left + 5, news
    sure = [news.left_is_sure for _, news in told if news.phase == P.PRINTING]
    assert not sure[0] and sure[-1] and sure == sorted(sure)


# ---- filament used ----------------------------------------------------------
def filament_out(commands):
    """The most filament that was out, worked out from what the printer ran."""
    relative = relative_e = False
    count = out = most = 0.0
    for command in commands:
        name, *words = command.split()
        e = next((float(word[1:]) for word in words if word[0] == "E"), None)
        if name in ("G90", "G91"):
            relative = name == "G91"
        elif name in ("M82", "M83"):
            relative_e = name == "M83"
        elif name == "G92" and e is not None:
            count = e
        elif name == "G1" and e is not None:
            fed = e if relative or relative_e else e - count
            count, out = count + fed, out + fed
            most = max(most, out)
    return most


def pulls_back(at, relative):
    """0.1 mm a move, and now and then a pull-back, a push and a new count."""
    e = at / 10
    if at % 40:
        return "" if at % 40 in (1, 2) else f"G1 X{20 + at % 2 * 40} E{0.1 if relative else e % 4:.1f} F3000\n"
    return "G1 E-1.5 F1800\nG1 E1.5\n" if relative else "G1 E2.4 F1800\nG1 E3.9\nG92 E0.2\n"


ABSOLUTE, RELATIVE = (("M83\n" if relative else "") + "".join(
    pulls_back(at, relative) for at in range(3, 1200)) for relative in (False, True))
in_both_ways = pytest.mark.parametrize("body", [ABSOLUTE, RELATIVE], ids=["absolute", "relative"])


@in_both_ways
def test_filament_of_a_finished_print(tmp_path, port, boss, body):
    body = body[:len(body) // 6].rpartition("\n")[0] + "\n"
    running = Running(boss, job_from(tmp_path, START + body + END))
    assert running.run.fed_mm == 0
    assert running.wait().kind == P.FINISHED
    ran = filament_out(carried_out(port.printer))
    assert ran > 10 and running.run.fed_mm == pytest.approx(ran, abs=0.01)
    assert running.run.fed_mm == pytest.approx(running.run.job.check.summary.filament_mm)


@in_both_ways
@pytest.mark.parametrize("how", ["cancelled", "stopped", "unplugged", "restarted"])
def test_filament_of_a_print_that_did_not_finish(tmp_path, port, boss, body, how):
    job = job_from(tmp_path, START + body + END)
    printer, ran = port.printer, []
    run_line = printer._run
    printer._run = lambda line: (ran.append(plain(line)), run_line(line))[1]
    running = Running(boss, job)
    wait_for(lambda: running.run.fed_mm > 12)
    if how == "restarted":
        with port.lock:
            printer.reset()
    else:
        {"cancelled": running.run.cancel, "stopped": boss.stop, "unplugged": port.unplug}[how]()
    kind = {"cancelled": P.CANCELLED, "stopped": P.STOPPED}.get(how, P.FAILED)
    assert running.wait().kind == kind
    used = running.run.fed_mm
    assert used == pytest.approx(filament_out(ran), abs=1)
    assert 12 < used < job.check.summary.filament_mm - 5
    time.sleep(0.2)
    assert running.run.fed_mm == used


def test_no_filament_before_the_first_plastic(tmp_path, port, boss):
    running = Running(boss, job_from(tmp_path))
    at_homing(port, running)
    boss.stop()
    assert running.wait().kind == P.STOPPED and running.run.fed_mm == 0


def test_a_damaged_line_counts_once(tmp_path, port, boss):
    running = Running(boss, job_from(tmp_path))
    at_printing(port, running)
    for _ in range(4):
        port.printer.corrupt_next = True
        wait_for(lambda: not port.printer.corrupt_next)     # it has been damaged
    assert running.wait().kind == P.FINISHED
    assert running.run.fed_mm == pytest.approx(running.run.job.check.summary.filament_mm)


def test_heat_off_in_the_file_does_not_end_the_print_early(tmp_path, port, boss):
    """The watchdog has heat-off confirmed itself, but must wait for the print to end."""
    after = "".join(f"G1 X{20 + at % 2 * 80} F3000\n" for at in range(60))
    job = job_from(tmp_path, START + BODY + "M104 S0\nM140 S0\nG1 Z20 F150\n" + after + END)
    ending = Running(boss, job).wait()
    assert ending.kind == P.FINISHED, ending.detail
    assert [c for c in map(plain, port.printer.executed) if c.startswith("G1 X")][-60:] == \
        [c for c in after.splitlines()]
    wait_for(lambda: not boss._maybe_hot)           # and then it does confirm it
    assert is_off(port) and boss.last_stop is None
