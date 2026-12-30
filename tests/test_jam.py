"""Clearing a jam, step by step, on the pretend printer. No page: the job itself."""
import threading
import time

import pytest
from app_helpers import carry_on, choose_pla, meddle, printer, run_until

from vector3 import jam, places
from vector3 import link as L
from vector3.jam import JamJob
from vector3.panels.filament import MELTS

J = JamJob


@pytest.fixture
def make(connected):
    """A job with a plastic chosen, on a printer with a jam."""
    window = connected
    window.places.buttons[places.FILAMENT].click()

    def made(plastic="PLA", **stuck):
        choose_pla(window) if plastic == "PLA" else None
        if plastic != "PLA":
            run_until(window.material.buttons[plastic].isEnabled)
            window.material.buttons[plastic].click()
        run_until(lambda: (window.worker.link.gate.material or 0) and not window.worker._doing)
        job = JamJob(window.worker, window)
        job.window, job.seen = window, []
        job.changed.connect(lambda: job.seen[-1:] == [job.step] or job.seen.append(job.step))
        with window.connection.port.lock:
            printer(window).jam_up(**({"mm": 5, "dirty": 7} | stuck))
        run_until(lambda: job.nozzle is not None and not job._busy)
        assert job.why_no_try() == ""
        return job
    yield made


def fake(job):
    return printer(job.window)


def is_at(job, step, limit=20):
    run_until(lambda: job.step == step and not job._busy and job.settled, limit)


def warm(job, to):
    """Saves some seconds."""
    with job.window.connection.port.lock:
        nozzle = fake(job).nozzle
        nozzle.temp, nozzle.heat, nozzle.arriving = to, 0.0, 0.0    # else it goes on rising


def started(job):
    job.start_try()
    assert job.step == J.HEATING and job.hot
    run_until(lambda: fake(job).nozzle.target == 225)
    warm(job, 205)
    is_at(job, J.READY)
    return job


def push(job):
    run_until(lambda: job.can_push and job.settled)
    before = job.step
    job.push()
    assert job.step in (J.PUSHING, J.TEST_PUSHING)
    run_until(lambda: not job.step.endswith("pushing"))
    after = {J.READY: J.DID_IT_COME, J.TEST_READY: J.IS_IT_SMOOTH}.get(before, before)
    assert job.step == after or job.step not in J.HOT
    is_at(job, job.step)


def freed(job):
    started(job)
    while fake(job).extruded_mm == 0:
        push(job)
    job.it_came()
    assert job.step == J.IS_IT_CLEAN and job.pushes == 0 and job.pushes_left == 24
    return job


def cleaned(job):
    freed(job)
    while fake(job).comes_out != "clean":
        push(job)
    is_at(job, J.IS_IT_CLEAN)
    job.it_is_clean()
    return job


def last_test(job):
    if job.step != J.TEST_READY:
        run_until(lambda: job.step == J.COOLING)
        assert job.nozzle >= 100 and off(job) and not job.window.worker.link.gate.jam
        warm(job, 95)
        is_at(job, J.TEST_NEXT)
        job.start_test()
        run_until(lambda: fake(job).nozzle.target == 190)
        warm(job, 175)
    is_at(job, J.TEST_READY)
    return job


def off(job):
    return fake(job).nozzle.target == 0 and fake(job).bed.target == 0


def ended(job, outcome, limit=20):
    run_until(lambda: job.step == J.ENDED, limit)
    assert job.outcome == outcome
    run_until(lambda: off(job))
    run_until(lambda: job.window.worker._claim is None)
    assert not job.window.worker.link.gate.jam and not job.hot and not job.going_on


def cool(job):
    warm(job, 40)
    run_until(lambda: job.nozzle is not None and job.nozzle < 50)


def pushed(job):
    return [each for each in fake(job).executed if each.startswith("G1")]


def heats(job):
    return [each for each in fake(job).executed if each.startswith("M104") and each != "M104 S0"]


# ---- as it should go -------------------------------------------------------------
def test_a_jam_of_pla_is_cleared_and_flushed(make):
    job = cleaned(make(mm=20, dirty=65))                # as on 2026-12-23
    assert len(pushed(job)) == 29
    last_test(job)
    assert not job.window.worker.link.gate.jam          # by the usual rules
    for done in range(4):
        assert job.pushes_left == 4 - done
        job.it_is_smooth()
        assert job.hot                                  # not before all four
        push(job)
    assert job.pushes_left == 0 and not job.can_push
    job.it_is_smooth()
    ended(job, J.CLEARED)
    assert heats(job) == ["M104 S225", "M104 S190"]
    assert set(pushed(job)) == {"G1 E3 F40", "G1 E5 F60"} and pushed(job)[-4:] == ["G1 E5 F60"] * 4
    assert fake(job).cold_extrudes == fake(job).ground_mm == 0 and fake(job).comes_out == "clean"
    assert job.tries == 0 and job.what_next == ""
    assert job.window.worker.supervisor.last_stop is None       # no alarm


