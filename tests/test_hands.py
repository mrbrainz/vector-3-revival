"""Pages that send hands to the nozzle wait until it has had time to cool, whatever its sensor says."""
import pytest
from app_helpers import choose_pla, go, heat, printer, run_until, time_to_cool, wait_reading

from vector3 import link as L
from vector3 import places
from vector3.panels.filament import BEFORE, NEEDS_TIME
from vector3.worker import FIRST_READING, MEANWHILE, NO_READING

SHORT_WHILE = "The nozzle was hot a short while ago, and a sensor can be wrong. Wait about "


def was_hot(window, target=190):
    """Set to this, off again, and the sensor says all the time that nothing is warm."""
    with window.connection.port.lock:               # first: 24 C right after 100 C is not believed
        printer(window).nozzle.stuck_at = 24
    heat(window, f"M104 S{target}")
    wait_reading(window, lambda reading: reading.nozzle_target == target)
    heat(window, "M104 S0")
    wait_reading(window, lambda reading: reading.nozzle_target == 0 and reading.nozzle == 24)


def buttons(window):
    return [window.paper_test.buttons[name][1] for name in ("start", "level")]


def before_loading(window, loading=True):
    panel = window.filament
    go(window, places.FILAMENT)
    run_until(panel.load.isEnabled)
    (panel.load if loading else panel.unload).click()
    return panel


def test_a_cold_start_is_not_held_up(connected, told):
    run_until(lambda: all(button.isEnabled() for button in buttons(connected)))
    assert connected.worker.too_soon_for_hands() == ""
    panel = before_loading(connected)
    assert panel.words.text() == BEFORE[True] and not panel.checked.isHidden()
    assert "To change the reel, count on about 20 minutes" in BEFORE[False] and not told


def test_the_bed_page_waits_and_then_comes_alive_by_itself(connected):
    panel = connected.paper_test
    was_hot(connected)
    go(connected, places.BED)
    run_until(lambda: panel.status.text() == f"{SHORT_WHILE}11 minutes more. {MEANWHILE}")
    assert not any(button.isEnabled() for button in buttons(connected))
    panel._start()                                  # even if a press got past the button
    assert not panel.running
    nozzle = connected.worker._nozzle
    nozzle.off_since -= 4 * 60
    run_until(lambda: panel.status.text() == f"{SHORT_WHILE}7 minutes more. {MEANWHILE}")
    nozzle.off_since -= 7 * 60
    run_until(lambda: all(button.isEnabled() for button in buttons(connected)))
    assert SHORT_WHILE not in panel.status.text()


@pytest.mark.parametrize("loading", [True, False])
def test_the_filament_page_does_not_say_lift_the_hood_yet(connected, told, loading):
    was_hot(connected)
    panel = before_loading(connected, loading)
    run_until(lambda: panel.words.text() == (
        f"{SHORT_WHILE}11 minutes more, and keep the hood down until then. {MEANWHILE} This page then shows "
        "what to do next."))
    assert panel.heading.text() == NEEDS_TIME
    assert "Lift the hood" not in panel.words.text() and not panel.note.text()
    assert panel.checked.isHidden() and not panel.heat.isEnabled() and panel.back.isEnabled()
    panel.checked.setChecked(True)
    panel._heat()
    assert panel.step == panel.PREPARE
    panel.checked.setChecked(False)
    time_to_cool(connected)
    run_until(lambda: panel.words.text() == BEFORE[loading])
    wait_reading(connected, lambda reading: reading.nozzle == 24)
    done = "You can load filament now." if loading else "You can unload filament now."
    assert told == [("The nozzle has cooled", done)] and panel.heading.text() != NEEDS_TIME      # told once
    assert not panel.checked.isHidden()
    panel.checked.click()
    assert panel.heat.isEnabled()


def test_a_nozzle_that_was_warm_when_the_app_was_opened(window):
    """Nobody told this app of any heat: it goes by what it reads."""
    window.connection.button.click()
    run_until(lambda: window.worker.link.state == L.READY)
    with window.connection.port.lock:
        printer(window).nozzle.temp = 90
    run_until(lambda: SHORT_WHILE in window.worker.too_soon_for_hands())
    minutes = window.worker._nozzle.needs() / 60
    assert 5 < minutes < 7


