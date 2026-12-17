"""The Stop test itself: what counts as a pass, and all that must never count as one.

The pretend printer is taken for a real one here, so that everything is really locked.
"""
import threading
import time

import pytest
from app_helpers import at_real_speed, prove
from test_bed_height import PRINTER
from test_own_settings import FILE, SECOND
from test_printjob import Running, job_from
from test_safety import SPEED, events, heat, is_off, port, stops, wait_for  # noqa: F401

from vector3 import bed_height, ports, proof
from vector3 import printjob as P
from vector3 import stop_test as T
from vector3.gate import Gate, Refused
from vector3.link import LinkError, PrinterLink
from vector3.safety import Supervisor

HOT = {"M104 S110", "M140 S50"}


@pytest.fixture
def real(monkeypatch):
    monkeypatch.setattr(ports, "is_real", lambda port: True)
    ports.remember(PRINTER)


@pytest.fixture
def boss(real, port, tmp_path, events):  # noqa: F811
    link = PrinterLink(log_dir=tmp_path, start_timeout=3, quiet=0.1, gate=Gate())
    link.gate.choose_material("PLA")
    s = Supervisor(port.path, link, lambda kind, detail: events.append((kind, detail)),
                   poll=0.04, clock=lambda: time.monotonic() * SPEED, guard_args=("--quiet",))
    s.guard_patience = 6
    s.connect()
    yield s
    port.printer.silent, port.printer.hood_down = False, True
    guard = s._guard
    s.close()
    if guard and guard.poll() is None:
        guard.kill()


class Person:
    """Does the test, and presses STOP when told."""

    def __init__(self, boss, port, press=True):
        self.boss, self.port, self.press = boss, port, press
        self.told = []
        self.test = T.StopTest(boss, self.tell)
        self.during = {}            # something to do when the test says this

    def tell(self, what):
        self.told.append(what)
        if what in self.during:
            self.during.pop(what)()
        elif what == "press" and self.press:
            threading.Thread(target=self.boss.stop).start()

    def raise_bed(self):
        self.test.raise_bed(self.boss)

    def lower(self):
        def press():
            before = self.port.printer.actual["Z"]
            wait_for(lambda: self.port.printer.actual["Z"] > before + 3)
            at_real_speed(self.port, threading.Thread(target=self.boss.stop).start, SPEED)
        thread = threading.Thread(target=press)
        thread.start()
        try:
            self.test.lower(self.boss)
        finally:
            thread.join()

    def check_bed(self):
        self.boss.carry_on()
        self.test.check_bed(self.boss)

    def heat(self):
        self.test.heat(self.boss)

    def cool(self):
        self.boss.carry_on()
        with self.port.lock:                    # saves four minutes of waiting
            self.port.printer.nozzle.temp = 35

    def guard(self):
        self.test.guard(self.boss)

    STEPS = ("raise_bed", "lower", "check_bed", "heat", "cool", "guard")

    def up_to(self, step):
        for each in self.STEPS[:self.STEPS.index(step)]:
            getattr(self, each)()

    def all(self):
        for each in self.STEPS:
            getattr(self, each)()
        self.test.finish()


@pytest.fixture
def person(boss, port):  # noqa: F811
    return Person(boss, port)


def fails(person, step, words=""):
    with pytest.raises((Refused, LinkError), match=words):
        # A test that fails while the bed goes down does not wait for a STOP.
        person.test.lower(person.boss) if step == "lower" else getattr(person, step)()
    never(person)


def never(person):
    """Not recorded, whatever is tried afterwards, and cold."""
    assert person.test.over
    with pytest.raises(Refused):
        person.test.finish()
    with pytest.raises(Refused):
        person.test.guard(person.boss)
    assert not proof.passed(PRINTER.key) and not list(proof.TESTS.glob("*"))
    assert person.boss.gate.trial is None


