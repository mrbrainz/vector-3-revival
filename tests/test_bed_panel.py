"""Moving the bed from the window, on the pretend printer."""
import threading

import pytest
from app_helpers import heat, printer, run_until

from vector3 import bed_height, fake_printer, moves, ports
from vector3 import link as L
from vector3.fake_printer import BED_BOTTOM
from vector3.gate import Refused
from vector3.panels.bed import CLOSEST, raise_


def settle(window):
    run_until(lambda: not window.worker._doing and not window.worker._jobs and not window.bed._doing,
              limit=20)


def press(window, button):
    settle(window)                  # the window can be a moment behind the printer
    assert button.isEnabled()
    button.click()
    settle(window)


def sent(window):
    """What the printer ran, without the checks."""
    return [c for c in printer(window).executed if c not in ("M105", "M114", "G90")
            and not c.startswith("N")]


def test_everything_is_off_until_connected(window):
    bed = window.bed
    assert not any(b.isEnabled() for b in (bed.bottom, bed.motors, bed.find, bed.lower, bed.raise_))
    assert "Connect" in bed.place.text()


def test_bed_to_bottom_then_motors_off(connected):
    press(connected, connected.bed.bottom)
    assert sent(connected)[-2:] == ["G28 Z", "M84"]
    fake = printer(connected)
    assert fake.actual["Z"] == BED_BOTTOM and not fake.motors_on
    # With the motors off the bed may be moved by hand, so raising stays off.
    assert not connected.bed.raise_.isEnabled() and not connected.bed.lower.isEnabled()


def test_raising_needs_homing_first(connected):
    bed, fake = connected.bed, printer(connected)
    assert not bed.raise_.isEnabled()
    assert "does not know where the bed is" in bed.place.text()
    press(connected, bed.find)
    assert fake.motors_on and bed.raise_.isEnabled() and not bed.lower.isEnabled()
    press(connected, bed.raise_)
    assert sent(connected)[-1] == "G1 Z110.00 F150"
    assert fake.actual["Z"] == pytest.approx(BED_BOTTOM - 10)
    bed.distances[1].click()
    press(connected, bed.lower)
    assert fake.actual["Z"] == pytest.approx(BED_BOTTOM - 9)
    press(connected, bed.motors)
    assert not bed.raise_.isEnabled()


def test_labels_never_say_plus_or_minus_z(connected):
    bed = connected.bed
    assert bed.lower.text() == "Lower bed" and bed.raise_.text() == "Raise bed"


def raise_all_the_way(window):
    """Press Raise bed until no distance is allowed any more."""
    press(window, window.bed.find)
    for mm in (50, 10, 1):
        window.bed.distances[mm].click()
        while window.bed.raise_.isEnabled():
            press(window, window.bed.raise_)


@pytest.fixture
def measured():
    """Used before `connected`: the chosen printer was measured, at exactly the usual height."""
    ports.remember(ports.Device("/dev/cu.usbserial-TEST1", "TEST1", 0x0403, 0x6001, "FT232R USB UART"))
    bed_height.save(134.1, 134.1)


@pytest.mark.parametrize("bottom", [135.1, 134.1, 129.1, 125.0, 120.0])
def test_unmeasured_printer_keeps_the_bed_far_away(connected, monkeypatch, bottom):
    """120 is what the printer itself calls the bottom: the worst that seems possible."""
    monkeypatch.setattr(fake_printer, "BED_BOTTOM", bottom)
    bed, fake = connected.bed, printer(connected)
    raise_all_the_way(connected)
    most = connected.worker.limits.z_unmeasured
    assert fake.bed_crash_mm == 0
    assert fake.actual["Z"] == pytest.approx(most + bottom - 134.1, abs=1) and fake.actual["Z"] >= CLOSEST
    assert "paper test first" in bed.place.text() and "guess" in bed.place.text()
    # Neither a press that slipped through nor anything that ignores the buttons gets further.
    before = fake.actual["Z"]
    for work in (lambda p: raise_(p, 10), lambda p: moves.move_bed(p, most - 1),
                 lambda p: p.link.ask(f"G1 Z{most - 15:g} F150")):
        job = connected.worker.submit(work)
        run_until(job.done)
        assert isinstance(job.exception(), Refused) and "paper test" in str(job.exception())
    assert fake.actual["Z"] == before
    press(connected, bed.lower)
    assert fake.actual["Z"] > before


def test_stops_well_short_of_the_nozzle(measured, connected):
    bed, fake = connected.bed, printer(connected)
    press(connected, bed.find)
    bed.distances[50].click()
    press(connected, bed.raise_)
    press(connected, bed.raise_)
    assert not bed.raise_.isEnabled() and "at least 5 mm" in bed.place.text()
    bed.distances[10].click()
    while bed.raise_.isEnabled():
        press(connected, bed.raise_)
    assert CLOSEST <= fake.actual["Z"] < CLOSEST + 10
    before = fake.actual["Z"]
    job = connected.worker.submit(lambda p: raise_(p, 10))      # a press that slipped through
    run_until(job.done)
    assert isinstance(job.exception(), Refused) and fake.actual["Z"] == before


