"""Guided filament loading and unloading, on the pretend printer."""
import threading
import time

import pytest
from app_helpers import asked, go, heat, meddle, printer, run_until

from vector3 import places
from vector3.gate import Refused
from vector3.panels import filament as F


def moves(window):
    return [c for c in printer(window).executed if c.startswith("G1")]


def heaters_off(window):
    return printer(window).nozzle.target == 0 and printer(window).bed.target == 0


def confirmed_off(window):
    """Both were really told, not just never on."""
    return heaters_off(window) and {"M104 S0", "M140 S0"} <= set(printer(window).executed)


def begin(window, loading=True):
    """As far as heating."""
    panel = window.filament
    go(window, places.FILAMENT)
    run_until(panel.load.isEnabled)
    (panel.load if loading else panel.unload).click()
    assert panel.step == panel.PREPARE and not panel.heat.isEnabled()
    panel.checked.click()
    panel.heat.click()
    assert panel.step == panel.HEATING
    run_until(lambda: printer(window).nozzle.target == 190)
    return panel


def hot(window, loading=True, head_start=True):
    panel = begin(window, loading)
    if head_start:                                      # saves a couple of seconds
        with window.connection.port.lock:
            printer(window).nozzle.temp = 180
    run_until(lambda: panel.step == panel.READY and panel.feed.isEnabled())
    return panel


def feed(window):
    window.filament.feed.click()
    run_until(lambda: window.filament.step == window.filament.ASK)


def ended(window, heading):
    panel = window.filament
    run_until(lambda: panel.step == panel.ENDED, limit=20)
    assert panel.heading.text() == heading
    assert not panel.run or panel.run.over


# ---- the normal way ----------------------------------------------------------
def test_load_from_start_to_finish(connected):
    panel = hot(connected, head_start=False)
    assert "M109" not in " ".join(printer(connected).executed)
    assert printer(connected).executed.index("M107") < printer(connected).executed.index("M104 S190")
    assert not moves(connected)                         # nothing moves without a click
    for count in (1, 2, 3):
        feed(connected)
        assert moves(connected) == ["G1 E5 F60"] * count
        assert panel.heading.text() == "Is plastic coming out?"
    assert printer(connected).extruded_mm == 15 and printer(connected).cold_extrudes == 0
    assert printer(connected).nozzle.target == 190
    panel.good.click()
    ended(connected, "Loading finished")
    assert confirmed_off(connected)
    panel.back.click()
    assert panel.step == panel.CHOOSE and panel.load.isEnabled()


def test_says_how_to_get_the_filament_in(connected):
    panel = connected.filament
    run_until(panel.load.isEnabled)
    panel.load.click()
    for word in ("slant", "straighten", "turning"):
        assert word in panel.words.text()
    panel.back.click()
    hot(connected)
    assert "from outside the lid" in panel.note.text()
    assert "not been tried" not in panel.note.text()


def test_unload_from_start_to_finish(connected):
    panel = hot(connected, loading=False)
    feed(connected)
    feed(connected)
    assert moves(connected) == ["G1 E-5 F60"] * 2 and printer(connected).extruded_mm == 0
    assert panel.heading.text() == "Is the filament free?"
    panel.good.click()
    ended(connected, "Unloading finished")
    assert confirmed_off(connected)


def test_distance_is_right_whatever_was_sent_before(connected):
    heat(connected, "G92 E37", "M83")
    hot(connected)
    feed(connected)
    meddle(connected, "M82")
    feed(connected)
    assert printer(connected).extruded_mm == 10


def test_cannot_start_until_everything_is_ready(window):
    panel = window.filament
    assert not panel.load.isEnabled() and "Connect" in panel.words.text()
    window.connection.button.click()
    run_until(lambda: "Choose PLA" in panel.words.text())
    assert not panel.load.isEnabled() and not panel.unload.isEnabled()
    window.material.buttons["PLA"].click()
    run_until(panel.load.isEnabled)
    heat(window, "M140 S50")                            # somebody else's heat
    run_until(lambda: "already on" in panel.words.text())
    assert not panel.load.isEnabled()


# ---- feeding cold, and feeding too much ------------------------------------------
def test_cannot_feed_while_still_heating(connected):
    connected.connection.port.speed = 5
    panel = begin(connected)
    assert not panel.feed.isVisible()
    panel._feed()
    assert panel.step == panel.HEATING
    # The gate would allow it, as the target is 190. The reading does not.
    done = panel._claim.submit(F.feed_work(panel.run))
    run_until(done.done)
    assert isinstance(done.exception(), Refused) and "only at" in str(done.exception())
    assert not moves(connected)


@pytest.mark.parametrize("degrees", [150, 175])         # 175 is over the gate's own minimum
def test_nozzle_gone_cold_is_refused_and_heat_goes_off(connected, degrees):
    panel = hot(connected)
    with connected.connection.port.lock:
        printer(connected).nozzle.broken = True
        printer(connected).nozzle.heat = 0
        printer(connected).nozzle.temp = degrees
        connected.connection.port.speed = 1
    panel.feed.click()
    ended(connected, "Loading stopped")
    assert "at least 180 °C" in panel.words.text()
    assert not moves(connected) and printer(connected).cold_extrudes == 0
    assert confirmed_off(connected)