# ---- passing -------------------------------------------------------------------
def test_everything_is_locked_until_it_has_passed(person, boss, port, tmp_path):  # noqa: F811
    bed_height.save(133.56, 134.1)
    bed_height.use(boss.gate.limits)
    job = job_from(tmp_path, FILE)
    for command in ("M104 S190", "M109 S60", "M140 S50", "M190 S30"):
        with pytest.raises(Refused, match="Stop test first"):
            boss.link.ask(command)
    with pytest.raises(Refused, match="Stop test first"):
        P.PrintRun(boss, job, True).run()
    assert not any(" S" in each and not each.endswith(" S0") for each in port.printer.executed)

    person.up_to("guard")
    with pytest.raises(Refused, match="Stop test first"):       # nearly is not enough
        boss.link.ask("M104 S190")
    port.printer.executed.clear()
    person.guard()
    assert not proof.passed(PRINTER.key)
    person.test.finish()
    assert proof.passed(PRINTER.key) and not proof.passed(SECOND.key) and not proof.practised()
    assert person.told == ["press", "cooling", "silent", "cooling"]
    ran = port.printer.executed
    assert [each for each in ran if each != "M105"][:2] == ["M107", "M104 S110"]
    assert is_off(port) and {"M104 S0", "M140 S0", "M84"} <= set(ran[ran.index("M104 S110"):])
    assert port.connections == 4        # connecting, the first STOP, the guard, and the app again
    assert port.printer.nozzle.temp < 110 and boss.gate.trial is None

    boss.link.ask("M104 S190")
    boss.link.ask("M104 S0")
    with port.lock:
        port.printer.nozzle.temp = 60
    assert Running(boss, job).wait().kind == P.FINISHED


def test_it_never_gets_hotter_than_it_says(person, port):  # noqa: F811
    hottest, done = [0, 0], threading.Event()

    def look():
        while not done.wait(0.002):
            hottest[0] = max(hottest[0], port.printer.nozzle.temp)
            hottest[1] = max(hottest[1], port.printer.bed.temp)
    thread = threading.Thread(target=look)
    thread.start()
    try:
        person.all()
    finally:
        done.set()
        thread.join()
    assert 45 < hottest[0] < 120 and 24 < hottest[1] < 50


def test_the_trial_is_short_low_and_for_the_test_only(boss, port, events):  # noqa: F811
    boss.begin_trial(20, 110, 50)
    for command in ("M104 S111", "M140 S51", "M109 S190"):
        with pytest.raises(Refused, match="may not heat"):
            boss.link.ask(command)
    boss.link.ask("M104 S110")
    with pytest.raises(Refused):
        boss.begin_trial(1000, 110, 50)                 # cannot be made longer while hot
    wait_for(lambda: stops(events))                     # nobody ended it: the watchdog does
    assert "too long during the Stop test" in stops(events)[0].reason and is_off(port)
    boss.carry_on()
    with pytest.raises(Refused, match="time for heating"):
        boss.link.ask("M104 S110")
    boss.end_trial()
    with pytest.raises(Refused, match="Stop test first"):
        boss.link.ask("M104 S110")


# ---- each thing that must never count -------------------------------------------
def test_stop_not_pressed_cold(person):
    person.raise_bed()
    fails(person, "lower", "before STOP was pressed")


def test_bed_that_does_not_stop(person, port):  # noqa: F811
    """STOP seems to have worked, but the bed went on to the bottom."""
    person.up_to("check_bed")
    with port.lock:
        port.printer.actual["Z"] = 134.1
    fails(person, "check_bed", "all the way to the bottom")


def test_a_switch_that_cannot_tell(person, port, monkeypatch):  # noqa: F811
    monkeypatch.setattr(type(port.printer), "_put", lambda self, axis, where: None)
    fails(person, "raise_bed", "switch")


@pytest.mark.parametrize("step", ["raise_bed", "lower", "heat", "guard"])
def test_hood_up(person, port, step):  # noqa: F811
    person.up_to(step)
    port.printer.hood_up()
    fails(person, step)
    assert not HOT & set(port.printer.executed[-3:]) and is_off(port)
    port.printer.close_hood()
    wait_for(lambda: not port.printer.busy)
    assert is_off(port)


def test_hood_lifted_while_heating(person, port):  # noqa: F811
    person.up_to("heat")
    person.during["press"] = port.printer.hood_up
    fails(person, "heat")
    assert is_off(port)                 # by restarting it


