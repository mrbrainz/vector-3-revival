"""ABS on the Filament page (B90): its own heat, its own words, and nothing mixed up with PLA."""
import re
import time

import pytest
from app_helpers import go, printer, run_until, where
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from test_app import abs_locked      # noqa: F401  (a fixture)

from vector3 import places, plastics
from vector3.gate import Refused
from vector3.panels import filament as F
from vector3.worker import Reading


@pytest.fixture
def both(connected):
    """Connected, with PLA chosen, and ABS there to choose."""
    window = connected
    go(window, places.FILAMENT)
    run_until(window.filament.load.isEnabled)
    return window


def a_moment(seconds):
    end = time.monotonic() + seconds
    run_until(lambda: time.monotonic() >= end)


def choose(window, name):
    window.material.buttons[name].click()
    if window.material.question.isVisible():
        window.material.clean.click()
    run_until(lambda: window.filament._material == name and window.filament.load.isEnabled())


def hot(window, loading):
    panel = window.filament
    (panel.load if loading else panel.unload).click()
    panel.checked.click()
    panel.heat.click()
    run_until(lambda: printer(window).nozzle.target)     # else it is hot with no heat set
    with window.connection.port.lock:
        printer(window).nozzle.temp = panel.run.melt.coldest - 5
    run_until(lambda: panel.step == panel.READY and not panel._busy and panel.settled, limit=40)
    return panel


def sent(window, start=0):
    return [each for each in printer(window).executed[start:] if re.match(r"(M10[4679]|M140|G1 .*E)", each)]


def test_both_can_be_chosen_and_neither_is_beforehand(window):
    go(window, places.FILAMENT)
    window.connection.button.click()
    pla, other = (window.material.buttons[name] for name in ("PLA", "ABS"))
    run_until(lambda: pla.isEnabled() and other.isEnabled())
    assert not pla.isChecked() and not other.isChecked()
    assert window.material.was_it_last.isHidden() and window.material.abs_was_last.isHidden()
    assert other.text() == "ABS: nozzle up to 230 °C, bed up to 80 °C"
    run_until(lambda: window.filament.words.text() == "Choose the plastic first.")
    assert not window.filament.load.isEnabled()
    assert not any(each.isVisible() for each in window.material.notes.values())


@pytest.mark.parametrize("loading", [True, False])
@pytest.mark.parametrize("plastic, heat", [("PLA", 190), ("ABS", 225)])
def test_each_plastic_gets_its_own_heat_and_nothing_else(both, plastic, heat, loading):
    choose(both, plastic)
    before = len(printer(both).executed)
    panel = hot(both, loading)
    assert panel._nozzle >= F.MELTS[plastic].hot_enough
    panel.feed.click()
    run_until(lambda: panel.step == panel.ASK and panel.settled)
    panel.poor.click()
    run_until(lambda: panel.step == panel.ENDED, limit=20)
    assert printer(both).nozzle.target == 0
    commands = sent(both, before)
    assert [each for each in commands if "S" in each and not each.endswith("S0")] == [f"M104 S{heat}"]
    assert [each for each in commands if "E" in each] == [f"G1 E{5 if loading else -5} F60"]
    if loading:
        assert f"{plastic} should flow easily at {heat} °C" in panel.words.text()
        assert f"may not be {plastic}" in panel.words.text()
    assert "{" not in panel.words.text()
    assert both.worker.supervisor.last_stop is None         # no false alarm


def ask(window):
    """ABS is chosen, and somebody clicks PLA with the mouse."""
    choose(window, "ABS")
    material = window.material
    pla = material.buttons["PLA"]
    window._scroll.ensureWidgetVisible(pla)
    QTest.mouseClick(pla, Qt.MouseButton.LeftButton)
    assert material.question.isVisible() and not material.choice.isVisible()
    return material


@pytest.mark.parametrize("small", [False, True])
def test_the_whole_question_is_in_sight(both, small):
    if small:
        both.resize(1, 1)
    material = ask(both)
    a_moment(0.2)
    for each in (material.asking, material.stay, material.clean):
        assert where(both, both._scroll).contains(where(both, each)), each.text()


def test_going_back_to_pla_is_asked_first(both):
    window = both.worker.link.gate
    material = ask(both)
    assert material.asking.text() == "Is the ABS out of the nozzle?"
    a_moment(0.3)
    assert window.material.name == "ABS" and material.buttons["ABS"].isChecked()       # not yet
    assert both.focusWidget() is material.asking                    # neither answer is chosen
    for key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space, Qt.Key.Key_1, Qt.Key.Key_2):
        QTest.keyClick(both.focusWidget(), key)
    assert material.question.isVisible() and not window.stopped
    assert (material.stay.text(), material.clean.text()) == ("No: stay on ABS", "Yes: choose PLA")
    assert not any(each.property("role") == "main" for each in (material.stay, material.clean))
    material.stay.click()
    a_moment(0.3)
    assert material.choice.isVisible() and not material.question.isVisible()
    assert window.material.name == "ABS" and material.buttons["ABS"].isChecked()
    material.buttons["PLA"].click()
    material.clean.click()
    run_until(lambda: window.material.name == "PLA" and both.filament._material == "PLA")
    assert material.choice.isVisible() and material.buttons["PLA"].isChecked()
    assert printer(both).nozzle.target == 0


