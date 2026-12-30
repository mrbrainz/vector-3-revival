"""Only one long job has the printer at a time, and it is always let go again."""
import threading
import time
from types import SimpleNamespace

import pytest
from app_helpers import asked, carry_on, carry_on_shown, go, heat, printer, run_until, time_to_cool
from test_bed_height import files  # noqa: F401  (temporary copies of everything saved)
from test_printjob import BODY, END, START

from vector3 import link as L
from vector3 import places
from vector3.gate import Refused
from vector3.panels import filament as F

SPEED = 25
PAPER, FILAMENT, PRINT = "The paper test", "The filament change", "The print"
JOBS = [PAPER, FILAMENT, PRINT]


# ---- the claim itself --------------------------------------------------------
def worker_is_free(worker):
    return worker._claim is None and not worker.in_the_way() and not worker._doing


def idle(worker):
    run_until(lambda: not worker._doing and not worker._jobs)


def in_the_middle(connected, state):
    """A claim that waits for a person ("idle"), or with work going on ("running")."""
    worker, go = connected.worker, threading.Event()
    idle(worker)
    claim = worker.claim("The test job")
    job = None
    if state == "running":
        job = claim.submit(lambda _: go.wait(10), "Testing")
        run_until(lambda: worker.doing == "Testing")
    return SimpleNamespace(worker=worker, claim=claim, go=go, job=job)


def connect_again(window):
    panel = window.connection
    go(window, places.PRINTER)
    run_until(lambda: panel.button.isVisible() and panel.button.isEnabled(), limit=20)
    panel.button.click()
    run_until(lambda: panel.heading.text() in ("Connected", "Could not connect"), limit=20)
    assert panel.heading.text() == "Connected", panel.detail.text()


def test_others_are_refused_even_while_the_worker_is_idle(connected):
    it = in_the_middle(connected, "idle")
    ran = []
    job = it.worker.submit(lambda _: ran.append(1))
    assert isinstance(job.exception(0), Refused) and "The test job is using" in str(job.exception())
    assert "STOP" in connected.notice.label.text()
    assert it.worker.claim("Another") is None
    mine = it.claim.submit(lambda _: "mine")
    run_until(mine.done)
    assert mine.result() == "mine"
    it.claim.release()
    assert worker_is_free(it.worker)
    idle(it.worker)
    assert not ran                              # refused, not kept for later
    assert it.claim.submit(lambda _: ran.append(2)).cancelled()     # it is over
    heat(connected, "M105")


def test_material_cannot_change_during_a_job(connected):
    it = in_the_middle(connected, "idle")
    assert isinstance(it.worker.choose_material("ABS").exception(0), Refused)
    assert it.worker.link.gate.material.name == "PLA"
    assert connected.material.buttons["PLA"].isChecked()
    assert not connected.material.buttons["PLA"].isEnabled()
    assert "The test job" in connected.filament.words.text()


def test_release_waits_for_the_last_work(connected):
    it = in_the_middle(connected, "running")
    second, go = it.claim.submit(lambda _: go.wait(10)), threading.Event()
    it.claim.release()
    assert "just finishing" in it.worker.in_the_way()
    assert it.claim.submit(lambda _: None).cancelled()
    it.go.set()
    run_until(it.job.done)
    assert it.worker.in_the_way() and not second.done()
    assert it.worker.submit(lambda _: None).exception(0)
    go.set()
    run_until(second.done)
    assert worker_is_free(it.worker)


@pytest.mark.parametrize("state", ["idle", "running"])
@pytest.mark.parametrize("way", ["stop", "watchdog", "restart", "cable", "close"])
def test_always_let_go(connected, way, state):
    it = in_the_middle(connected, state)
    window, worker = connected, it.worker
    waiting = it.claim.submit(lambda _: None) if state == "running" else None
    if way == "stop":
        window.stop.click()
    elif way == "watchdog":
        threading.Thread(target=worker.supervisor.stop, args=("Too hot.",)).start()
    elif way == "restart":
        with window.connection.port.lock:
            printer(window).reset()
    elif way == "cable":
        window.connection.port.unplug()
    else:
        window._close_now = lambda: None        # as if the owner kept the app open
        window.close()
    run_until(lambda: it.claim.ending, limit=20)
    if state == "running":                      # not before the work has really ended
        assert worker._claim is it.claim and worker.claim("Early") is None
        it.go.set()
        run_until(waiting.done)
    run_until(lambda: worker._claim is None)
    assert it.claim.submit(lambda _: None).cancelled()
    if way == "close":
        run_until(lambda: not worker.close_in_progress(), limit=20)
        window._closing = False
        worker.stay_open()
    if way in ("cable", "close"):
        assert worker.claim("No printer") is None
        window.connection.port.plug_in()
        connect_again(window)
    else:
        run_until(lambda: carry_on_shown(window), limit=20)
        assert worker.claim("Stopped") is None
        carry_on(window)
    idle(worker)
    again = worker.claim("The next job")
    assert again is not None
    again.release()
    assert worker_is_free(worker)
    heat(window, "M105")


