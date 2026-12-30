"""How far the last print got: the truth, or that it is not known. Never a wrong place."""
import itertools
import json
import os
import random
import shutil
import signal
import subprocess
import sys
import threading
import time
from dataclasses import replace
from pathlib import Path

import pytest
from app_helpers import run_until
from test_bed_height import PRINTER
from test_printjob import (  # noqa: F401
    CUBE, END, SPEED, START, FakePort, Watched, boss, is_off, job_from, plain, port, supervise)
from test_record import Going, real, recorder  # noqa: F401

from vector3 import bed_height, chosen, filament_left, past_prints, pause, record
from vector3 import printjob as P
from vector3 import unfinished as U
from vector3.gate import Limits


def layers(heights, lines=14):
    """Each layer is some lines, with a move between them that prints nothing."""
    out, e = "", 0.0
    for z in heights:
        out += f"G1 Z{z:g} F150\n"
        for at in range(lines):
            e = round(e + 1.2, 2)
            out += f"G1 X40 Y{40 + 3 * at} F3000\nG1 X80 E{e} F1800\n"
    return out


HEIGHTS = [round(0.3 + 0.2 * at, 1) for at in range(6)]
START = START.replace("Z130", "Z134.1")     # so that both count from the bed
TEXT = START + layers(HEIGHTS) + END


@pytest.fixture(autouse=True)
def app_just_opened():
    forget_all()
    past_prints._aside.clear()


def forget_all():
    """What the app knows only while it is open."""
    U._now.clear()
    U._not_removed.clear()


def find(**more):
    return U.find("PLA", practice=True, **more)


def remembered(job, line, kind=P.STOPPED, bed=P.NOT_LOWERED, **more):
    assert U.begin("a", job, **{"practice": True, **more})
    assert U.ended("a", line, kind, bed)
    return find()


def names(practice=True):
    folder = U._folder(practice)
    return sorted(each.name for each in folder.iterdir()) if folder.exists() else []


def full_disk(*_, **_more):
    raise OSError(28, "No space left on device")


# ---- every way a print can end ---------------------------------------------------
def printed(port):  # noqa: F811
    return [plain(line) for line in port.printer.executed]


def is_true(found, port):  # noqa: F811
    """Everything before the place was really printed, and nothing much stands above it."""
    steps, done = found.job.steps, iter(printed(port))
    before = [step.command for step in steps[:found.spot.at] if step.command]
    assert all(command in done for command in before)       # in this order
    top = max(z for z, e in heights(port) if e)
    assert found.spot.gap - 0.001 <= top <= found.spot.gap + U.MOST_ABOVE + 0.001


def heights(port):  # noqa: F811
    z = 0.0
    for command in printed(port):
        if command.startswith("G1 Z"):
            z = float(command.split()[1][1:])
        yield z, command.startswith("G1 X80 E")


ENDINGS = {"cancel": (P.CANCELLED, P.LOWERED), "stop": (P.STOPPED, P.NOT_LOWERED),
           "fault": (P.FAILED, P.NOT_LOWERED), "cable": (P.FAILED, P.NOT_LOWERED),
           "closing": (past_prints.CLOSED, P.NOT_LOWERED), "finished": (P.FINISHED, P.LOWERED)}


@pytest.mark.parametrize("how", ENDINGS)
def test_after_each_ending_it_knows_the_truth(recorder, boss, port, tmp_path, how):  # noqa: F811
    going = Going(recorder, boss, job_from(tmp_path, TEXT))
    if how != "finished":
        run_until(lambda: going.run.fed_mm > 60, 30)
        assert find().why_not == U.GOING_ON
        if how == "closing":
            going.record.stopping(record.CLOSING, True)     # as the window says it
        {"cancel": going.run.cancel, "stop": boss.stop, "cable": port.unplug, "closing": boss.close,
         "fault": port.printer.unplug_nozzle}[how]()
    ending = going.end()
    run_until(lambda: going.kept)
    found, (kind, bed) = find(), ENDINGS[how]
    assert (found.kept.ended, found.kept.bed) == (kind, bed) and found.kept.line == ending.line
    assert found.kept.file == "part.gcode" and (how == "cable" or is_off(port))
    if how == "finished":
        assert found.why_not == U.DONE and found.spot is None
        return
    assert not found.why_not and found.sure and found.job.name == "part.gcode"
    is_true(found, port)


