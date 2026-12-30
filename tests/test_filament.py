"""Guided filament loading and unloading, on the pretend printer."""
import dataclasses
import threading
import time
from pathlib import Path

import pytest
from app_helpers import asked, choose_pla, go, heat, meddle, nothing_in_it, printer, run_until, where
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QLineEdit
from test_app import abs_locked      # noqa: F401  (a fixture)

from vector3 import link as L
from vector3 import style, places
from vector3.gate import Refused
from vector3.panels import filament as F
from vector3.panels.material import MaterialPanel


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
    ready_for_an_answer(panel, panel.READY)
    return panel


def ready_for_an_answer(panel, step):
    run_until(lambda: panel.step == step and not panel._busy and panel.settled)


def feed(window):
    window.filament.feed.click()
    ready_for_an_answer(window.filament, window.filament.ASK)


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
    run_until(lambda: "Choose the plastic first." in panel.words.text())
    assert not panel.load.isEnabled() and not panel.unload.isEnabled()
    choose_pla(window)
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
    assert not panel.feed.isEnabled() and "the most" in panel.so_far.text()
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
    monkeypatch.setitem(F.MELTS, "PLA", F.MELTS["PLA"]._replace(seconds=0.6))
    connected.connection.port.speed = 2
    panel = begin(connected)
    ended(connected, "Loading stopped")
    assert "too long to heat up: it only got to" in panel.words.text() and confirmed_off(connected)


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
    # Nor is the longer wait before hands go near it: see test_hands.py.
    monkeypatch.setattr(connected.worker, "too_soon_for_hands", lambda *_: "")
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


@pytest.mark.parametrize("last, plastic, kept", [
    ("", "PLA", False), ("ABS", "PLA", False), ("PLA", "PLA", True), ("", "ABS", True)])
def test_a_plastic_chosen_in_the_same_moment_as_connect(window, last, plastic, kept):
    """B108: it was chosen for no printer, but carried out after connecting, and nobody was asked."""
    worker = window.worker
    go(window, places.FILAMENT)
    held = threading.Event()
    worker.submit(lambda _: held.wait(10), "Holding it up")
    window.connection.button.click()
    if last:
        worker.last_in.going_in(last, window.connection.port.path)
    assert worker.link.state == L.DISCONNECTED
    before = worker.which_nozzle
    done = worker.choose_material(plastic, before)      # as the click does if nothing was asked
    held.set()
    run_until(done.done)
    assert worker.link.state == L.READY
    chosen = worker.link.gate.material
    assert (chosen.name if chosen else "") == (plastic if kept else "")
    run_until(lambda: window.material.buttons["PLA"].isEnabled())
    assert window.material.buttons[plastic].isChecked() is kept
    assert window.filament.load.isEnabled() is kept
    if not kept:
        window.material.buttons["PLA"].click()
        assert not window.material.question.isHidden()


# ---- the plastic is part of the page ---------------------------------------------------
def test_the_choice_of_plastic_is_on_top_until_it_is_made(window):
    panel, material = window.filament, window.material
    pla = material.buttons["PLA"]
    go(window, places.FILAMENT)
    window.connection.button.click()
    run_until(lambda: window.worker.link.state == L.READY and not window.worker.doing)     # else it is not asked
    run_until(pla.isEnabled)
    assert pla.isVisible() and not pla.isChecked()
    assert where(window, pla).top() < where(window, panel.load).top()
    assert not panel.load.isEnabled() and window.worker.link.gate.material is None
    pla.click()
    nothing_in_it(window)
    run_until(panel.load.isEnabled)
    assert window.worker.link.gate.material.name == "PLA" and pla.isChecked() and pla.isVisible()
    run_until(lambda: where(window, panel.load).top() < where(window, pla).top())


def test_space_after_choosing_the_plastic_presses_nothing(window):
    """The choice is greyed out for a moment, which moved the keyboard to STOP."""
    pla = window.material.buttons["PLA"]
    go(window, places.FILAMENT)
    window.activateWindow()
    window.connection.button.click()
    run_until(lambda: window.worker.link.state == L.READY and not window.worker.doing)     # else it is not asked
    run_until(pla.isEnabled)
    pla.setFocus()
    QTest.mouseClick(pla, Qt.MouseButton.LeftButton)
    assert window.focusWidget() is window.material.asking
    QTest.keyClick(window.focusWidget(), Qt.Key.Key_Space)
    QTest.mouseClick(window.material.clean, Qt.MouseButton.LeftButton)
    run_until(window.filament.load.isEnabled)
    assert window.focusWidget() is window.material.heading
    QTest.keyClick(window.focusWidget(), Qt.Key.Key_Space)
    a_moment(0.2)
    assert not window.worker.link.gate.stopped and window.filament.step == window.filament.CHOOSE