def test_many_clicks_make_one_feed(connected):
    panel = hot(connected)
    connected.connection.port.speed = 10                # so that a feed takes half a second
    for _ in range(10):
        panel.feed.click()
        panel._feed()
    run_until(lambda: panel.step == panel.ASK)
    later = time.monotonic() + 0.5
    run_until(lambda: time.monotonic() > later)
    assert moves(connected) == ["G1 E5 F60"]


def test_click_that_waited_too_long_does_not_feed(connected, monkeypatch):
    monkeypatch.setattr(F, "STALE_SECONDS", 0.2)
    panel = hot(connected)
    panel._claim.submit(lambda _: time.sleep(0.5))      # gets in just before the click
    panel.feed.click()
    ended(connected, "Loading stopped")
    assert "too long after your click" in panel.words.text()
    assert not moves(connected) and confirmed_off(connected)


def test_stops_feeding_at_the_most(connected, monkeypatch):
    monkeypatch.setattr(F, "MOST_FEEDS", 2)
    panel = hot(connected)
    feed(connected)
    assert panel.feed.isEnabled()
    feed(connected)
    assert not panel.feed.isEnabled() and "the most" in panel.words.text()
    panel.poor.click()
    ended(connected, "Loading stopped")


# ---- every way out turns the heat off ------------------------------------------------
@pytest.mark.parametrize("loading", [True, False])
def test_poor_flow_means_stop_not_more_heat(connected, loading):
    panel = hot(connected, loading)
    feed(connected)
    panel.poor.click()
    ended(connected, "Loading stopped" if loading else "Unloading stopped")
    assert "Do not try a hotter nozzle" in panel.words.text()
    assert confirmed_off(connected)
    heats = [c for c in printer(connected).executed if c.startswith("M104")]
    # Never hotter. The watchdog may repeat "off", to have it confirmed.
    assert heats[0] == "M104 S190" and set(heats[1:]) == {"M104 S0"}


@pytest.mark.parametrize("step", ["heating", "ready", "feeding", "ask"])
@pytest.mark.parametrize("way", ["button", "hidden", "stop", "close"])
def test_leaving_from_any_step(connected, step, way):
    if step == "heating":
        connected.connection.port.speed = 5
        panel = begin(connected)
    else:
        panel = hot(connected)
    if step == "ask":
        feed(connected)
    if step == "feeding":
        connected.connection.port.speed = 5
        panel.feed.click()
        run_until(lambda: moves(connected))
    assert panel.step == step
    {"button": panel.leave.click, "hidden": panel.hide,
     "stop": connected.stop.click, "close": connected.close}[way]()
    if way == "close":
        run_until(lambda: not connected.isVisible(), limit=20)
    elif way == "stop":
        run_until(connected.halted.isVisible, limit=20)
        assert "Heaters are off" in panel.words.text()
    ended(connected, "Loading stopped")
    assert confirmed_off(connected)
    assert len(moves(connected)) == (step in ("feeding", "ask"))


def test_leaving_at_once_never_heats(connected):
    release = threading.Event()
    panel = connected.filament
    run_until(panel.load.isEnabled)
    panel.load.click()
    panel.checked.click()
    connected.worker.submit(lambda _: release.wait(5))
    panel.heat.click()
    panel.leave.click()
    release.set()
    ended(connected, "Loading stopped")
    assert "M104 S190" not in printer(connected).executed and confirmed_off(connected)


def test_feed_waiting_its_turn_is_dropped_on_leaving(connected):
    release = threading.Event()
    panel = hot(connected)
    panel._claim.submit(lambda _: release.wait(5))
    panel.feed.click()
    panel.leave.click()
    release.set()
    ended(connected, "Loading stopped")
    assert not moves(connected) and confirmed_off(connected)


@pytest.mark.parametrize("step", ["ready", "ask"])
def test_walking_away(connected, monkeypatch, step):
    monkeypatch.setattr(F, "WAIT_SECONDS", 1.5)
    panel = hot(connected)
    if step == "ask":
        feed(connected)
    assert panel.time_left.isVisible() and "by itself in 0:0" in panel.time_left.text()
    ended(connected, "Loading stopped")
    assert "Nobody pressed anything" in panel.words.text()
    assert confirmed_off(connected)


def test_heating_that_takes_too_long(connected, monkeypatch):
    monkeypatch.setattr(F, "HEATING_SECONDS", 0.6)
    connected.connection.port.speed = 2
    panel = begin(connected)
    ended(connected, "Loading stopped")
    assert "too long to heat" in panel.words.text() and confirmed_off(connected)


