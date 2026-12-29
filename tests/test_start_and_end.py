"""The bed comes up while the printer heats, and goes to the bottom when a print ends."""
import re
import threading
import time
from dataclasses import replace

import pytest
from app_helpers import at_real_speed
from test_bed_height import files  # noqa: F401
from test_file_height import FILE, measure
from test_printjob import (END, SPEED, Running, boss, carried_out, job_from, plain,  # noqa: F401
                           port, wait_for)

from vector3 import bed_height
from vector3 import printjob as P
from vector3.early_raise import BED_LEAD, PIECE, WAIT_AT, raise_early
from vector3.fake_printer import BED_BOTTOM
from vector3.gate import Gate, Refused

HEIGHT = "G92 Z133.56 ; bed height\n"
RAISED = ["G1 Z130 F150", "G1 Z105 F150", "G1 Z80 F150", "G1 Z55 F150", "G1 Z30 F150", "G1 Z15 F150"]
HOMED = ["G28", "G92 Z133.56", *RAISED]
CLOSING = ["M104 S0", "M140 S0", "G28 Z", "G28 Y", "G1 Y135 F3000", "M107", "M84"]


def early(text):
    return raise_early(text.splitlines(keepends=True))


# ---- which files, and what changes --------------------------------------------
def test_only_the_first_bed_move_comes_earlier(tmp_path):
    job = job_from(tmp_path, FILE)
    assert job.check.ok and job.early
    sent = [f"wait {s.waits}" if s.waits else s.command for s in job.steps]
    assert sent[:sent.index("G1 Z0.3 F150") + 1] == [
        "M140 S50", "M107", "G21", "G90", "M82", *HOMED, "wait bed", "M104 S190",
        "M140 S50", "wait bed", "M104 S190", "wait nozzle", "G92 E0", "G1 X2 Y2 F3000", "G1 Z0.3 F150"]
    kept = [P.clean(line) for line in FILE.splitlines() if line != "G1 Z130 F150 ; first bed move"]
    for wait, heat in (("M109", "M104"), ("M190", "M140")):
        kept = [command.replace(wait, heat) for command in kept]
    sent = [c for c in sent if c not in RAISED and not c.startswith("wait")]
    assert sorted(sent) == sorted(kept)
    assert [c for c in sent if c != "M104 S190"] == [c for c in kept if c != "M104 S190"]


def test_the_bed_is_never_unwatched_for_long(tmp_path):
    """The printer answers nothing during a move."""
    silence = Gate().limits.watchdog["silence_seconds"]
    assert PIECE / 150 * 60 < silence
    assert all(s.seconds < silence for s in job_from(tmp_path, FILE).steps if s.raises)


def test_the_profile_as_it_is_now_is_recognised():
    start = next(line for line in bed_height._finished_profile(133.36).splitlines()
                 if line.startswith("start_gcode")).split(" = ", 1)[1]
    start = start.replace("\\n", "\n").replace("[first_layer_bed_temperature]", "50").replace(
        "[first_layer_temperature]", "190")
    assert early(start)[1]


@pytest.mark.parametrize("old, new", [
    ("G28\n", "G28 Z\n"), ("G28\n", "G28\nG28\n"), ("G28\n", "G28\nG1 X5 F3000\n"),
    (HEIGHT, "G92 Z130\n"), (HEIGHT, "G92 Z120\n"), (HEIGHT, ""),
    ("G90\n", "G91\n"), ("G90\n", "G90\nG92 X5\n"), ("M190 S50\n", "M190 S50\nG91\n"), ("M190 S50\n", ""),
    ("G1 Z130 F150", "G1 Z130 F300"), ("G1 Z130 F150", "G1 Z130"), ("G1 Z130 F150", "G1 Z120 F150"),
    ("G1 Z0.3 F150", "G1 Z20 F150"), ("G1 Z0.3 F150", "G1 Z0.3 F3000"),
    ("G1 X2 Y2 F3000", "G1 X2 Y2 Z50 F3000"),
])
def test_any_other_start_keeps_its_own_order(old, new):
    assert old in FILE
    lines, done = early(FILE.replace(old, new, 1))
    assert done is None and "".join(lines) == FILE.replace(old, new, 1)


