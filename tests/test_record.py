"""Each print is kept by itself, and keeping it never holds up the print or Stop."""
import json
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from app_helpers import run_until
from PySide6.QtWidgets import QApplication
from test_bed_height import PRINTER
from test_printjob import BODY, END, SPEED, START, boss, job_from, port  # noqa: F401  (fixtures)

from vector3 import chosen, filament_left, past_prints, ports, record
from vector3 import printjob as P


@pytest.fixture(autouse=True)
def app_just_opened():
    past_prints._aside.clear()       # counted for as long as the app is open


@pytest.fixture
def recorder():
    QApplication.instance() or QApplication([])
    made = record.Recorder()
    made.start()
    yield made
    made.finish(5)


@pytest.fixture
def stuck(monkeypatch):
    """A disk that does not answer until it is let go."""
    let_go = threading.Event()
    for name in ("begin", "add", "read", "note"):
        real = getattr(past_prints, name)
        monkeypatch.setattr(past_prints, name,
                            lambda *a, real=real, **k: (let_go.wait(30), real(*a, **k))[1])
    yield let_go
    let_go.set()


@pytest.fixture
def real(monkeypatch):
    """The recorder takes the pretend printer for a real one. Nothing else does."""
    ports.remember(PRINTER)
    monkeypatch.setattr(record, "ports", SimpleNamespace(is_real=lambda _: True))
    filament_left._missed.clear()
    filament_left._now.clear()
    filament_left.new_spool("PLA", 100)


class Going:
    """A print on a thread of its own, recorded as the Print page does it."""

    def __init__(self, recorder, boss, job, warnings_accepted=True):  # noqa: F811
        self.kept, self.news, self.ending, self.error = [], [], None, None
        clock = lambda: time.monotonic() * SPEED  # noqa: E731
        self.record = record.Record(recorder, job, boss.port, self.kept.append, clock)
        self.run = P.PrintRun(boss, job, warnings_accepted, clock=clock, on_progress=self._progress)
        self.thread = threading.Thread(target=self._work)
        self.thread.start()

    def _progress(self, progress):
        self.record.noticed(progress)
        self.news.append(progress.phase)

    def _work(self):
        try:
            self.ending = self.record.run(self.run)
        except P.Refused as why:
            self.error = why

    def end(self):
        run_until(lambda: not self.thread.is_alive(), 40)
        return self.ending


def only():
    (one,), unreadable = past_prints.read()
    assert not unreadable
    return one


def test_a_finished_print_with_everything_about_it(recorder, boss, tmp_path):  # noqa: F811
    job = job_from(tmp_path)
    going = Going(recorder, boss, job)
    run_until(lambda: recorder.now)
    assert only().key == recorder.now and only().ended == past_prints.NOT_KNOWN     # while it prints
    assert going.end().kind == P.FINISHED
    run_until(lambda: going.kept)
    one = only()
    assert going.kept == [one.key] and recorder.now == ""
    assert (one.file, one.printer, one.ended) == ("part.gcode", "Pretend printer", "finished")
    summary = job.check.summary
    assert (one.nozzle, one.bed) == (max(summary.nozzle_temps), max(summary.bed_temps))
    assert one.bed_height == (job.height.used or job.height.sliced)
    assert one.filament_mm == pytest.approx(summary.filament_mm) and one.filament_mm > 0 and one.taken > 5
    assert one.plastic == "PLA"


@pytest.mark.parametrize("how, kind", [("cancel", P.CANCELLED), ("stop", P.STOPPED),
                                       ("cable", P.FAILED)])
def test_a_print_that_did_not_finish(recorder, boss, port, tmp_path, how, kind):  # noqa: F811
    going = Going(recorder, boss, job_from(tmp_path))
    run_until(lambda: going.run.fed_mm > 0, 30)
    if how == "cancel":
        going.run.cancel()
    elif how == "stop":
        boss.stop()
    else:
        port.unplug()
    assert going.end().kind == kind
    run_until(lambda: going.kept)
    assert only().ended == kind and only().plastic == "PLA"
    assert 0 < only().filament_mm == going.run.fed_mm < going.run.job.check.summary.filament_mm
    assert only().reason == going.ending.reason
    assert bool(only().reason) == (how != "cancel")


@pytest.mark.parametrize("stops, kept", [
    ([(record.CLOSING, True)], "closed"), ([(record.CLOSING, False)], P.FAILED),
    ([("The nozzle is too hot.", True), (record.CLOSING, True)], P.FAILED),
    ([(record.CLOSING, True), ("Something else.", True)], "closed"), ([], P.FAILED),
    ([("Stopped by you.", False), ("The nozzle is too hot.", False)], P.FAILED),
    ([("The nozzle is too hot.", False), ("Stopped by you.", False)], P.FAILED)])