def test_a_second_click_does_nothing(connected):
    bed = connected.bed
    press(connected, bed.find)
    bed.raise_.click()
    assert not bed.raise_.isEnabled()
    bed.raise_.click()
    settle(connected)
    assert printer(connected).actual["Z"] == pytest.approx(BED_BOTTOM - 10)


def test_homing_with_heat_on_is_not_taken_for_a_fault(connected, monkeypatch):
    heat(connected, "M140 S50")
    supervisor = connected.worker.supervisor
    monkeypatch.setitem(supervisor._rules, "silence_seconds", 0.1)
    connected.connection.port.speed = 20            # homing takes over a second
    stops = []
    connected.worker.stopping.connect(stops.append)
    press(connected, connected.bed.find)
    press(connected, connected.bed.raise_)
    assert not stops and printer(connected).bed.target == 50


def test_stop_during_a_move(connected):
    bed = connected.bed
    press(connected, bed.find)
    connected.connection.port.speed = 5
    bed.distances[50].click()
    bed.raise_.click()
    run_until(lambda: printer(connected).actual["Z"] < BED_BOTTOM - 1)
    connected.connection.port.speed = 50
    connected.stop.click()
    run_until(lambda: connected.halted.isVisible(), limit=20)
    settle(connected)
    assert not bed.raise_.isEnabled() and not bed.bottom.isEnabled()
    connected.halted.button.click()
    run_until(lambda: bed.bottom.isEnabled())
    assert not bed.raise_.isEnabled()               # must be homed again


def test_hood_up_moves_nothing_later(connected):
    """With the hood up, commands wait and all run when it closes."""
    fake = printer(connected)
    press(connected, connected.bed.find)
    fake.hood_up()
    connected.bed.raise_.click()
    settle(connected)
    run_until(lambda: connected.worker.link.state == L.NOT_ANSWERING)
    run_until(lambda: not connected.bed.raise_.isEnabled())
    fake.close_hood()
    run_until(lambda: connected.worker.link.state == L.READY)
    run_until(lambda: not fake.busy)
    assert fake.actual["Z"] == BED_BOTTOM


def test_lost_position_is_noticed(connected):
    """The printer says it is somewhere else: nothing is raised."""
    press(connected, connected.bed.find)
    with connected.connection.port.lock:
        printer(connected).position["Z"] = 100.0
    connected.bed.raise_.click()
    settle(connected)
    assert "not where the app thought" in connected.notice.label.text()
    assert printer(connected).actual["Z"] == BED_BOTTOM and not connected.bed.raise_.isEnabled()


def test_jobs_never_run_in_the_window_thread(connected):
    seen = []
    real = connected.worker.supervisor.expect_busy
    connected.worker.supervisor.expect_busy = lambda s: (seen.append(threading.current_thread()), real(s))
    press(connected, connected.bed.bottom)
    assert seen and threading.main_thread() not in seen


@pytest.mark.parametrize("really", [30, 0])
def test_a_bed_higher_than_the_app_believes_is_not_given_up_on(connected, really):
    """B109: a bed that got stuck counts as at the bottom, for the app and for the printer."""
    bed, fake, port = connected.bed, printer(connected), connected.connection.port
    press(connected, bed.find)
    port.speed = 1                      # as long as it really takes
    with port.lock:
        fake.actual["Z"] = really
    before = fake.executed.count("G28 Z")
    bed.find.click()
    run_until(lambda: fake.executed.count("G28 Z") > before)
    run_until(lambda: not bed._doing and not connected.worker.doing, 60)
    assert fake.actual["Z"] == BED_BOTTOM and "Z" in connected.worker.link.gate.state.homed


def hood_up_just_before_it_moves(window, monkeypatch):
    """Until the app gives up. The command is still in the printer then."""
    link, ask = window.worker.link, window.worker.link.ask

    def hood_first(command, *rest, **more):
        if command.startswith("G28"):
            printer(window).hood_up()
        return ask(command, *rest, **more)

    monkeypatch.setattr(link, "ask", hood_first)
    monkeypatch.setattr(moves, "MARGIN", 1 - moves.WHOLE_WAY)       # give up after a second
    settle(window)
    window.bed.find.click()
    run_until(lambda: window.notice.label.text() == moves.NO_ANSWER and window.notice.isVisible(), 20)


def test_the_strip_about_the_hood_goes_once_the_bed_has_arrived(connected, monkeypatch):
    """B111. As long as the bed may still move, the warning about hands stays."""
    hood_up_just_before_it_moves(connected, monkeypatch)
    fake, notice, port = printer(connected), connected.notice, connected.connection.port
    fake.actual["Z"], port.speed = 60, 10
    fake.close_hood()
    seen = []

    def gone():
        with port.lock:
            seen.append((fake.actual["Z"], notice.isVisible()))
        return not notice.isVisible()

    run_until(gone, 20)
    assert any(60 < z < BED_BOTTOM for z, _ in seen)                # it was watched on its way
    assert all(z == BED_BOTTOM for z, shown in seen if not shown)


def test_only_that_strip_goes(connected, monkeypatch):
    hood_up_just_before_it_moves(connected, monkeypatch)
    connected.notice.say("Something else.")
    printer(connected).close_hood()
    run_until(lambda: connected.worker.link.state == L.READY)
    settle(connected)
    assert connected.notice.isVisible() and connected.notice.label.text() == "Something else."