def test_failed_and_cancelled_work_lets_go(connected):
    it = in_the_middle(connected, "running")

    def fail(_):
        raise ValueError("no")
    failing, unwanted = it.claim.submit(fail), it.claim.submit(lambda _: None)
    assert unwanted.cancel()                    # by whoever asked for it
    it.claim.release()
    it.go.set()
    run_until(lambda: worker_is_free(it.worker))
    assert isinstance(failing.exception(), ValueError)
    heat(connected, "M105")                     # the worker has survived it


def test_heat_off_is_let_in_whoever_has_the_printer(connected):
    old = in_the_middle(connected, "idle").claim
    old.release()
    heat(connected, "M104 S190")
    new = connected.worker.claim("The next job")
    job = old.heat_off()
    run_until(job.done)
    assert job.exception() is None and printer(connected).nozzle.target == 0
    assert connected.worker._claim is new


def test_nobody_gets_in_between(connected):
    """Many threads push work in while jobs come and go.

    All pages hear of each piece of work. Pushed in faster than they can follow, Qt never comes back
    from its events, and no time limit is ever looked at. So each time it does come back, the
    threads may push in some more."""
    worker, log, stop, may_push = connected.worker, [], threading.Event(), threading.Semaphore(0)
    number = 0

    def others():
        while not stop.is_set():
            if may_push.acquire(timeout=0.05):
                worker.submit(lambda _: log.append("other"))
                time.sleep(0.0005)

    def until(check):
        def checked():
            may_push.release(20)
            return check()
        try:
            run_until(checked)
        except AssertionError as why:
            raise AssertionError(f"{why} in job {number}. At work: {worker._doing or 'nothing'}, "
                                 f"waiting: {[job[1] for job in worker._jobs]}, has the printer: "
                                 f"{worker._claim and worker._claim.name}, done: {len(log)}") from why
    threads = [threading.Thread(target=others) for _ in range(4)]
    for thread in threads:
        thread.start()
    worker.problem.disconnect()                 # thousands of refusals
    try:
        for number in range(15):
            claim = worker.claim("The test job")
            assert claim is not None
            for _ in range(3):
                job = claim.submit(lambda _, n=number: log.append(n))
                until(job.done)
            last = claim.submit(lambda _, n=number: log.append(n))
            claim.release()
            until(last.done)
            assert worker._claim is not claim
            until(lambda: worker._claim is None)
    finally:
        stop.set()
        for thread in threads:
            thread.join()
    idle(worker)
    for number in range(15):
        first = log.index(number)
        assert log[first:first + 4] == [number] * 4
    assert log.count("other") > 40


# ---- the three long jobs ------------------------------------------------------
@pytest.fixture
def ready(connected, monkeypatch, tmp_path, files):  # noqa: F811
    """Everything can be started: cool, the bed's place known, and a file checked."""
    window = connected
    monkeypatch.setattr(type(window.printing), "clock",
                        staticmethod(lambda: time.monotonic() * SPEED))
    window.connection.port.speed = 200
    window.bed.find.click()
    run_until(lambda: window.bed.raise_.isEnabled(), limit=20)
    window.connection.port.speed = SPEED
    path = tmp_path / "part.gcode"
    path.write_text(START + BODY * 4 + END)
    window.printing.load(str(path))
    run_until(lambda: window.printing._job is not None and controls_back(window))
    window.printing.accept.click()
    window.printing.clear_bed.click()
    run_until(window.printing.print.isEnabled)
    return window


def controls(window, job=None):
    """Everything outside `job` that can heat, move or feed, or starts something that does."""
    paper, filament, printing = window.paper_test, window.filament, window.printing
    found = [window.material.buttons["PLA"], window.bed.bottom, window.bed.motors, window.bed.find,
             window.bed.raise_]
    if job != PAPER:
        found.append(paper.buttons["start"][1])
    if job != FILAMENT:
        found += [filament.load, filament.unload]
    if job != PRINT:
        found += [printing.choose, printing.print]
    return found


def controls_back(window):
    """As far as a job leaves them usable: it may leave the place unknown, or things hot."""
    return (window.material.buttons["PLA"].isEnabled() and window.bed.find.isEnabled()
            and window.filament.load.isEnabled() and window.printing.choose.isEnabled())