def test_abs_cannot_be_chosen_by_mouse_or_key(abs_locked, connected):
    go(connected, places.FILAMENT)
    pla, locked = (connected.material.buttons[name] for name in ("PLA", "ABS"))
    run_until(lambda: pla.isChecked() and pla.isEnabled())
    assert locked.isVisible() and not locked.isEnabled() and locked.text() == "ABS: not available yet"
    assert any("has not been tested" in label.text() for label in connected.material.findChildren(QLabel))
    QTest.mouseClick(locked, Qt.MouseButton.LeftButton)
    pla.setFocus()
    for key in (Qt.Key.Key_Down, Qt.Key.Key_Space, Qt.Key.Key_1, Qt.Key.Key_2):
        QTest.keyClick(connected.focusWidget() or connected, key)
    run_until(lambda: not connected.worker.doing)
    assert connected.worker.link.gate.material.name == "PLA" and not locked.isChecked()


def test_a_plastic_unlocked_alone_can_be_chosen_but_not_loaded(connected, monkeypatch):
    """Only limits.toml decides whether it can be chosen. That is not enough to load it."""
    materials = connected.worker.limits.materials
    monkeypatch.setitem(materials, "PETG", dataclasses.replace(materials["PLA"], name="PETG"))
    choice = MaterialPanel(connected.worker)
    assert "not available" not in choice.buttons["PETG"].text() and choice.buttons["PETG"].isEnabled()
    panel = connected.filament
    go(connected, places.FILAMENT)
    run_until(panel.load.isEnabled)
    choice.buttons["PETG"].click()
    run_until(lambda: panel._material == "PETG")
    assert not panel.load.isEnabled() and not panel.unload.isEnabled()
    assert panel.words.text() == "This app cannot load PETG yet."
    panel._prepare(True)                        # even if a press got past the button
    panel.checked.setChecked(True)
    assert not panel.heat.isEnabled()
    panel._heat()
    assert panel.step == panel.PREPARE and printer(connected).nozzle.target == 0


def test_the_plastic_and_its_heat_are_written_down_once():
    source = Path(F.__file__).read_text()
    for once in ('"PLA"', '"ABS"', "190", "225", "220"):
        assert source.count(once) == 1, once


@pytest.mark.parametrize("loading", [True, False])
def test_the_next_step_is_yellow_but_no_answer_is(connected, loading):
    panel = connected.filament
    def yellow():
        return [each for each in panel.buttons if each.isVisible() and each.property("role") == "main"]
    go(connected, places.FILAMENT)
    run_until(panel.load.isEnabled)
    (panel.load if loading else panel.unload).click()
    assert yellow() == [panel.heat]
    panel.checked.setChecked(True)
    panel.heat.click()
    run_until(lambda: printer(connected).nozzle.target)     # else it is hot with no heat set
    with connected.connection.port.lock:
        printer(connected).nozzle.temp = 180
    ready_for_an_answer(panel, panel.READY)
    assert yellow() == [panel.feed]
    assert panel.feed.grab().toImage().pixelColor(12, 6).name() == style.colours()["accent"].lower()
    for key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):       # yellow is not chosen
        QTest.keyClick(connected.focusWidget() or connected, key)
    a_moment(0.2)
    assert panel.step == panel.READY and panel.run.feeds == 0
    panel.feed.click()
    assert yellow() == []
    ready_for_an_answer(panel, panel.ASK)
    assert yellow() == []
    assert panel.feed.grab().toImage().pixelColor(12, 6).name() != style.colours()["accent"].lower()
    panel.good.click()
    run_until(lambda: not connected.worker.doing)


def test_only_the_card_shows_while_loading(connected):
    panel = begin(connected)
    assert not connected.material.isVisible()
    assert not panel.load.isVisible() and panel.heading.isVisible()
    panel.leave.click()
    ended(connected, "Loading stopped")
    panel.back.click()
    assert connected.material.isVisible() and panel.load.isVisible()


# ---- the keys ----------------------------------------------------------------------------
def press(window, key, *modifiers):
    """As a person would: to whatever has the keyboard."""
    window.activateWindow()
    run_until(window.isActiveWindow)
    QTest.keyClick(window.focusWidget() or window, key, *modifiers)


def a_moment(seconds=0.3):
    later = time.monotonic() + seconds
    run_until(lambda: time.monotonic() > later)