@pytest.mark.parametrize("step", ["heating", "ready", "feeding"])
def test_cable_pulled_out(connected, step):
    if step == "heating":
        connected.connection.port.speed = 5
        panel = begin(connected)
    else:
        panel = hot(connected)
    if step == "feeding":
        connected.connection.port.speed = 5
        panel.feed.click()
        run_until(lambda: moves(connected))
    connected.connection.port.unplug()
    run_until(connected.danger.isVisible, limit=20)     # the app cannot reach it: says so
    ended(connected, "Loading stopped")
    assert "POWER SWITCH" in panel.words.text()
    connected.connection.port.speed = 50
    connected.connection.port.plug_in()
    run_until(lambda: connected.halted.isVisible() and not connected.danger.isVisible(), limit=20)
    assert heaters_off(connected)
    assert not connected.worker.supervisor.danger


def test_cable_pulled_out_just_as_heat_off_is_sent(connected):
    """The app counts "heat off" as sent, though the printer never got it."""
    panel = hot(connected)
    with connected.connection.port.lock:
        printer(connected).silent = True
        panel.leave.click()
        time.sleep(0.2)
        connected.connection.port.unplug()
        printer(connected).silent = False
    assert printer(connected).nozzle.target == 190
    run_until(connected.danger.isVisible, limit=20)
    connected.connection.port.plug_in()
    run_until(lambda: connected.halted.isVisible() and not connected.danger.isVisible(), limit=20)
    ended(connected, "Loading stopped")
    assert heaters_off(connected)


@pytest.mark.parametrize("fault", ["hood up", "hung"])
def test_printer_that_does_not_answer_heat_off(connected, fault):
    panel = hot(connected)
    if fault == "hood up":
        printer(connected).hood_up()
    else:
        printer(connected).silent = True
    panel.leave.click()
    run_until(lambda: connected.halted.isVisible() or connected.danger.isVisible(), limit=30)
    if fault == "hung":
        printer(connected).silent = False
        run_until(lambda: connected.halted.isVisible() and not connected.danger.isVisible(), limit=30)
    ended(connected, "Loading stopped")
    assert heaters_off(connected)


def test_sensor_unplugged_during_a_feed(connected):
    panel = hot(connected)
    connected.connection.port.speed = 5
    panel.feed.click()
    run_until(lambda: moves(connected))
    printer(connected).unplug_nozzle()
    ended(connected, "Loading stopped")
    run_until(lambda: confirmed_off(connected))


def test_printer_restarting_by_itself(connected):
    panel = hot(connected)
    with connected.connection.port.lock:
        printer(connected).reset()
    ended(connected, "Loading stopped")
    assert heaters_off(connected)
    assert not panel.feed.isVisible()


def test_heat_changed_by_something_else(connected):
    panel = hot(connected)
    meddle(connected, "M104 S200", "M140 S40")
    ended(connected, "Loading stopped")
    assert "Something else" in panel.words.text() and confirmed_off(connected)


def test_late_answer_to_heat_off_uses_stop(connected, monkeypatch):
    monkeypatch.setattr(F, "OFF_SECONDS", 0.5)
    release = threading.Event()
    panel = hot(connected)
    panel._claim.submit(lambda _: release.wait(3))      # something else keeps the app busy
    panel.leave.click()
    run_until(connected.halted.isVisible, limit=20)
    assert not release.is_set() and confirmed_off(connected)
    release.set()
    ended(connected, "Loading stopped")


def test_app_that_could_not_close_shows_the_truth(connected):
    panel = hot(connected)
    printer(connected).silent = True
    connected.close()
    run_until(lambda: asked(connected), limit=15)
    connected.keep_open.click()
    ended(connected, "Loading stopped")
    run_until(lambda: "POWER SWITCH" in panel.words.text(), limit=15)
    run_until(lambda: not connected.worker.close_in_progress(), limit=15)
    printer(connected).silent = False
    connected.close()
    run_until(lambda: not connected.isVisible(), limit=20)
    assert heaters_off(connected)


def test_waits_until_a_warm_nozzle_has_cooled(connected, monkeypatch):
    """The real one gave no heat for half a minute from 177 C, and the watchdog stopped it."""
    # A jump to 170 C with the heat off is a fault, which is not what is tested here.
    monkeypatch.setattr("vector3.safety.HeaterWatch.check", lambda *_: None)
    panel = connected.filament
    run_until(panel.load.isEnabled)
    with connected.connection.port.lock:
        printer(connected).nozzle.temp = 170
        connected.connection.port.speed = 1
    run_until(lambda: (panel._nozzle or 0) > 150)
    panel.load.click()                                  # getting ready is fine
    panel.checked.click()
    assert not panel.heat.isEnabled() and "under 100 °C" in panel.note.text()
    panel._heat()
    assert panel.step == panel.PREPARE and printer(connected).nozzle.target == 0
    with connected.connection.port.lock:
        printer(connected).nozzle.temp = 95
    run_until(panel.heat.isEnabled)
    assert "under 100" not in panel.note.text()