@pytest.mark.parametrize("step", ["heat", "guard"])
def test_the_printer_goes_silent(person, port, step):  # noqa: F811
    person.up_to(step)
    when = "press" if step == "heat" else "silent"
    person.during[when] = lambda: setattr(port.printer, "silent", True)
    fails(person, step)
    assert is_off(port)


def test_nobody_presses_stop_while_hot(person, port):  # noqa: F811
    person.up_to("heat")
    person.press = False
    fails(person, "heat", "not pressed in time")
    assert is_off(port)


def test_stop_pressed_too_early(person, port):  # noqa: F811
    person.up_to("heat")
    threading.Timer(0.3, person.boss.stop).start()
    fails(person, "heat", "before this could prove anything")
    assert is_off(port)


@pytest.mark.parametrize("part", ["nozzle", "bed"])
def test_a_heater_that_keeps_rising(person, port, part):  # noqa: F811
    person.up_to("heat")
    person.during["cooling"] = lambda: setattr(getattr(port.printer, part), "stuck_on", True)
    fails(person, "heat", "did not stay off|did not show clearly")
    person.boss.stop()


def test_stop_ignored(person, port, monkeypatch):  # noqa: F811
    """The printer says ok to "heat off", and goes on heating."""
    person.up_to("heat")
    real = type(port.printer)._run

    def deaf(self, line):
        target = self.nozzle.target
        yield from real(self, line)
        if line == "M104 S0" and target:
            self.nozzle.target = target
    monkeypatch.setattr(type(port.printer), "_run", deaf)
    fails(person, "heat", "did not stay off|did not show clearly")
    monkeypatch.undo()


def test_a_heater_that_does_nothing(person, port):  # noqa: F811
    person.up_to("heat")
    port.printer.nozzle.broken = True
    fails(person, "heat", "did not warm up|not heating")
    assert is_off(port)


@pytest.mark.parametrize("step", ["raise_bed", "lower", "heat", "guard"])
def test_cable_pulled(person, port, step):  # noqa: F811
    person.up_to(step)
    if step in ("raise_bed", "lower"):
        threading.Timer(0.1, port.unplug).start()
    else:
        person.during["press" if step == "heat" else "silent"] = port.unplug
    fails(person, step)
    port.plug_in()
    wait_for(lambda: is_off(port), 60)
    never(person)


def test_the_printer_restarts_by_itself(person, port):  # noqa: F811
    person.up_to("heat")

    def restart():
        with port.lock:
            port.printer.reset()
    person.during["press"] = restart
    fails(person, "heat", "restarted by itself")
    assert is_off(port)


@pytest.mark.parametrize("step", ["lower", "heat", "guard"])
def test_ended_by_the_person(person, port, step):  # noqa: F811
    person.up_to(step)
    if step == "lower":
        person.test.cancel()
    else:
        person.during["press" if step == "heat" else "silent"] = person.test.cancel
    fails(person, step, "You ended")
    assert is_off(port)


@pytest.mark.parametrize("step", ["lower", "heat", "guard"])
def test_app_closed_midway(person, port, step):  # noqa: F811
    person.up_to(step)
    closing = threading.Thread(target=person.boss.close)
    if step == "lower":
        threading.Timer(0.1, closing.start).start()
    else:
        person.during["press" if step == "heat" else "silent"] = closing.start
    fails(person, step)
    closing.join()
    assert is_off(port)


def test_another_printer_is_chosen_midway(person, port):  # noqa: F811
    person.up_to("guard")
    ports.remember(SECOND)
    fails(person, "guard", "Another printer")
    assert not HOT & set(port.printer.executed[-5:])


def test_another_printer_is_chosen_at_the_last_moment(person):
    person.up_to("guard")
    person.guard()
    ports.remember(SECOND)
    with pytest.raises(Refused, match="Another printer"):
        person.test.finish()
    assert not list(proof.TESTS.glob("*"))


def test_connected_again_midway(person):
    person.up_to("heat")
    person.boss.close()
    person.boss.connect()
    fails(person, "heat", "connected again")