@pytest.mark.parametrize("loading", [True, False])
def test_the_keys_press_the_answers(connected, loading):
    panel = hot(connected, loading)
    feed(connected)
    assert [each.text()[0] for each in (panel.feed, panel.good, panel.poor)] == ["1", "2", "3"]
    press(connected, Qt.Key.Key_1)
    ready_for_an_answer(panel, panel.ASK)
    assert len(moves(connected)) == 2 and panel.run.feeds == 2
    press(connected, Qt.Key.Key_2)
    ended(connected, "Loading finished" if loading else "Unloading finished")
    assert confirmed_off(connected) and len(moves(connected)) == 2


def test_key_3_stops(connected):
    panel = hot(connected)
    feed(connected)
    press(connected, Qt.Key.Key_3)
    ended(connected, "Loading stopped")
    assert "Do not try a hotter nozzle" in panel.words.text() and confirmed_off(connected)


def test_a_key_in_a_hurry_moves_nothing(connected):
    """Twice quickly, while it moves, and in the half second after the question came."""
    panel = hot(connected)
    connected.connection.port.speed = 10
    feed(connected)
    for _ in range(5):
        press(connected, Qt.Key.Key_1)
    assert panel.step == panel.FEEDING
    for key in (Qt.Key.Key_1, Qt.Key.Key_2, Qt.Key.Key_3):
        press(connected, key)
    assert panel.step == panel.FEEDING
    run_until(lambda: panel.step == panel.ASK and panel.feed.isEnabled())
    assert not panel.settled
    for key in (Qt.Key.Key_1, Qt.Key.Key_2, Qt.Key.Key_3):
        press(connected, key)
    panel.feed.click()                          # nor a click on what moves filament
    assert panel.step == panel.ASK
    a_moment()
    assert moves(connected) == ["G1 E5 F60"] * 2
    panel.leave.click()                         # but stopping always works at once
    ended(connected, "Loading stopped")


def test_a_double_click_on_the_first_push_is_one_push(connected):
    panel = hot(connected)
    QTest.mouseDClick(panel.feed, Qt.MouseButton.LeftButton)
    QTest.mouseClick(panel.feed, Qt.MouseButton.LeftButton)
    ready_for_an_answer(panel, panel.ASK)
    assert moves(connected) == ["G1 E5 F60"]


def test_stopping_works_before_the_card_has_settled(connected):
    panel = hot(connected)
    panel._since = time.monotonic() + 60
    panel.feed.click()
    assert panel.step == panel.READY
    panel.leave.click()
    ended(connected, "Loading stopped")
    assert confirmed_off(connected) and not moves(connected)


def test_a_key_held_down_counts_once(connected):
    panel = hot(connected)
    feed(connected)
    connected.activateWindow()
    run_until(connected.isActiveWindow)
    to = connected.focusWidget() or connected
    QTest.keyPress(to, Qt.Key.Key_1)
    until = time.monotonic() + 1.5              # past the next question, and past its half second
    while time.monotonic() < until:
        QApplication.sendEvent(to, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_1,
                                             Qt.KeyboardModifier.NoModifier, "1", True))
        run_until(lambda: True)
    assert panel.step == panel.ASK and len(moves(connected)) == 2


def test_keys_do_nothing_on_the_other_cards(connected):
    panel = connected.filament
    keys = (Qt.Key.Key_1, Qt.Key.Key_2, Qt.Key.Key_3, Qt.Key.Key_Space, Qt.Key.Key_Return)

    def all_of_them(step):
        ready_for_an_answer(panel, step)
        assert connected.focusWidget() is panel.heading         # and not some button
        for key in keys:
            press(connected, key)
        assert panel.step == step and not moves(connected)
    go(connected, places.FILAMENT)
    run_until(panel.load.isEnabled)
    panel.heading.setFocus()
    all_of_them(panel.CHOOSE)
    panel.load.setFocus()
    panel.load.click()
    all_of_them(panel.PREPARE)
    connected.connection.port.speed = 5
    panel.checked.click()
    panel.heat.setFocus()
    panel.heat.click()                          # heating needs a click, or its own Space
    ready_for_an_answer(panel, panel.HEATING)
    all_of_them(panel.HEATING)
    connected.connection.port.speed = 50
    all_of_them(panel.READY)
    assert printer(connected).nozzle.target == 190
    panel.leave.setFocus()
    panel.leave.click()
    ended(connected, "Loading stopped")
    all_of_them(panel.ENDED)


def test_space_after_a_push_presses_nothing(connected):
    panel = hot(connected)
    panel.feed.setFocus()
    press(connected, Qt.Key.Key_Space)          # chosen by hand, so this one counts
    ready_for_an_answer(panel, panel.ASK)
    assert len(moves(connected)) == 1
    press(connected, Qt.Key.Key_Space)
    press(connected, Qt.Key.Key_Return)
    a_moment()
    assert panel.step == panel.ASK and len(moves(connected)) == 1