def test_the_first_stop_says_why_the_print_ended(recorder, tmp_path, pretended, stops, kept):
    made, went = record.Record(recorder, job_from(tmp_path), pretended), []
    made._on_kept = went.append

    class Run:
        fed_mm = 0.0

        def run(self):
            made.noticed()
            for stop in stops:
                made.stopping(*stop)
            return P.Ending(P.FAILED, "", "", True, reason="The first one.")
    assert made.run(Run()).kind == P.FAILED         # the Print page is told what it always was
    run_until(lambda: went)
    assert only().ended == kept
    assert only().reason == ("" if kept == "closed" else "The first one.")


def test_a_refused_print_is_no_print(recorder, boss, tmp_path):  # noqa: F811
    going = Going(recorder, boss, job_from(tmp_path), warnings_accepted=False)
    going.end()
    assert going.error is not None
    recorder.finish(5)
    assert past_prints.read() == ([], 0) and not going.kept


def test_a_stuck_disk_holds_up_nothing(recorder, stuck, boss, tmp_path):  # noqa: F811
    going = Going(recorder, boss, job_from(tmp_path))
    assert going.end().kind == P.FINISHED           # all the way, and nothing is kept yet
    assert not going.kept and not list(past_prints.FOLDER.glob("*"))
    began = time.monotonic()
    assert recorder.finish(0.3) is False            # closing waits a moment, and no longer
    assert time.monotonic() - began < 1.5
    stuck.set()
    run_until(lambda: going.kept)                   # the disk is back before the app is gone
    assert only().ended == P.FINISHED


def test_stop_is_as_quick_with_a_stuck_disk(recorder, stuck, boss, tmp_path):  # noqa: F811
    going = Going(recorder, boss, job_from(tmp_path))
    run_until(lambda: P.PRINTING in going.news, 30)
    began = time.monotonic()
    boss.stop()
    assert time.monotonic() - began < 10 and boss.last_stop.heaters_off
    assert going.end().kind == P.STOPPED


@pytest.mark.parametrize("broken", ["raises", "cannot keep it"])
def test_what_cannot_be_kept_is_told_and_no_more(recorder, boss, tmp_path, monkeypatch, broken):  # noqa: F811
    def fail(**_):
        if broken == "raises":
            raise RuntimeError("broken on purpose")
        return ""
    monkeypatch.setattr(past_prints, "begin", fail)
    monkeypatch.setattr(past_prints, "add", fail)
    going = Going(recorder, boss, job_from(tmp_path))
    assert going.end().kind == P.FINISHED
    run_until(lambda: going.kept)
    assert going.kept == [""]


def test_a_print_cut_off_by_the_app_dying(tmp_path):
    """In a program of its own, which ends in the middle as if it had crashed."""
    (tmp_path / "part.gcode").write_text(START + BODY + END)
    program = """
import os, sys, time
from types import SimpleNamespace as S
from PySide6.QtCore import QCoreApplication
app = QCoreApplication([])
from vector3 import pretend, printjob, record
pretend.add("/tmp/pretend", "")
recorder = record.Recorder(); recorder.start()
made = record.Record(recorder, printjob.load(sys.argv[1], "PLA"), "/tmp/pretend")
class Run:
    def run(self):
        made.noticed()
        end = time.monotonic() + 10
        while not recorder.now and time.monotonic() < end:
            time.sleep(0.01)
        os._exit(9 if recorder.now else 1)
made.run(Run())
"""
    done = subprocess.run([sys.executable, "-c", program, str(tmp_path / "part.gcode")],
                          cwd=Path(__file__).parents[1], timeout=60)
    assert done.returncode == 9
    assert only().ended == past_prints.NOT_KNOWN and only().file == "part.gcode"


def test_the_list_comes_after_every_change(recorder):
    lists = []
    recorder.listed.connect(lists.append)
    recorder.read()
    run_until(lambda: lists)
    assert lists[-1] == ([], 0)
    recorder.do(lambda: past_prints.begin(file="a.gcode", printer="p", nozzle=190, bed=50,
                                          start=record.dt.datetime.now(), bed_height=133.0))
    run_until(lambda: lists[-1].prints)
    recorder.delete(lists[-1].prints[0].key)
    run_until(lambda: not lists[-1].prints)