def test_the_time_goes_on_while_the_cable_is_out(connected):
    was_hot(connected)
    began = connected.worker._nozzle.off_since
    connected.connection.port.unplug()
    run_until(lambda: connected.worker.link.state == L.DISCONNECTED)
    assert SHORT_WHILE in connected.worker.too_soon_for_hands()
    assert connected.worker._nozzle.off_since == began


def test_while_it_is_hot_and_when_the_time_is_up_but_it_reads_hot(connected):
    worker = connected.worker
    heat(connected, "M104 S190")
    assert worker.too_soon_for_hands() == "The nozzle is being heated."
    wait_reading(connected, lambda reading: reading.nozzle_target == 190)
    heat(connected, "M104 S0")
    wait_reading(connected, lambda reading: reading.nozzle_target == 0)
    with connected.connection.port.lock:
        printer(connected).nozzle.stuck_at = 200
    wait_reading(connected, lambda reading: reading.nozzle == 200)
    worker._nozzle.off_since -= 3600                # but 200 so soon after 24 is no real reading
    assert "does not look right" in worker.too_soon_for_hands()
    worker._nozzle.at -= 3600
    run_until(lambda: worker.too_soon_for_hands() == "Wait until the nozzle is under 50 °C.")


@pytest.mark.parametrize("wrong", ["bed on", "danger", "not confirmed", "odd reading", "hood up"])
def test_it_does_not_say_that_the_heat_is_off_when_it_is_not_sure(connected, monkeypatch, wrong):
    was_hot(connected)
    worker = connected.worker
    run_until(lambda: MEANWHILE in worker.too_soon_for_hands())
    if wrong == "bed on":
        heat(connected, "M140 S50")
    elif wrong == "danger":
        monkeypatch.setattr(worker.supervisor, "danger", True)
    elif wrong == "not confirmed":
        monkeypatch.setattr(worker.supervisor, "_maybe_hot", True)
    elif wrong == "odd reading":
        with connected.connection.port.lock:
            printer(connected).nozzle.stuck_at = 200
        run_until(lambda: worker._nozzle.odd)
    else:
        printer(connected).hood_up()
        run_until(lambda: worker.link.state == L.NOT_ANSWERING)
    said = worker.too_soon_for_hands()
    assert said.startswith(SHORT_WHILE) and MEANWHILE not in said


def test_with_the_cable_out_the_minutes_count_on_but_the_hood_stays_down(connected, told):
    """No readings come then, and it said "about 8 minutes more" for 45 minutes."""
    panel, worker = connected.filament, connected.worker
    was_hot(connected)
    before_loading(connected)
    run_until(lambda: "11 minutes more" in panel.words.text())
    panel._minutes.setInterval(50)
    connected.connection.port.unplug()
    run_until(lambda: worker.link.state == L.DISCONNECTED)
    worker._nozzle.off_since -= 4 * 60
    run_until(lambda: "7 minutes more" in panel.words.text())
    assert MEANWHILE not in panel.words.text() and panel.note.text() == "Connect to a printer first."
    worker._nozzle.off_since -= 60 * 60
    run_until(lambda: NO_READING in panel.words.text())
    assert panel.heading.text() == NEEDS_TIME and panel.checked.isHidden() and not panel.heat.isEnabled()
    assert "Lift the hood" not in panel.words.text() and not told


def test_no_minutes_are_counted_when_nothing_waits(connected):
    panel = before_loading(connected)
    assert not panel._minutes.isActive()


def test_a_reading_from_before_the_hood_went_up_does_not_count(connected, told):
    """The nozzle read cold then, and is hot now."""
    panel, worker = connected.filament, connected.worker
    was_hot(connected)
    before_loading(connected)
    said, refresh = [], panel._refresh

    def watched():
        refresh()
        said.append(panel.words.text())

    panel._refresh = watched
    printer(connected).hood_up()
    run_until(lambda: worker.link.state == L.NOT_ANSWERING)
    worker._nozzle.off_since -= 60 * 60
    with connected.connection.port.lock:
        printer(connected).nozzle.stuck_at = 120
    printer(connected).close_hood()
    wait_reading(connected, lambda reading: reading.nozzle == 120)
    assert said and not any("Lift the hood" in words for words in said) and not told