@pytest.mark.parametrize("where_", ["leaving", "a field", "another key", "another window", "after stop",
                                    "the most"])
def test_when_keys_do_nothing_on_the_question(connected, monkeypatch, where_):
    panel = hot(connected)
    modifiers = [()]
    if where_ == "the most":
        monkeypatch.setattr(F, "MOST_FEEDS", 1)
    feed(connected)
    if where_ == "leaving":
        connected.places.buttons[places.PRINT].click()
        assert connected.leaving.isVisible()
    elif where_ == "a field":
        field = QLineEdit(connected)
        field.show(), field.setFocus()
    elif where_ == "another key":
        modifiers = [(each,) for each in (Qt.KeyboardModifier.ControlModifier, Qt.KeyboardModifier.AltModifier,
                                          Qt.KeyboardModifier.MetaModifier)]
    elif where_ == "another window":
        other = QLineEdit()
        other.show(), other.activateWindow()
        run_until(other.isActiveWindow)
    elif where_ == "after stop":
        connected.stop.click()
    before = len(moves(connected))
    for key in (Qt.Key.Key_1,) if where_ == "the most" else (Qt.Key.Key_1, Qt.Key.Key_2, Qt.Key.Key_3):
        for each in modifiers:
            if where_ == "another window":
                QTest.keyClick(other, key)
            else:
                press(connected, key, *each)
    if where_ == "after stop":
        ended(connected, "Loading stopped")
        run_until(lambda: confirmed_off(connected))
    else:
        assert panel.step == panel.ASK
    if where_ == "a field":
        assert field.text() == "123"
    if where_ == "leaving":                     # and once that is answered, they work again
        connected.leaving.stay.click()
        press(connected, Qt.Key.Key_1)
        run_until(lambda: len(moves(connected)) == before + 1)
        before += 1
    a_moment()
    assert len(moves(connected)) == before


def test_a_key_just_as_the_heat_goes_off_moves_nothing(connected):
    panel = hot(connected)
    feed(connected)
    panel._clock.stop()                         # the time is up, and the page has not looked yet
    panel._deadline = time.monotonic()
    press(connected, Qt.Key.Key_1)
    assert panel.step == panel.ASK
    panel._tick()
    press(connected, Qt.Key.Key_1)
    ended(connected, "Loading stopped")
    press(connected, Qt.Key.Key_1)
    a_moment()
    assert moves(connected) == ["G1 E5 F60"] and confirmed_off(connected)


# ---- how the cards look --------------------------------------------------------------------
@pytest.mark.parametrize("loading", [True, False])
@pytest.mark.parametrize("small", [True, False])
def test_the_time_left_and_the_answers_stay_in_their_spot(connected, loading, small):
    if small:
        connected.resize(1, 1)
    connected.connection.port.speed = 5
    panel = begin(connected, loading)
    scroll = connected._scroll.verticalScrollBar()
    spots = []

    def look(step):
        run_until(lambda: panel.step == step)
        a_moment(0.05)
        time_left = where(connected, panel.time_left)
        assert panel.time_left.isVisible() and "by itself" in panel.time_left.text()
        assert where(connected, connected._scroll).contains(time_left), step
        assert panel.leave.isEnabled()
        assert where(connected, connected._scroll).contains(where(connected, panel.leave)), step
        spots.append((time_left.top() + scroll.value(),
                      [where(connected, each).top() + scroll.value()
                       for each in (panel.feed, panel.good, panel.poor, panel.leave) if each.isVisible()]))
    look(panel.HEATING)
    with connected.connection.port.lock:
        printer(connected).nozzle.temp = 180
    ready_for_an_answer(panel, panel.READY)
    look(panel.READY)
    for _ in range(2):
        panel.feed.click()
        look(panel.FEEDING)
        ready_for_an_answer(panel, panel.ASK)
        look(panel.ASK)
    assert len({top for top, _ in spots}) == 1
    assert len(spots[2][1]) == 4 and all(answers == spots[2][1] for _, answers in spots[2:])


def test_a_whole_job_sends_what_it_always_did(connected):
    begun = len(printer(connected).executed)
    panel = hot(connected)
    feed(connected)
    feed(connected)
    panel.good.click()
    ended(connected, "Loading finished")
    def sent():
        return [c for c in printer(connected).executed[begun:] if not c.startswith("M105")]
    push = ["G92 E0", "G1 E5 F60", "G4 P1", "G92 E0"]
    off = ["M104 S0", "M140 S0"]
    # The watchdog says "heaters off" once more, just after the page is done.
    run_until(lambda: sent().count("M140 S0") == 2)
    a_moment(0.3)                               # and then nothing else comes
    assert sent() == ["M107", "M104 S190", *push, *push, *off, *off]