def start(window, job):
    """To a moment when a person is being waited for, or the printing is going on."""
    if job == PAPER:
        window.connection.port.speed = 200
        window.paper_test.buttons["start"][1].click()
        run_until(lambda: window.paper_test.page == "pencil" and not window.paper_test._moving,
                  limit=30)
    elif job == FILAMENT:
        panel = window.filament
        panel.load.click()
        panel.checked.click()
        panel.heat.click()
        run_until(lambda: panel.step == panel.READY and panel.feed.isEnabled() and panel.settled,
                  limit=20)
    else:
        printer(window).bed.temp, printer(window).nozzle.temp = 47, 55
        window.printing.print.click()
        run_until(lambda: window.printing.phase.text() == "Printing", limit=20)
    idle_or_printing = job == PRINT or not window.worker.doing
    assert idle_or_printing and window.worker._claim.name == job


def cool(window):
    with window.connection.port.lock:
        for heater in (printer(window).nozzle, printer(window).bed):
            heater.heat, heater.temp = 0, 21
    time_to_cool(window)


@pytest.mark.parametrize("job", JOBS)
def test_nothing_else_can_be_used_during_a_job(ready, job):
    window = ready
    assert all(each.isEnabled() for each in controls(window))
    start(window, job)
    run_until(lambda: not any(each.isEnabled() for each in controls(window, job)))
    if job == PRINT:                            # one strip and one sentence, in every place
        for place, words in ((places.BED, "bed is in use"), (places.FILAMENT, "nozzle is in use")):
            go(window, place)
            assert window.strip.isVisible() and words in window.strip.why.text()
            for text in (window.bed.place, window.filament.words,
                         window.paper_test.status, window.paper_test.tuned, window.setup.status):
                assert job not in text.text()
    else:
        go(window, places.BED)
        assert not window.strip.isVisible()
        assert job in window.bed.place.text()
        assert job in window.printing.why_not.text()
        if job != FILAMENT:
            assert job in window.filament.words.text()
        if job != PAPER:
            assert job in window.paper_test.status.text()
    assert window.stop.isEnabled()

    before = len(printer(window).executed)
    for each in controls(window, job):
        each.click()
    refused = [window.worker.ask(c) for c in ("M104 S200", "G28 X", "G1 E5 F60", "M140 S40")]
    refused.append(window.worker.choose_material("PLA"))
    for each in refused:
        assert isinstance(each.exception(0), Refused)
        assert f"{job} is using the printer" in str(each.exception())
    if job != PAPER:                            # even if a press got past the button
        window.paper_test._start()
        assert not window.paper_test.running
    if job != PRINT:
        window.printing._start()
        assert not window.printing.running
    assert window.worker._claim.name == job

    window.stop.click()                         # always works
    carry_on(window)
    run_until(lambda: controls_back(window), limit=20)
    assert worker_is_free(window.worker)
    assert printer(window).nozzle.target == printer(window).bed.target == 0
    late = printer(window).executed[before:]
    assert not {"M104 S200", "G28 X", "G1 E5 F60", "M140 S40"} & set(late)


@pytest.mark.parametrize("job, way", [
    (PAPER, "left"), (PAPER, "failed"), (PAPER, "hood up at the start"),
    (FILAMENT, "left"), (FILAMENT, "finished"), (FILAMENT, "failed"),
    (PRINT, "cancelled"), (PRINT, "finished"), (PRINT, "refused at the start"),
    *((job, way) for job in JOBS for way in ("restart", "cable", "close, then keep open"))])