def test_the_current_height_goes_in_first(files, tmp_path):  # noqa: F811
    measure(133.36)
    job = job_from(tmp_path, FILE)
    assert job.height.replaced and job.early and job.check.ok
    sent = [s.command for s in job.steps]
    assert sent[sent.index("G28"):][:3] == ["G28", "G92 Z133.36", "G1 Z130 F150"]


def test_not_if_the_height_line_was_not_understood(files, tmp_path):  # noqa: F811
    measure(133.36)
    job = job_from(tmp_path, FILE.replace("G92 E0\nM107\nM104 S0", "G92 E0\nG28 Z\nM107\nM104 S0"))
    assert job.height.left_alone and job.early is None


@pytest.mark.parametrize("text", [
    FILE.replace("G90\n", "G90\nM104 S250\n"), FILE.replace("M109 S190", "M109 S250"),
    FILE.replace(END, "G1 X141\n" + END)])
def test_problems_are_shown_with_the_line_numbers_of_the_file(tmp_path, text):
    job = job_from(tmp_path, text)
    found = job.check.refusals[0]
    assert P.clean(text.splitlines()[found.line - 1]) == found.command and not job.steps


def test_an_unmeasured_printer_still_keeps_its_distance(tmp_path):
    """The moves that are added pass the same gate as any other."""
    job = job_from(tmp_path, FILE)
    gate = Gate()
    gate.unknown, gate.moves_a_bed = "", True
    gate.choose_material("PLA")
    assert not gate.limits.measured and WAIT_AT < gate.limits.z_unmeasured
    with pytest.raises(Refused, match="not been measured"):
        for step in job.steps:
            if step.command:
                gate.sending(step.command)
    assert gate.state.position[2] == 30


def test_every_line_knows_where_it_came_from():
    lines, done = early(FILE)
    before = FILE.splitlines(keepends=True)
    added = RAISED[1:]
    for number, line in enumerate(lines, 1):
        command = P.clean(line)
        if command and command not in added:
            assert P.clean(before[done.in_file(number) - 1]) == command
    assert len(done.origin) == len(lines) and done.in_file(len(lines)) == len(before)


@pytest.mark.parametrize("old, new", [
    ("M104 S190\n", ""), ("M104 S190\n", "M104 S190\nM104 S195\n"), ("M104 S190\n", "M104 S0\n")])
def test_an_unusual_nozzle_line_stays_where_it_is(tmp_path, old, new):
    assert FILE.count(old) == 1
    text = FILE.replace(old, new)
    lines, done = early(text)
    assert done and done.nozzle_on is None and "switched on here" not in "".join(lines)
    job = job_from(tmp_path, text)
    assert job.check.ok and all(step.enough is None for step in job.steps)


def test_a_bed_that_stays_cold_keeps_nothing_waiting(tmp_path):
    job = job_from(tmp_path, FILE.replace("M140 S50", "M140 S0").replace("M190 S50", "M190 S0"))
    assert all(step.enough is None for step in job.steps)


def test_a_bed_target_that_is_lowered_again_is_the_one_waited_for(tmp_path):
    """Waiting for 18 below the first target would never end."""
    text = FILE.replace("M140 S50", "M140 S60\nM140 S40").replace("M190 S50", "M190 S40")
    first = next(step for step in job_from(tmp_path, text).steps if step.waits)
    assert (first.waits, first.target, first.enough) == (P.BED, 40, 40 - BED_LEAD)


# ---- the start, on the pretend printer ------------------------------------------
def test_the_long_way_up_happens_while_heating(tmp_path, port, boss):  # noqa: F811
    port.printer.bed.temp, port.printer.nozzle.temp = 30, 30
    running = Running(boss, job_from(tmp_path, FILE))
    assert running.wait().kind == P.FINISHED and boss.last_stop is None
    seen = [(plain(line), nozzle, bed, at) for line, nozzle, bed, at in port.printer.seen]
    up = next(s for s in seen if s[0] == "G1 X2 Y2 F3000")
    assert up[3]["Z"] == pytest.approx(WAIT_AT + BED_BOTTOM - 133.56, abs=0.02)
    assert up[1] >= 188 and up[2] >= 48                 # hot before the last short move
    assert next(s for s in seen if s[0] == "G1 Z15 F150")[1] < 188
    on = next(s for s in seen if s[0] == "M104 S190")
    assert 50 - BED_LEAD <= on[2] < 45 and on[1] <= 30      # the nozzle is still cold
    assert carried_out(port.printer).count("G28") == 1
    assert port.printer.bed_crash_mm == port.printer.cold_extrudes == 0
    raising = [news.raising for news in running.news if news.phase == P.RAISING]
    assert 40 < raising[0] < 55 and min(raising) < 10