@pytest.mark.parametrize("found_by_reading, left, said", [(True, 0, 3), (False, 0, 3), (True, 2, 5)])
def test_a_damaged_print_is_counted_once(monkeypatch, found_by_reading, left, said):
    """`left` could not be put aside, so each read() finds those again."""
    aside = [2 if found_by_reading else 3]

    def read():
        new = 1 if found_by_reading else 0
        aside[0] += new
        return past_prints.Past([], new + left)
    monkeypatch.setattr(past_prints, "put_aside", lambda: aside[0])
    monkeypatch.setattr(past_prints, "read", read)
    assert record._read().damaged == said


def test_the_name_of_the_printer(monkeypatch, pretended):
    assert record.printer_name(pretended) == "Pretend printer"
    monkeypatch.setattr(record.ports, "is_real", lambda port: True)
    assert record.printer_name("any") == "Not known"
    chosen.write_choice(chosen.Device("/dev/cu.test", "TEST", 1, 2, "Test chip"))
    assert record.printer_name("any") == "Test chip (test)"


# ---- the filament that a print used (B96) ----------------------------------------------------------
@pytest.mark.parametrize("how", ["finished", "cancel", "stop", "cable", "before any plastic", "closing"])
def test_what_was_pushed_out_comes_off_once(recorder, real, boss, port, tmp_path, how):  # noqa: F811
    going = Going(recorder, boss, job_from(tmp_path))
    if how == "before any plastic":
        run_until(lambda: P.GETTING_READY in going.news, 30)
        boss.stop()
    elif how != "finished":
        run_until(lambda: going.run.fed_mm > 2, 30)
        {"cancel": going.run.cancel, "stop": boss.stop, "cable": port.unplug, "closing": boss.close}[how]()
    going.end()
    run_until(lambda: going.kept)
    recorder.read()
    run_until(lambda: recorder.spools.get("PLA") == filament_left.read("PLA"))
    recorder.finish(5)
    left, fed = filament_left.read("PLA"), going.run.fed_mm
    assert left.grams == pytest.approx(100 - filament_left.grams(fed, "PLA"), abs=1e-6) and left.too_high == ""
    assert (fed == 0) == (how == "before any plastic")
    if how == "finished":
        assert fed == pytest.approx(going.run.job.check.summary.filament_mm)
    assert only().filament_mm == fed


def test_practice_uses_nothing(recorder, boss, tmp_path):  # noqa: F811
    filament_left.new_spool("PLA", 100)
    before = filament_left.FILE.read_bytes()
    Going(recorder, boss, job_from(tmp_path)).end()
    recorder.finish(5)
    assert filament_left.FILE.read_bytes() == before


def test_a_refused_print_uses_nothing(recorder, real, boss, tmp_path):  # noqa: F811
    Going(recorder, boss, job_from(tmp_path), warnings_accepted=False).end()
    recorder.finish(5)
    assert filament_left.read("PLA").grams == 100 and filament_left.correct("PLA", 90)


def test_the_estimate_may_be_too_high_after_the_app_was_killed(real, tmp_path):
    (tmp_path / "part.gcode").write_text(START + BODY + END)
    program = """
import os, signal, sys, time
from types import SimpleNamespace as S
from PySide6.QtCore import QCoreApplication
app = QCoreApplication([])
from vector3 import printjob, record
record.ports = S(is_real=lambda _: True)
recorder = record.Recorder(); recorder.start()
made = record.Record(recorder, printjob.load(sys.argv[1], "PLA"), "/tmp/pretend")
class Run:
    fed_mm = 40.0
    def run(self):
        made.noticed()
        end = time.monotonic() + 10
        while not recorder.now and time.monotonic() < end:
            time.sleep(0.01)
        os.kill(os.getpid(), signal.SIGKILL)
made.run(Run())
"""
    done = subprocess.run([sys.executable, "-c", program, str(tmp_path / "part.gcode")],
                          cwd=Path(__file__).parents[1], timeout=60)
    def in_the_file():
        kept = json.loads(filament_left.FILE.read_text())
        return bool(kept["going"]), kept["spools"]["PLA"]["too_high"]
    assert done.returncode == -9 and in_the_file() == (True, "")
    QApplication.instance() or QApplication([])
    opened, heard = record.Recorder(), []
    opened.left.connect(heard.append)
    opened.start()
    opened.read()
    run_until(lambda: heard)
    opened.finish(5)
    assert heard[0]["PLA"].too_high == filament_left.DIED and heard[0]["PLA"].grams == 100
    assert in_the_file() == (False, filament_left.DIED)     # and it stays