def test_controls_come_back_however_it_ends(ready, monkeypatch, job, way):
    window, worker = ready, ready.worker
    paper, filament, printing = window.paper_test, window.filament, window.printing
    if way == "hood up at the start":
        printer(window).hood_up()
        paper.buttons["start"][1].click()
        run_until(lambda: not paper.running, limit=20)
        assert "hood" in paper.text.text()
        printer(window).close_hood()
    elif way == "refused at the start":
        monkeypatch.setattr("vector3.printjob.PrintRun._may_start",
                            lambda _: (_ for _ in ()).throw(Refused("Not now.")))
        printing.print.click()
        run_until(lambda: not printing.running)
        assert "Not now." in printing.ended_detail.text()
    else:
        start(window, job)
    if way == "left":
        (paper.leave if job == PAPER else filament.leave).click()
    elif way == "failed" and job == PAPER:
        for _ in range(4):                      # the pencil never fits: it gives up
            run_until(lambda: not paper.next.isHidden() or paper.at_answers)
            while not paper.next.isHidden():
                run_until(lambda: paper.settled)
                paper.next.click()
            run_until(lambda: paper.settled and paper.buttons["pencil_stuck"][1].isEnabled())
            paper.buttons["pencil_stuck"][1].click()
            run_until(lambda: not paper._moving)
        assert not paper.running
    elif way == "failed":
        filament.run.melt = filament.run.melt._replace(coldest=500)
        filament.feed.click()
    elif way == "finished" and job == FILAMENT:
        filament.feed.click()
        run_until(lambda: filament.step == filament.ASK)
        filament.good.click()
    elif way == "cancelled":
        printing.cancel.click()
        printing.yes.click()
    elif way == "finished":
        run_until(lambda: not printing.running, limit=60)
        assert printing.ended.text() == "The print is finished"
    elif way == "restart":
        with window.connection.port.lock:
            printer(window).reset()
        # A print notices it as well as the watchdog. Wait for both before carrying on.
        run_until(lambda: worker._claim is None and worker.link.restarts == 1
                  and worker.supervisor._restarts_seen == 1, limit=20)
        run_until(lambda: worker.link.gate.stopped and carry_on_shown(window), limit=20)
        carry_on(window)
    elif way == "cable":
        window.connection.port.unplug()
        run_until(lambda: worker._claim is None, limit=20)
        window.connection.port.speed = 50
        window.connection.port.plug_in()
        if job == PAPER:                        # cold, so nothing reconnects by itself
            connect_again(window)
        else:
            run_until(lambda: carry_on_shown(window) and not window.danger.isVisible(), limit=30)
            carry_on(window)
    elif way == "close, then keep open":
        window._patience.setInterval(100)       # says at once that it is slow
        real = worker.supervisor.close
        monkeypatch.setattr(worker.supervisor, "close", lambda: (time.sleep(0.5), real())[1])
        window.close_without_asking()
        run_until(lambda: asked(window))
        window.keep_open.click()
        run_until(lambda: not worker.close_in_progress(), limit=20)
        assert worker.link.state == L.DISCONNECTED
        run_until(lambda: not printing.running)     # a print that failed opens the Print page
        window.connection.port.speed = 50
        connect_again(window)
    run_until(lambda: worker._claim is None
              and filament.step not in (*filament.HOT, filament.COOLING), limit=30)
    if filament.step == filament.ENDED:
        filament.back.click()
    run_until(lambda: controls_back(window), limit=30)
    assert not paper.running and not printing.running and filament.step == filament.CHOOSE
    assert printer(window).nozzle.target == printer(window).bed.target == 0
    cool(window)                                # and any other job can start
    run_until(paper.buttons["start"][1].isEnabled)
    assert worker.claim("The next job") is not None


def test_leaving_the_paper_test_keeps_the_printer_until_the_bed_is_down(ready):
    window = ready
    start(window, PAPER)
    window.connection.port.speed = 10
    window.paper_test.leave.click()
    assert not window.paper_test.running
    run_until(lambda: printer(window).executed[-1] == "G28 Z")
    assert "just finishing" in window.bed.place.text() and not window.bed.find.isEnabled()
    assert window.worker.ask("M104 S190").exception(0)
    run_until(lambda: controls_back(window), limit=20)
    assert printer(window).actual["Z"] == pytest.approx(134.1) and not printer(window).motors_on


def test_filament_heat_off_is_confirmed_before_others_may_go(ready):
    window, panel = ready, ready.filament
    start(window, FILAMENT)
    go, seen = threading.Event(), []
    panel._claim.submit(lambda _: go.wait(10))
    panel.leave.click()
    assert panel.step == panel.COOLING and not window.bed.find.isEnabled()
    window.worker.claimed.connect(lambda job: seen.append((job, printer(window).nozzle.target)))
    go.set()
    run_until(lambda: panel.step == panel.ENDED)
    run_until(lambda: controls_back_after_filament(window))
    assert seen == [("", 0)]


def controls_back_after_filament(window):
    return window.bed.find.isEnabled() and window.material.buttons["PLA"].isEnabled()


def test_a_file_chosen_during_a_job_is_checked_afterwards(ready, tmp_path):
    window, panel = ready, ready.printing
    start(window, PAPER)
    path = tmp_path / "other.gcode"
    path.write_text(START + BODY + END)
    panel.load(str(path))                       # the file window was still open
    assert panel._job is None and PAPER in panel.why_not.text()
    window.paper_test.leave.click()
    run_until(lambda: panel._job is not None, limit=20)
    assert panel._job.name == "other.gcode"