def test_a_slow_heat_up_homes_again(tmp_path, port, boss):  # noqa: F811
    printer = port.printer
    printer.bed.temp, printer.bed.power = 30, 0.09      # takes about 7 minutes
    moved, longest, run = [None], [0.0], printer._run

    def watch(line):
        """How long the motors have stood still, by the printer's own clock."""
        moves = P._moves(plain(line))
        if moves and moved[0] is not None:
            longest[0] = max(longest[0], printer.clock - moved[0])
        yield from run(line)
        if moves:
            moved[0] = printer.clock
    printer._run = watch
    assert Running(boss, job_from(tmp_path, FILE)).wait(60).kind == P.FINISHED
    ran = carried_out(printer)
    first = ran.index("G28")
    again = ran.index("G28", first + 1)
    assert ran[first:first + 8] == ran[again:again + 8] == HOMED
    assert ran.index("G1 X2 Y2 F3000") > again + 7
    assert 250 < longest[0] < 350 and printer.bed_crash_mm == 0


def nozzle_waits(port, boss, tmp_path, text=FILE, **bed):  # noqa: F811
    """A print with a bed that is still cool: the nozzle must wait for it."""
    port.printer.nozzle.temp = 30
    for name, value in {"temp": 25, **bed}.items():
        setattr(port.printer.bed, name, value)
    return Running(boss, job_from(tmp_path, text))


def test_a_slow_bed_homes_again_before_the_nozzle_goes_on(tmp_path, port, boss):  # noqa: F811
    text = FILE.replace("M140 S50", "M140 S60").replace("M190 S50", "M190 S60")
    running = nozzle_waits(port, boss, tmp_path, text, power=0.07)
    wait_for(lambda: list(map(plain, port.printer.executed)).count("G28") == 2, 60)
    port.printer.bed.power = 0.29               # quick again, for the rest
    assert running.wait(60).kind == P.FINISHED
    ran = carried_out(port.printer)
    again = ran.index("G28", ran.index("G28") + 1)
    assert ran[again:again + 9] == [*HOMED, "M104 S190"] and "M104 S190" not in ran[:again]
    assert port.printer.bed_crash_mm == 0


@pytest.mark.parametrize("how", ["stop", "cancel"])
def test_stopping_while_the_nozzle_waits_for_the_bed(tmp_path, port, boss, how):  # noqa: F811
    running = nozzle_waits(port, boss, tmp_path, power=0.09)
    wait_for(lambda: running.phase() == P.WARMING[P.BED])
    assert running.news[-1].target == 50        # the page names the chosen temperature
    if how == "cancel":
        running.run.cancel()
        assert running.wait().kind == P.CANCELLED
        assert carried_out(port.printer)[-len(CLOSING):] == CLOSING
    else:
        assert boss.stop().heaters_off and running.wait().kind == P.STOPPED
    assert "M104 S190" not in map(plain, port.printer.executed)
    assert port.printer.nozzle.target == port.printer.bed.target == 0


@pytest.mark.parametrize("fault", ["hood", "cable", "bed sensor"])
def test_a_fault_while_the_nozzle_waits_for_the_bed(tmp_path, port, boss, fault):  # noqa: F811
    running = nozzle_waits(port, boss, tmp_path, power=0.09)
    wait_for(lambda: running.phase() == P.WARMING[P.BED])
    if fault == "hood":
        port.printer.hood_up()
    elif fault == "cable":
        port.unplug()
    else:
        port.printer.bed.unplugged = True
    ending = running.wait()
    assert ending.kind == P.FAILED
    if fault == "cable":                        # the heat can only go off once it is back
        assert not ending.heaters_off and "POWER SWITCH" in ending.detail
        port.plug_in()
        wait_for(lambda: boss.last_stop.heaters_off)
    assert port.printer.nozzle.target == port.printer.bed.target == 0
    assert "M104 S190" not in map(plain, port.printer.executed)