@pytest.mark.parametrize("again", [False, True], ids=["just opened", "connected again"])
@pytest.mark.parametrize("loading", [True, False], ids=["load", "unload"])
@pytest.mark.parametrize("degrees, then", [
    (24, "Lift the hood"), (120, "Wait about "), (2, "does not look right")], ids=["cold", "hot", "sensor out"])
def test_no_hood_is_lifted_before_the_first_reading(window, told, monkeypatch, degrees, then, loading, again):
    """The app was only just opened or connected: the nozzle can still be hot from before."""
    worker, panel, tell, held = window.worker, window.filament, window.worker._tell_reading, [not again]
    monkeypatch.setattr(worker, "_tell_reading", lambda *read: held[0] or tell(*read))
    window.connection.button.click()
    run_until(lambda: worker.link.state == L.READY)
    if again:
        wait_reading(window, lambda reading: reading.nozzle is not None)
        held[0] = True
        window.connection.port.unplug()
        run_until(lambda: worker.link.state == L.DISCONNECTED and window.connection.button.isEnabled())
        window.connection.port.plug_in()
        window.connection.button.click()
        run_until(lambda: worker.link.state == L.READY)
    with window.connection.port.lock:
        printer(window).nozzle.stuck_at = degrees
    choose_pla(window)
    before_loading(window, loading)
    said = panel.heading.text(), panel.words.text()
    assert said == ("Reading the temperature", "Keep the hood down for a moment. This page then shows what to do next.")
    run_until(lambda: window.paper_test.status.text() == "Waiting for a temperature reading.")
    assert panel.checked.isHidden() and not panel.heat.isEnabled() and panel.back.isEnabled()
    window.paper_test._level()                      # even if a press got past the button
    assert not window.paper_test.running and not any(button.isEnabled() for button in buttons(window))
    held[0] = False
    run_until(lambda: then in panel.words.text())
    assert FIRST_READING not in panel.words.text() and not told     # nobody was asked to wait
    assert all(button.isEnabled() for button in buttons(window)) == (degrees == 24)


@pytest.mark.parametrize("why", ["10 seconds", "cable", "hood"])
def test_a_first_reading_that_does_not_come(window, told, monkeypatch, why):
    """Then it is no longer normal, and the page says so."""
    worker, panel = window.worker, window.filament
    monkeypatch.setattr(worker, "_tell_reading", lambda *read: None)
    window.connection.button.click()
    run_until(lambda: worker.link.state == L.READY)
    choose_pla(window)
    before_loading(window)
    assert FIRST_READING in panel.words.text()
    if why == "10 seconds":
        worker._ready_at -= 10
    elif why == "cable":
        window.connection.port.unplug()
    else:
        printer(window).hood_up()
    run_until(lambda: panel.words.text().startswith(f"{NO_READING} Keep the hood down."))
    assert panel.heading.text() == NEEDS_TIME and panel.checked.isHidden() and not panel.heat.isEnabled()
    if why == "10 seconds":
        window.paper_test._show()                       # as any news does
        assert window.paper_test.status.text() == NO_READING
    assert not told and not any(button.isEnabled() for button in buttons(window))


def test_the_steps_stay_while_somebody_is_doing_them_with_the_hood_up(connected, told):
    panel = before_loading(connected)
    run_until(lambda: panel.words.text() == BEFORE[True])
    panel.checked.click()
    printer(connected).hood_up()
    run_until(lambda: not panel.heat.isEnabled())       # the page has heard of it
    assert connected.worker.link.state == L.NOT_ANSWERING
    assert panel.words.text() == BEFORE[True] and panel.checked.isChecked()
    printer(connected).close_hood()
    run_until(panel.heat.isEnabled)
    assert panel.words.text() == BEFORE[True] and not told