def test_abs_is_tested_in_the_same_heating(make):
    job = cleaned(make("ABS"))
    assert job.step == J.TEST_READY and J.COOLING not in job.seen
    for _ in range(4):
        push(job)
    job.it_is_smooth()
    ended(job, J.CLEARED)
    assert heats(job) == ["M104 S225"]


def test_the_last_test_is_as_loading_is():
    assert {name: (each.heat_to, each.hot_enough, each.coldest, each.seconds)
            for name, each in MELTS.items()} == jam.TESTS


# ---- when it does not -------------------------------------------------------------
def test_nothing_comes_out_and_after_two_tries_it_stops_for_good(make):
    job = make(mm=500)
    for number in (1, 2):
        started(job)
        assert job.tries == number
        for _ in range(8):
            push(job)
        assert job.pushes_left == 0 and job.can_push
        job.push()                                      # still nothing
        ended(job, J.NOTHING_CAME)
        assert len(pushed(job)) == 8 * number
        assert job.what_next == ("try" if number == 1 else "")
        assert ("under 50 °C" in job.why_no_try()) == (number == 1)
        cool(job)
    assert "Ask somebody" in job.why_no_try()
    job.start_try()
    assert job.step == J.ENDED and heats(job) == ["M104 S225"] * 2


def test_it_never_gets_clean(make):
    job = freed(make(dirty=500))
    for _ in range(24):
        push(job)
    job.push()
    ended(job, J.NOT_CLEAN)
    assert job.what_next == "try" and "has to come out" in job.why_no_test()


def test_a_poor_last_test_needs_another_try(make):
    job = last_test(cleaned(make()))
    push(job)
    job.it_is_poor()
    ended(job, J.POOR)
    assert job.what_next == "try" and "has to come out" in job.why_no_test()


def test_the_last_test_can_be_done_later(make):
    job = cleaned(make())
    run_until(lambda: job.step == J.COOLING)
    job.leave()
    ended(job, J.LEFT)
    assert job.what_next == "test" and "under 100 °C" in job.why_no_test()
    job.start_test()
    assert job.step == J.ENDED
    warm(job, 90)
    run_until(lambda: job.why_no_test() == "")
    job.start_test()
    run_until(lambda: fake(job).nozzle.target == 190)
    warm(job, 175)
    is_at(job, J.TEST_READY)
    assert job.tries == 1                               # not another try


@pytest.mark.parametrize("plastic, heat", [("PLA", 190), ("ABS", 225)])
def test_the_last_test_done_later_has_the_same_time_limit(make, plastic, heat):
    """The owner's 12 minutes hold for every heating of this job, also by the usual rules."""
    job = cleaned(make(plastic))
    job.leave()
    ended(job, J.LEFT)
    for _ in range(2):                                  # each time anew
        warm(job, 90)
        run_until(lambda: job.why_no_test() == "")
        job.start_test()
        assert 690 <= job._try_ends - time.monotonic() <= 705
        run_until(lambda: fake(job).nozzle.target == heat)
        assert not job.window.worker.link.gate.jam
        warm(job, heat - 15)
        is_at(job, J.TEST_READY)
        push(job)                                       # a press does not make it longer
        assert job._try_ends - time.monotonic() <= 705
        job._try_ends = time.monotonic()
        ended(job, J.TIME_UP)
        assert job._try_ends is None and job.tries == 1 and job.what_next == "test"


def test_a_nozzle_a_little_too_cool_only_has_to_wait(make):
    job = started(make())
    fake(job).nozzle.stuck_at = 219                     # 220 is needed for the first pushes
    run_until(lambda: job.nozzle == 219)
    assert not job.can_push and job.step == J.READY
    job.nozzle = 225                                    # a reading that is just too old
    job.push()
    run_until(lambda: job.step == J.READY and not job._busy)
    assert not pushed(job) and job.pushes == 0 and fake(job).nozzle.target == 225
    fake(job).nozzle.stuck_at = None
    push(job)
    assert pushed(job) == ["G1 E3 F40"]
    job.it_came()
    fake(job).nozzle.stuck_at = 212                     # as in the real one that ran clean
    run_until(lambda: job.nozzle == 212)
    assert job.can_push and job.coldest == 210


HOT_STEPS = {J.HEATING: lambda job: job.start_try(), J.READY: started,
             J.DID_IT_COME: lambda job: push(started(job)), J.IS_IT_CLEAN: freed,
             J.TEST_READY: lambda job: last_test(cleaned(job)),
             J.IS_IT_SMOOTH: lambda job: push(last_test(cleaned(job)))}