@pytest.mark.parametrize("fed", [0, 3, 20])
def test_stopped_before_there_is_a_place(recorder, boss, tmp_path, fed):  # noqa: F811
    going = Going(recorder, boss, job_from(tmp_path, TEXT))
    run_until(lambda: P.GETTING_READY in going.news and going.run.fed_mm >= fed, 30)
    boss.stop()
    going.end()
    run_until(lambda: going.kept)
    assert find().why_not in ((U.NO_PLASTIC,) if not fed else (U.TOO_EARLY,)) and find().spot is None


def test_the_app_is_killed(tmp_path):
    (tmp_path / "part.gcode").write_text(TEXT)
    program = """if True:
        import os, signal, sys, time
        sys.path.insert(0, "tests")
        from pathlib import Path
        import test_printjob as T, test_record as R
        from PySide6.QtWidgets import QApplication
        from vector3 import record, unfinished as U
        app = QApplication([])
        folder = Path(sys.argv[1])
        with T.FakePort(T.Watched(), speed=T.SPEED) as port:
            port.printer.bed.temp, port.printer.nozzle.temp = 47, 170
            boss = T.supervise(port, folder)
            boss.connect()
            made = record.Recorder()
            made.start()
            going = R.Going(made, boss, T.P.load(folder / "part.gcode", "PLA"))
            while going.run.fed_mm < 75:
                time.sleep(0.005)
            kept = U.read(True)
            (folder / "line").write_text(f"{going.run._line} {kept.line} {boss._guard.pid}")
            os.kill(os.getpid(), signal.SIGKILL)
    """
    # No pipes: the crash guard outlives the app, and would keep them open.
    done = subprocess.run([sys.executable, "-c", program, str(tmp_path)],
                          cwd=Path(__file__).parents[1], timeout=90, stdout=subprocess.DEVNULL)
    line, last, guard = map(int, (tmp_path / "line").read_text().split())
    try:
        os.kill(guard, signal.SIGKILL)      # the pretend printer is gone, so it would try for long
    except ProcessLookupError:
        pass
    assert done.returncode == -9
    found = find()
    assert (found.kept.ended, found.kept.bed, found.sure) == (U.NOT_KNOWN, U.NOT_KNOWN, False)
    assert not found.why_not and last <= found.kept.line <= line
    steps = found.job.steps
    late = sum(step.seconds for step in steps if found.kept.line < step.line <= line)
    assert late < U.EVERY + P.AHEAD + 10         # the last: this Mac may be busy, and time runs fast


# ---- the place -----------------------------------------------------------------
@pytest.mark.parametrize("text", [TEXT, None], ids=["part", "cube"])
def test_every_place_is_far_enough_back_and_not_too_low(tmp_path, text):
    job = P.load(CUBE, "PLA") if text is None else job_from(tmp_path, text)
    places = pause.find(job.steps, "PLA", Limits())
    seconds = [0, *itertools.accumulate(step.seconds for step in job.steps)]
    moves = [0, *itertools.accumulate(P._moves(step.command) for step in job.steps)]
    tops, top, z = [], 0.0, 0.0
    for step in job.steps:              # both count Z from the bed, in millimetres
        z = next((float(word[1:]) for word in step.command.split()[1:] if word[0] == "Z"), z) \
            if step.command.startswith("G1") else z
        top = max(top, z) if step.feeds else top
        tops.append(top)
    lines, found = [step.line for step in job.steps], 0
    for at in random.Random(1).sample(range(len(lines)), 40):
        spot, why_not = U._place(job.steps, places, "PLA", Limits(), lines[at])
        assert (spot is None) == bool(why_not)
        if spot:
            found += 1
            first = lines.index(lines[at])
            assert seconds[first] - seconds[spot.at] >= U.BACK_SECONDS - 1e-6
            assert moves[first] - moves[spot.at] >= U.BACK_MOVES
            assert tops[at] - spot.gap <= U.MOST_ABOVE + 0.001
            assert seconds[first] - seconds[spot.at] < 60
    assert found >= 15


def last_line(job, share):
    return job.steps[int(len(job.steps) * share)].line


def test_no_old_place_in_a_part_without_places(tmp_path):
    """Round and round and upwards without a break: only its first layers have places."""
    spiral, e = layers(HEIGHTS[:3]) + "G1 X40 Y40 F3000\n", 50.4
    for turn in range(40):
        for x, y in ((80, 40), (80, 80), (40, 80), (40, 40)):
            e = round(e + 1.2, 2)
            spiral += f"G1 X{x} Y{y} Z{0.7 + 0.2 * turn + 0.05:g} E{e} F1800\n"
    job = job_from(tmp_path, START + spiral + END)
    assert job.steps
    assert remembered(job, last_line(job, 0.75)).why_not == U.TOO_FAR