def test_from_pla_to_abs_there_is_no_question(both):
    assert not both.material.was_it_last.isVisible()
    both.material.buttons["ABS"].click()
    assert not both.material.question.isVisible()
    run_until(lambda: both.filament._material == "ABS")


@pytest.mark.parametrize("gone", ["place", "card", "stop"])
def test_leaving_the_question_keeps_abs(both, gone):
    material = ask(both)
    if gone == "place":
        go(both, places.PRINT)
        go(both, places.FILAMENT)
    elif gone == "card":
        both.filament.load.click()
        assert not material.isVisible()
        both.filament.back.click()
    else:
        both.stop.click()
        run_until(lambda: both.worker.link.gate.stopped)
        if material.question.isVisible():
            material.stay.click()
    assert material.choice.isVisible() and not material.question.isVisible()
    a_moment(0.3)
    assert both.worker.link.gate.material.name == "ABS" and material.buttons["ABS"].isChecked()


def test_abs_locked_leaves_no_word_about_it(abs_locked, window):
    assert not window.material._chosen and window.material.was_it_last.isHidden()


@pytest.mark.parametrize("loading", [True, False])
def test_the_fume_line_is_above_the_button_that_heats(both, loading):
    panel, line = both.filament, plastics.fumes("ABS")
    notes = both.material.notes
    assert line and not any(each.isVisible() for each in notes.values())
    choose(both, "ABS")
    for about in (plastics.fumes, plastics.bed):
        assert notes[about].isVisible() and notes[about].text() == about("ABS") != ""
        assert where(both, notes[about]).top() > where(both, both.material.buttons["ABS"]).bottom()
    (panel.load if loading else panel.unload).click()
    assert panel.fumes.isVisible() and panel.fumes.text() == line
    assert where(both, panel.fumes).bottom() < where(both, panel.heat).top()
    assert panel.heat.text() == "Heat the nozzle to 225 °C"
    panel.back.click()
    choose(both, "PLA")
    assert not any(each.isVisible() for each in notes.values())
    (panel.load if loading else panel.unload).click()
    assert not panel.fumes.isVisible() and panel.heat.text() == "Heat the nozzle to 190 °C"


@pytest.mark.parametrize("plastic", ["PLA", "ABS"])
def test_the_same_plastic_again_leaves_the_tick(both, plastic):
    choose(both, plastic)
    panel, told = both.filament, []
    both.worker.material_changed.connect(told.append)
    both.material.buttons[plastic].click()
    run_until(panel.load.isEnabled)
    told.clear()
    panel.load.click()
    panel.checked.click()
    both.worker.choose_material(plastic)        # as when the printer is slow to answer
    run_until(lambda: told and panel.heat.isEnabled())
    assert set(told) == {plastic} and panel.checked.isChecked()


def test_another_plastic_on_the_card_takes_the_tick_away(both):
    panel = both.filament
    panel.load.click()
    panel.checked.click()
    assert panel.heat.isEnabled()
    both.worker.choose_material("ABS")
    run_until(lambda: panel.heat.text() == "Heat the nozzle to 225 °C")
    assert panel.fumes.isVisible() and not panel.checked.isChecked() and not panel.heat.isEnabled()


@pytest.mark.parametrize("first, then", [("PLA", "ABS"), ("ABS", "PLA")])
def test_a_change_just_before_heating_heats_nothing(both, first, then):
    """The window still shows the first plastic when the button is pressed."""
    run = F.Run(True)
    run.melt = F.MELTS[first]
    choose(both, then)
    done = both.worker.submit(F.heat_work(run), "Heating the nozzle")
    run_until(done.done)
    assert isinstance(done.exception(), Refused) and "plastic was changed" in str(done.exception())
    assert printer(both).nozzle.target == 0


@pytest.mark.parametrize("first, then", [("PLA", "ABS"), ("ABS", "PLA")])
def test_a_loading_keeps_the_plastic_it_began_with(both, first, then):
    choose(both, first)
    panel = hot(both, True)
    before = len(printer(both).executed)
    panel._show_material(then)                  # nothing in the app can do this now
    run_until(lambda: panel.step == panel.ENDED, limit=20)
    assert panel.run.melt.plastic == first and "plastic was changed" in panel.words.text()
    assert set(sent(both, before)) <= {"M104 S0", "M140 S0"} and printer(both).nozzle.target == 0