def reach(job, step):
    HOT_STEPS[step](job)
    run_until(lambda: job.step == step and fake(job).nozzle.target > 0)


@pytest.mark.parametrize("step", [each for each in HOT_STEPS if each != J.HEATING])
def test_two_minutes_without_a_press(make, step):
    job = make()
    reach(job, step)
    assert 115 <= job.seconds_left <= 120
    job._deadline = time.monotonic() + 0.3
    ended(job, J.UNUSED)
    assert job.what_next == ("test" if step in (J.TEST_READY, J.IS_IT_SMOOTH) else "try")
    assert "M104 S0" in fake(job).executed and "M140 S0" in fake(job).executed


@pytest.mark.parametrize("step", HOT_STEPS)
@pytest.mark.parametrize("how", ["leave", "stop", "cable", "restart", "sensor", "guard", "close"])
def test_every_fault_and_every_way_out_turns_the_heat_off(make, step, how):
    job = make()
    reach(job, step)
    worker, port = job.window.worker, job.window.connection.port
    if how == "leave":
        job.leave()
    elif how == "stop":
        worker.stop_printer("Stopped by you.")
    elif how == "cable":
        port.unplug()
    elif how == "restart":
        with port.lock:
            fake(job).reset()
    elif how == "sensor":
        fake(job).unplug_nozzle()
    elif how == "guard":
        worker.supervisor._guard.kill()
    else:
        worker.close_printer()
    if how == "cable":
        run_until(lambda: job.step == J.ENDED)
        port.plug_in()
    run_until(lambda: job.step == J.ENDED and off(job), 40)
    assert job.outcome in ((J.LEFT,) if how == "leave" else (J.STOPPED, J.PROBLEM))
    assert not worker.link.gate.jam and not job.hot
    run_until(lambda: worker._claim is None)


def test_the_time_for_one_try(make):
    job = started(make())
    assert 690 <= job._try_ends - time.monotonic() <= 705       # before the watchdog's 12 minutes
    job._try_ends = time.monotonic() + 0.3
    ended(job, J.TIME_UP)
    assert job.window.worker.supervisor.last_stop is None


def test_too_slow_to_heat(make):
    job = make()
    job.start_try()
    run_until(lambda: fake(job).nozzle.target == 225)
    job._deadline = time.monotonic()
    ended(job, J.TOO_SLOW)
    assert job.what_next == "try"


def test_something_else_changes_the_heat(make):
    job = started(make())
    meddle(job.window, "M104 S190")
    ended(job, J.PROBLEM)
    assert "changed the nozzle's heat" in job.why


def test_the_printer_does_not_confirm_heat_off(make):
    job = started(make())
    fake(job).silent = True
    job.leave()
    run_until(lambda: job.step == J.ENDED, 40)
    assert job.outcome == J.STOPPED
    run_until(lambda: off(job), 60)                     # Stop restarts it
    fake(job).silent = False


# ---- who may press what, and when ---------------------------------------------------
def test_nothing_else_gets_the_printer_meanwhile(make):
    job = started(make())
    assert job.window.worker.claim("The print") is None
    job.it_came()
    assert job.step == J.READY                          # no answer to a question not asked
    push(job)
    job.it_came()
    job.it_is_clean()                                   # in a hurry: not settled yet
    assert job.step == J.IS_IT_CLEAN
    is_at(job, J.IS_IT_CLEAN)
    job.it_is_clean()
    run_until(lambda: job.step == J.COOLING)
    assert job.window.worker.claim("The print") is None         # also while it cools
    job.leave()
    run_until(lambda: job.window.worker._claim is None)
    other = job.window.worker.claim("The print")
    assert other is not None
    assert "The print is using" in job.why_no_try()
    other.release()


def test_a_push_still_waiting_is_dropped_by_leaving(make):
    job, held = started(make()), threading.Event()
    job._claim.submit(lambda _: held.wait(10))
    job.push()
    assert job.step == J.PUSHING
    job.leave()
    held.set()
    ended(job, J.LEFT)
    assert pushed(job) == []


@pytest.mark.parametrize("step", [J.READY, J.TURNING_OFF])
def test_a_lost_cable_is_not_left_to_the_watchdog(make, monkeypatch, step):
    """If "heat off" got lost on the way, the app would believe that it had worked."""
    job, asked = started(make()), []
    if step == J.TURNING_OFF:
        fake(job).silent = True
        job.leave()
        assert job.step == step
    monkeypatch.setattr(job._worker, "stop_printer", asked.append)
    job._show_state(L.DISCONNECTED)
    assert asked == ["Lost the connection to the printer."]
    assert job.step == J.ENDED and job.outcome == J.STOPPED
    monkeypatch.undo()
    fake(job).silent = False
    job.window.worker.stop_printer("Stopped by you.")
    run_until(lambda: off(job))