def test_a_part_that_is_too_tall_now(tmp_path):
    job = job_from(tmp_path, START + layers([0.3, 0.5, 20, 40, 60, 80, 100, 112, 112.2, 112.4]) + END)
    assert job.steps and pause.find(job.steps, "PLA", Limits()).last_too_tall > 0
    assert remembered(job, last_line(job, 0.9)).why_not == U.TOO_TALL


# ---- when it refuses ---------------------------------------------------------------
@pytest.fixture
def stopped(tmp_path):
    job = job_from(tmp_path, TEXT)
    assert not remembered(job, last_line(job, 0.7)).why_not
    return job


def change_copy(change):
    path = U._folder(True) / U.FILE
    path.write_bytes(change(path.read_bytes()))


@pytest.mark.parametrize("change", [
    lambda data: data.replace(b"G1 X80 E30.0 F1800", b"G1 X80 E30.1 F1800"),
    lambda data: data.replace(b"G1 X40 Y52 F3000\n", b"", 1),
    lambda data: data + b"; only a remark\n",
    lambda data: data[:len(data) // 2], lambda data: b"", lambda data: b"\xff\x00" * 50],
    ids=["one number", "one line gone", "a remark", "half", "empty", "rubbish"])
def test_a_copy_that_differs_is_refused(stopped, change):
    before = (U._folder(True) / U.FILE).read_bytes()
    change_copy(change)
    assert (U._folder(True) / U.FILE).read_bytes() != before
    found = find()
    assert found.why_not == U.OTHER_FILE and found.spot is None


def test_other_commands_from_the_same_file_are_refused(stopped, monkeypatch):
    """A newer app could make something else of it."""
    monkeypatch.setattr(U.printjob, "raise_early", lambda lines: (["G4 P1\n", *lines], None))
    assert find().why_not == U.OTHER_FILE


def test_the_copy_is_what_was_read_and_not_what_is_there_now(tmp_path):
    job = job_from(tmp_path, TEXT)
    (tmp_path / "part.gcode").write_text("; sliced again")
    assert not remembered(job, last_line(job, 0.7)).why_not


def test_another_plastic(stopped):
    assert U.find("ABS", practice=True).why_not == U.OTHER_PLASTIC.format("PLA", "ABS")
    assert U.find(None, practice=True).why_not == U.OTHER_PLASTIC.format("PLA", "nothing")


def test_another_bed_height(stopped):
    chosen.write_choice(PRINTER)
    usual = Limits().usual_z_bottom
    bed_height.save(usual - 0.4, usual)
    found = find(limits=Limits())
    assert found.why_not == U.OTHER_HEIGHT and found.spot is None


@pytest.mark.parametrize("was, now, ok", [("a", "a", True), ("a", "b", False), ("", "", False),
                                          ("a", "", False), ("", "a", False)])
def test_only_on_the_same_printer(tmp_path, was, now, ok):
    job = job_from(tmp_path, TEXT)
    remembered(job, last_line(job, 0.7), printer=was, practice=False)
    assert (U.find("PLA", now).why_not == "") == ok
    assert ok or U.find("PLA", now).why_not == U.OTHER_PRINTER


def test_nothing_and_damaged_news(stopped):
    path = U._folder(True) / U.ABOUT
    good = path.read_text()
    kept = json.loads(good)
    for bad in ("", "{", "[]", "null", "[" * 100000, json.dumps({**kept, "line": "7"}),
                json.dumps({**kept, "more": 1}), json.dumps({**kept, "saved": True}),
                json.dumps({**kept, "z_bottom": None}), json.dumps({"line": 7}), "\ud800"):
        path.write_bytes(bad.encode("utf-8", "surrogatepass"))
        assert U.read(True) is None and find().why_not == U.NOTHING, bad[:50]
    path.write_text(json.dumps({**kept, "line": 10 ** 9}))
    assert find().why_not == U.OTHER_FILE
    path.write_text(good)
    assert not find().why_not
    (U._folder(True) / U.FILE).unlink()
    assert find().spot is None and find().why_not


# ---- only the newest print, and practice apart ---------------------------------------
def test_the_copy_goes_when_the_next_print_starts(stopped, tmp_path):
    other = job_from(tmp_path, TEXT + "; another\n")
    assert U.begin("b", other, practice=True) and names() == [U.FILE, U.ABOUT]
    assert (U._folder(True) / U.FILE).read_bytes() == other.source != stopped.source
    assert not U.sent("a", 5) and not U.ended("a", 5, P.STOPPED, P.LOWERED)     # late news of the first
    assert U.ended("b", 0, P.STOPPED, P.NOT_MOVED) and find().why_not == U.NO_PLASTIC


def test_practice_never_takes_the_place_of_a_real_print(tmp_path):
    job = job_from(tmp_path, TEXT)
    line = last_line(job, 0.7)
    remembered(job, line, printer="a", practice=False)
    assert find().why_not == U.NOTHING                          # nothing to practise with
    remembered(job, last_line(job, 0.5))
    assert U.find("PLA", "a").kept.line == line and find().kept.line != line


def test_a_real_print_is_kept_with_its_printer(recorder, real, boss, tmp_path):  # noqa: F811
    going = Going(recorder, boss, job_from(tmp_path, TEXT))
    going.end()
    run_until(lambda: going.kept)
    assert U.read(practice=False).ended == P.FINISHED and U.read(practice=True) is None


def test_which_printer(monkeypatch, pretended):
    chosen.write_choice(PRINTER)
    assert record.printer_key(pretended) == ""
    monkeypatch.setattr(record.ports, "is_real", lambda _: True)
    assert record.printer_key("/dev/cu.x") == PRINTER.key
    chosen.PRINTER_FILE.unlink()
    assert record.printer_key("/dev/cu.x") == ""


def test_a_refused_print_leaves_the_last_one(stopped, recorder, boss, tmp_path):  # noqa: F811
    going = Going(recorder, boss, job_from(tmp_path), warnings_accepted=False)
    going.end()
    recorder.finish(5)
    assert going.error is not None and not find().why_not


@pytest.mark.parametrize("broken", [past_prints, filament_left])
def test_the_print_before_is_forgotten_whatever_fails(recorder, real, boss, tmp_path,  # noqa: F811
                                                      monkeypatch, broken):
    job = job_from(tmp_path, TEXT)
    remembered(job, last_line(job, 0.7), practice=False)
    monkeypatch.setattr(broken, "begin", full_disk)
    going = Going(recorder, boss, job)
    going.end()
    run_until(lambda: going.kept)
    assert U.read().ended == P.FINISHED and U.read().name == going.record._name


def test_half_a_copy_goes_too(stopped):
    half = U._folder(True) / f".{U.FILE}.abc"
    half.write_bytes(b"G1 X1")
    assert U.begin("b", stopped, practice=True) and names() == [U.FILE, U.ABOUT]


# ---- the disk ------------------------------------------------------------------------
def test_a_full_disk_in_the_middle_leaves_no_old_news(monkeypatch, tmp_path):
    job = job_from(tmp_path, TEXT)
    assert U.begin("a", job, practice=True) and U.sent("a", last_line(job, 0.4))
    with monkeypatch.context() as full:
        full.setattr(U, "write", full_disk)
        assert not U.sent("a", last_line(job, 0.5)) and U.ABOUT not in names()
        copied = shutil.copytree(U._folder(True), tmp_path / "killed now")
        assert not (copied / U.ABOUT).exists()
    assert U.sent("a", last_line(job, 0.6)) and U.read(True).line == last_line(job, 0.6)    # room again
    with monkeypatch.context() as full:
        full.setattr(U, "write", full_disk)
        assert not U.ended("a", last_line(job, 0.7), P.STOPPED, P.NOT_LOWERED)
    assert find().why_not == U.NOTHING


@pytest.mark.parametrize("what", ["write", "_write_bytes"])
def test_a_full_disk_at_the_start_forgets_the_print_before(stopped, monkeypatch, what):
    monkeypatch.setattr(U, what, full_disk)
    assert not U.begin("b", stopped, practice=True) and find().why_not == U.NOTHING


def test_a_folder_that_removes_nothing_is_emptied(stopped, monkeypatch):
    with monkeypatch.context() as stubborn:
        stubborn.setattr(Path, "unlink", full_disk)
        assert U._remove(U._folder(True)) and names() == [U.FILE, U.ABOUT]
    forget_all()                                # the app is opened again
    assert find().why_not == U.NOTHING


def test_a_disk_that_changes_nothing_is_not_believed(stopped, monkeypatch):
    with monkeypatch.context() as stubborn:
        stubborn.setattr(Path, "unlink", full_disk)
        stubborn.setattr(Path, "write_bytes", full_disk)
        assert not U.begin("b", stopped, practice=True) and U.ABOUT in names()
        assert find().why_not == U.NOTHING
        assert not U.sent("b", 5) and U.ABOUT in names()
    assert find().why_not == U.NOTHING
    assert not U.sent("b", 6) and names() == []         # the disk works again
    forget_all()                                        # and the app is opened again
    assert find().why_not == U.NOTHING
    assert U.begin("c", stopped, practice=True) and U.read(True).name == "c"


# ---- it never disturbs the print ---------------------------------------------------------
def commands(port):  # noqa: F811
    """All of a finished print, to the motors off. Without questions, which depend on the time. Later
    the watchdog may have the printer confirm once more that the heat is off."""
    sent = [line for line in printed(port) if not line.startswith("M105")]
    return sent[:len(sent) - sent[::-1].index("M84")]


@pytest.fixture(scope="module")
def without(tmp_path_factory):
    """What is sent if nobody records anything: the print as printjob.py alone makes it."""
    folder = tmp_path_factory.mktemp("without")
    with FakePort(Watched(), speed=SPEED) as port:  # noqa: F811
        port.printer.bed.temp, port.printer.nozzle.temp = 47, 170
        boss = supervise(port, folder)  # noqa: F811
        boss.connect()
        try:
            assert P.PrintRun(boss, job_from(folder, TEXT), True, clock=boss.clock).run().kind \
                == P.FINISHED
            return commands(port)
        finally:
            boss.close()


@pytest.mark.parametrize("disk", ["good", "full", "stuck", "slow", "raises"])
def test_the_same_is_sent_whatever_the_disk_does(without, recorder, boss, port, tmp_path,  # noqa: F811
                                                 monkeypatch, disk):
    let_go, was_write = threading.Event(), U.write

    def slow(*args):
        let_go.wait(30 if disk == "stuck" else 0.6)
        was_write(*args)
    if disk == "full":
        monkeypatch.setattr(U, "write", full_disk)
        monkeypatch.setattr(U, "_write_bytes", full_disk)
    elif disk in ("stuck", "slow"):
        monkeypatch.setattr(U, "write", slow)
    elif disk == "raises":
        def broken(*_args):
            raise RuntimeError("nobody thought of this")
        for name in ("begin", "sent", "ended"):
            monkeypatch.setattr(U, name, broken)
    try:
        going = Going(recorder, boss, job_from(tmp_path, TEXT))
        most = 0
        while going.thread.is_alive():
            most = max(most, recorder._queue.qsize())
            time.sleep(0.005)
        assert going.end().kind == P.FINISHED and most <= 3
        if disk == "stuck":
            assert not going.kept
    finally:
        let_go.set()
    run_until(lambda: going.kept)
    if disk != "raises":
        assert past_prints.read().prints[0].ended == P.FINISHED
    assert commands(port) == without and len(without) > 120


def test_it_is_told_now_and_then_and_the_window_is_not(recorder, boss, tmp_path, monkeypatch):  # noqa: F811
    told, lists, real_sent = [], [], U.sent
    asked, was = [], record.Record._how_far
    monkeypatch.setattr(record.Record, "_how_far",
                        lambda self: (asked.append(self._saved_at), was(self))[1])
    monkeypatch.setattr(U, "sent", lambda name, line: (told.append(line), real_sent(name, line)))
    recorder.listed.connect(lists.append)
    going = Going(recorder, boss, job_from(tmp_path, TEXT))
    going.end()
    run_until(lambda: going.kept)
    assert told == sorted(told) and 4 <= len(told) and told[-1] > told[0]
    assert min(later - before for before, later in itertools.pairwise(asked)) >= U.EVERY
    assert len(lists) <= 3                      # it began, it ended, and what the page asks for


def test_every_line_comes_as_before(tmp_path):
    """The file is read as bytes now. Every kind of line end must still count as one."""
    path = tmp_path / "odd.gcode"
    data = TEXT.replace("\n", "\r\n", 9).encode() + b"; \xff\xfe caf\xe9\x0c\x1c \xe2\x80\xa8 x\r; end"
    path.write_bytes(data)
    with open(path, encoding="utf-8", errors="replace") as file:
        before = list(file)
    seen, real_check = [], P.check_lines
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(P, "raise_early", lambda lines: (seen.append(lines), (lines, None))[1])
        job = P.load(path, "PLA")
    assert seen[0] == before and job.source == data and real_check
    assert "source" not in repr(replace(job, steps=()))