def test_a_bed_that_never_gets_warm_names_the_chosen_temperature(
        tmp_path, port, boss, monkeypatch):  # noqa: F811
    monkeypatch.setitem(boss.gate.limits.watchdog, "unused_minutes", 2)
    ending = nozzle_waits(port, boss, tmp_path, temp=20, power=0.06).wait()
    assert ending.kind == P.FAILED and ending.heaters_off
    assert re.search(r"The bed did not reach 50 C and stay there in 2 minutes. The last reading was "
                     r"\d\d C\.", ending.detail)
    assert "M104 S190" not in map(plain, port.printer.executed)
    assert port.printer.nozzle.target == port.printer.bed.target == 0


@pytest.mark.parametrize("command", RAISED[2:5:2])
@pytest.mark.parametrize("how", ["stop", "cancel"])
def test_stopping_on_the_way_up(tmp_path, port, boss, command, how):  # noqa: F811
    running = Running(boss, job_from(tmp_path, FILE))
    wait_for(lambda: command in map(plain, port.printer.executed))
    if how == "cancel":
        running.run.cancel()
        assert running.wait().kind == P.CANCELLED
        assert carried_out(port.printer)[-len(CLOSING):] == CLOSING and port.printer.actual["Z"] == BED_BOTTOM
    else:
        assert boss.stop().heaters_off and running.wait().kind == P.STOPPED
        assert "G28 Z" not in carried_out(port.printer) and port.printer.actual["Z"] < 125
    assert port.printer.nozzle.target == port.printer.bed.target == 0


# ---- the end --------------------------------------------------------------------
def test_a_finished_print_ends_with_the_bed_at_the_bottom(tmp_path, port, boss):  # noqa: F811
    assert Running(boss, job_from(tmp_path, FILE)).wait().kind == P.FINISHED
    ran = carried_out(port.printer)
    at = ran.index("G28 Z")
    assert ran[at - 6:at + 5] == ["G1 Z5 F150", "G90", "G28 X Y", "M84", *CLOSING]
    assert port.printer.actual["Z"] == BED_BOTTOM and not port.printer.motors_on
    assert port.printer.actual["Y"] == 135
    assert port.printer.nozzle.target == port.printer.bed.target == 0


def last_homing(port):  # noqa: F811
    wait_for(lambda: "G28 Z" in map(plain, port.printer.executed))


def test_stop_during_the_last_homing(tmp_path, port, boss):  # noqa: F811
    results = []
    stop = threading.Thread(target=lambda: results.append(boss.stop()))
    running = Running(boss, job_from(tmp_path, FILE))
    last_homing(port)
    at_real_speed(port, stop.start, SPEED)
    stop.join(30)
    result = results[0]
    assert result.heaters_off and result.how == "restarted"
    assert running.wait().kind == P.STOPPED
    where = port.printer.actual["Z"]
    time.sleep(0.3)
    assert where < BED_BOTTOM and port.printer.actual["Z"] == where


def test_a_printer_that_goes_silent_during_the_last_homing(tmp_path, port, boss):  # noqa: F811
    running = Running(boss, job_from(tmp_path, FILE))
    last_homing(port)
    began = boss.clock()
    port.printer.hood_up()
    with port.lock:
        port.printer._program = iter(lambda: None, 1)
    ending = running.wait()
    assert ending.kind == P.FAILED and "answering" in ending.detail
    assert port.printer.nozzle.target == 0 and boss.clock() - began < 160


def test_a_fault_moves_nothing(tmp_path, port, boss):  # noqa: F811
    job = job_from(tmp_path, FILE)
    steps = list(job.steps)
    steps.insert(60, P.Step(60, "M104 S250"))
    assert Running(boss, replace(job, steps=tuple(steps))).wait().kind == P.FAILED
    assert "G28 Z" not in map(plain, port.printer.executed)


def test_a_part_as_tall_as_the_printer_is_not_moved(tmp_path, port, boss, monkeypatch):  # noqa: F811
    """Homing ends by coming up 2 mm from the switch."""
    job = job_from(tmp_path, FILE)
    tall = replace(job.check.summary, size=(20, 20, boss.gate.limits.z_bottom - 2))
    job = replace(job, check=replace(job.check, summary=tall))
    assert Running(boss, job).wait().kind == P.FINISHED
    assert "G28 Z" not in map(plain, port.printer.executed)
    assert not port.printer.motors_on and port.printer.nozzle.target == 0


def test_what_the_panel_says():
    from vector3.panels.printing import raising_left
    assert "About 50 seconds" in raising_left(47.5) and "About 10 seconds" in raising_left(2)
    assert re.search("About 10 seconds", raising_left(None))