def test_steps_only_in_order(person):
    with pytest.raises(Refused, match="in order"):
        person.test.heat(person.boss)
    never(person)


def test_not_while_still_warm(person, port):  # noqa: F811
    person.up_to("heat")
    port.printer.nozzle.temp = 70
    fails(person, "heat", "must be under 45")


# ---- the crash guard --------------------------------------------------------------
IDLE = "import sys, time\nsys.stdin.read()\ntime.sleep({wait})\nsys.exit({code})\n"


@pytest.mark.parametrize("wait, code", [(0, 0), (0, 1), (100, 0)])
def test_a_guard_that_does_nothing(person, port, monkeypatch, tmp_path, wait, code):  # noqa: F811
    """Even one that says it has done it: the nozzle shows that it has not."""
    person.up_to("guard")
    idle = tmp_path / "idle_guard.py"
    idle.write_text(IDLE.format(wait=wait, code=code))
    boss = person.boss
    monkeypatch.setattr("vector3.safety.GUARD", idle)
    with boss._guard_lock:
        boss._tell_guard("bye")
        boss._forget_guard()
    boss._beat()
    boss.guard_patience = 2
    fails(person, "guard", "cannot tell whether the guard" if not (wait or code)
          else "did not turn the heat off")
    assert is_off(port)


def test_the_guard_proof_needs_heat(boss, port):  # noqa: F811
    with pytest.raises(Refused, match="nothing for the crash guard"):
        boss.prove_guard(0)
    assert port.connections == 1 and boss._guard.poll() is None


def test_afterwards_there_is_a_new_guard(person, boss, port, events):  # noqa: F811
    person.all()
    assert boss._guard.poll() is None and not boss.danger and not boss._maybe_hot
    count = len(stops(events))
    heat(boss, port, 60)
    boss._guard.kill()
    wait_for(lambda: len(stops(events)) > count)
    assert "guard stopped running" in stops(events)[-1].reason and is_off(port)


# ---- what is kept -------------------------------------------------------------------
def test_only_a_whole_record_of_this_printer_counts(real):
    prove(PRINTER.key)
    file = proof.TESTS / f"{PRINTER.key}.toml"
    good = file.read_text()
    assert proof.passed(PRINTER.key) and not proof.passed(SECOND.key) and not proof.passed("")
    (proof.TESTS / f"{SECOND.key}.toml").write_text(good)       # copied from one to the other
    assert not proof.passed(SECOND.key)
    for bad in ("", "rubbish", good.replace("version = 1", "version = 0"),
                *(good.replace(f"{fact} = true", f"{fact} = false") for fact in proof.FACTS),
                *(good.replace(f"{fact} = true\n", "") for fact in proof.FACTS),
                good.replace("= true", "= 1")):
        file.write_text(bad)
        assert not proof.passed(PRINTER.key)
    for fact in proof.FACTS:
        with pytest.raises(proof.NotProven):
            proof.save(PRINTER.key, {each: each != fact for each in proof.FACTS}, {}, False)
    with pytest.raises(proof.NotProven, match="Another printer"):
        proof.save(SECOND.key, dict.fromkeys(proof.FACTS, True), {}, False)


def test_practice_is_not_locked_and_counts_for_nothing_real(port, tmp_path, monkeypatch):  # noqa: F811
    ports.remember(PRINTER)
    assert proof.why_not_heat(port.path, Gate().limits) == ""
    proof.save("", dict.fromkeys(proof.FACTS, True), {}, practice=True)
    assert proof.practised() and not proof.passed(PRINTER.key)
    monkeypatch.setattr(ports, "is_real", lambda port: True)
    assert proof.why_not_heat(port.path, Gate().limits) == proof.TEST_FIRST


def test_the_command_list_is_what_is_sent(person, port):  # noqa: F811
    """The person is told every command before starting."""
    sent = []
    person.boss.link.on_line = lambda way, text: way == "sent" and sent.append(text)
    person.all()
    for command in {each.split("*")[0].strip() for each in sent}:
        if command.startswith("G1 Z"):
            assert command.endswith("F150")
        else:
            assert command in T.COMMANDS, command