def test_two_quick_presses_push_once(make):
    job = started(make())
    job.push()
    job.push()
    run_until(lambda: job.step == J.DID_IT_COME)
    job.push()
    assert job.step == J.DID_IT_COME                    # not settled
    assert pushed(job) == ["G1 E3 F40"]


def test_why_it_cannot_start(make, monkeypatch):
    job = make()
    warm(job, 60)
    run_until(lambda: "under 50 °C" in job.why_no_try())
    cool(job)
    monkeypatch.setattr("vector3.proof.why_not_heat", lambda *_: "Do the Stop test first.")
    assert job.why_no_try() == "Do the Stop test first."
    job.start_try()
    assert job.step == J.IDLE and job.tries == 0 and job.window.worker._claim is None


def test_leaving_before_it_was_heated_takes_the_permission_back(make):
    job = make()
    gate = job.window.worker.link.gate
    job.start_try()
    job.leave()
    ended(job, J.LEFT)
    assert not gate.jam
    cool(job)
    assert job.what_next == "try" and job.why_no_try() == ""


def test_it_starts_again_after_stop(make):
    job = started(make())
    job.window.worker.stop_printer("Stopped by you.")
    ended(job, J.STOPPED)
    run_until(lambda: "Carry on" in job.why_no_try())
    carry_on(job.window)
    cool(job)
    run_until(lambda: job.why_no_try() == "")
    started(job)
    assert job.tries == 2


def test_a_refused_heating_takes_the_permission_back(make, monkeypatch):
    job = make()
    gate, supervisor = job.window.worker.link.gate, job.window.worker.supervisor
    real = supervisor.begin_jam

    def begin():
        real()
        monkeypatch.setattr("vector3.proof.why_not_heat", lambda *_: "Do the Stop test first.")
    monkeypatch.setattr(supervisor, "begin_jam", begin)
    left = []
    real_work = jam.heat_work

    def heat_work(heating):
        work = real_work(heating)

        def watched(printer):
            try:
                work(printer)
            finally:
                left.append(gate.jam)           # before anything else is sent
        return watched
    monkeypatch.setattr(jam, "heat_work", heat_work)
    job.start_try()
    ended(job, J.PROBLEM)
    assert "Stop test" in job.why and heats(job) == [] and left == [False]


def test_another_plastic_than_when_it_was_pressed_is_not_heated(make):
    job = make()
    heating = jam._Heating("ABS", 225, True)
    done = job.window.worker.submit(jam.heat_work(heating))
    run_until(done.done)
    assert "plastic was changed" in str(done.exception())
    assert heats(job) == [] and not job.window.worker.link.gate.jam


@pytest.mark.parametrize("how", ["error", "no answer"])
def test_heat_off_not_confirmed_calls_stop(make, monkeypatch, how):
    job, asked = started(make()), []
    monkeypatch.setattr(job._worker, "stop_printer", asked.append)
    held = threading.Event()

    def heat_off(doing=""):
        def work(_):
            if how == "error":
                raise L.LinkError("The printer did not answer.")
            held.wait(10)
        return job._worker._add(work, doing, job._claim, always=True)
    monkeypatch.setattr(job._claim, "heat_off", heat_off)
    job.leave()
    if how == "no answer":
        job._deadline = time.monotonic()
    run_until(lambda: job.step == J.ENDED, 5)
    held.set()
    assert asked == ["The printer did not confirm that the heat is off."]
    assert job.outcome == J.STOPPED
    monkeypatch.undo()
    job.window.worker.stop_printer("Stopped by you.")
    run_until(lambda: off(job))


def test_an_old_press_pushes_nothing(make, monkeypatch):
    job = started(make())
    work = jam.push_work(job._heating, 3, 40, 220)
    monkeypatch.setattr(jam, "STALE_SECONDS", -1)
    done = job._claim.submit(work)
    run_until(done.done)
    assert "too long after your click" in str(done.exception()) and pushed(job) == []


def test_how_hot_each_push_needs_it(make):
    job = started(make())
    assert job.coldest == 220
    push(job)
    push(job)
    job.it_came()
    assert job.coldest == 210
    while fake(job).comes_out != "clean":
        push(job)
    is_at(job, J.IS_IT_CLEAN)
    job.it_is_clean()
    last_test(job)
    assert job.coldest == 180
    job._heating.jam = True                             # as for ABS, still in the same heating
    assert job.coldest == 210


def test_closing_ends_it_at_once(make):
    job = started(make())
    job.window.worker.close_printer()
    ended(job, J.STOPPED, limit=8)