def test_no_abs_is_fed_below_220(both):
    choose(both, "ABS")
    run = F.Run(True)
    run.melt = F.MELTS["ABS"]
    before = len(printer(both).executed)
    with both.connection.port.lock:
        printer(both).nozzle.temp = 219             # plenty for PLA
    done = both.worker.submit(F.feed_work(run), "Moving filament")
    run_until(done.done)
    assert "at least 220 °C" in str(done.exception())
    assert not [each for each in sent(both, before) if "E" in each]


def test_abs_begins_at_225_and_readings_that_hop_do_no_harm(both, monkeypatch):
    """The real sensor hops 220, 225, 220 up there."""
    choose(both, "ABS")
    panel = both.filament
    monkeypatch.setattr(both.connection.port, "speed", 1)
    panel.load.click()
    panel.checked.click()
    panel.heat.click()
    run_until(lambda: both.worker.link.gate.state.nozzle_target == 225 and not panel._busy)

    def read(nozzle):
        panel._show_reading(Reading(nozzle, 21, 225, 0, False))
    for nozzle in (216, 220, 221, 220):
        read(nozzle)
        assert panel.step == panel.HEATING
    read(225)
    assert panel.step == panel.READY
    for nozzle in (220, 225, 220):
        read(nozzle)
        assert panel.step == panel.READY and panel.feed.isVisible()
    panel.leave.click()
    run_until(lambda: panel.step == panel.ENDED, limit=20)
    assert printer(both).nozzle.target == 0


def test_a_nozzle_that_stays_too_cool_for_abs(both, monkeypatch):
    """The heat goes off by itself, and the page says how hot it got and what to try."""
    # The watchdog's own rule, 3 °C in 60 s, but without waiting a minute: its clock is the real one.
    monkeypatch.setitem(both.worker.limits.hot, "nozzle_rise", [3, 1])
    choose(both, "ABS")
    panel = both.filament
    # It levels off at 214. Set before the heat: a busy Mac would be too late to do it on the way up.
    nozzle = printer(both).nozzle
    shown = nozzle._shown
    monkeypatch.setattr(nozzle, "_shown", lambda: min(shown(), 214))
    panel.load.click()
    panel.checked.click()
    panel.heat.click()
    run_until(lambda: panel.step == panel.ENDED and "off" in panel.words.text(), limit=60)
    run_until(lambda: "Try once more" in panel.words.text())
    said = panel.words.text()
    assert "The nozzle only got to 214 C, not to 225 C." in said and "eaters are off" in said
    assert said.endswith("this nozzle may not get hot enough for ABS.")
    assert printer(both).nozzle.target == 0 and panel.run.feeds == 0


@pytest.mark.parametrize("plastic", ["PLA", "ABS"])
def test_heating_that_takes_too_long_says_how_hot_it_got(both, monkeypatch, plastic):
    choose(both, plastic)
    monkeypatch.setitem(F.MELTS, plastic, F.MELTS[plastic]._replace(seconds=0.6))
    both.connection.port.speed = 2
    panel = both.filament
    panel.load.click()
    panel.checked.click()
    panel.heat.click()
    run_until(lambda: panel.step == panel.ENDED, limit=20)
    assert "it only got to 2" in panel.words.text() and "The heat is off." in panel.words.text()
    assert ("Try once more" in panel.words.text()) == (plastic == "ABS")


def test_a_loose_sensor_is_not_to_be_heated_again(both):
    choose(both, "ABS")
    panel = both.filament
    panel.load.click()
    panel.checked.click()
    panel.heat.click()
    run_until(lambda: panel._nozzle > 120, limit=40)
    with both.connection.port.lock:
        printer(both).nozzle.stuck_at = 70      # it slipped out
    run_until(lambda: "Switch the printer off and let it cool" in panel.words.text(), limit=30)
    assert "until the sensor is fixed." in panel.words.text() and "Try once more" not in panel.words.text()
    assert printer(both).nozzle.target == 0


def test_a_sensor_stuck_a_little_low_gets_one_piece_of_advice(both, monkeypatch):
    """The watchdog has said it all then: this page must not add its own words about a sensor."""
    choose(both, "PLA")
    panel = both.filament
    panel.load.click()
    panel.checked.click()
    panel.heat.click()
    run_until(lambda: panel.step == panel.READY, limit=40)
    watch = both.worker.supervisor._watches[0]
    monkeypatch.setitem(watch.low, "low_seconds", 1)
    with both.connection.port.lock:
        printer(both).nozzle.stuck_at = 182
    run_until(lambda: "8 below its setting" in panel.words.text(), limit=30)
    said = panel.words.text()
    assert "do not print until you know why." in said and "The sensor may be loose or" in said
    assert "until the sensor is fixed" not in said and "Switch the printer off" not in said
    assert printer(both).nozzle.target == 0


def test_what_is_loaded_is_within_the_limits(both):
    for name, each in F.MELTS.items():
        assert each.coldest < each.hot_enough < each.heat_to <= both.worker.limits.materials[name].nozzle
    assert F.MELTS["PLA"][1:5] == (190, 187, 180, 240)      # as it always was
