"""Pages that send hands to the nozzle wait until a fresh reading says that it is cold."""
import pytest
from app_helpers import choose_pla, go, heat, printer, run_until, wait_reading

from vector3 import link as L
from vector3 import places, went_wrong
from vector3.panels import guide
from vector3.panels.filament import BEFORE, FINISHED, POOR, STILL_HOT
from vector3.worker import FIRST_READING, NO_READING

UNDER = "Wait until the nozzle is under 50 °C"


def reads(window, degrees, after=0):
    """The sensor says this from now on, as if so many minutes had passed."""
    with window.connection.port.lock:
        printer(window).nozzle.stuck_at = degrees
    nozzle = window.worker._nozzle

    def believed():         # on a busy Mac a reading from before may still come first
        if nozzle.degrees != degrees:
            nozzle.at -= after * 60
        return nozzle.degrees == degrees
    if after:
        run_until(believed)
    wait_reading(window, lambda reading: reading.nozzle == degrees)


@pytest.fixture
def jumps(connected, monkeypatch):
    """A leap up with the heat off is a fault for the watchdog, which is not what is tested here."""
    monkeypatch.setattr("vector3.safety.HeaterWatch.check", lambda *_: None)
    return connected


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
    assert "To change the reel, the nozzle has to cool" in BEFORE[False] and not told


def test_the_bed_page_waits_and_then_comes_alive_by_itself(jumps):
    panel = jumps.paper_test
    reads(jumps, 80, after=5)
    go(jumps, places.BED)
    run_until(lambda: panel.status.text() == "Wait until the nozzle and bed are under 50 °C.")
    assert not any(button.isEnabled() for button in buttons(jumps))
    panel._start()                                  # even if a press got past the button
    assert not panel.running
    reads(jumps, 50)
    assert not any(button.isEnabled() for button in buttons(jumps))
    reads(jumps, 49)
    run_until(lambda: all(button.isEnabled() for button in buttons(jumps)))


@pytest.mark.parametrize("loading", [True, False])
def test_the_filament_page_does_not_say_lift_the_hood_yet(jumps, told, loading):
    reads(jumps, 80, after=5)
    panel = before_loading(jumps, loading)
    run_until(lambda: panel.words.text() == (
        f"{UNDER}, and keep the hood down until then. This page then shows what to do next."))
    assert panel.heading.text() == STILL_HOT and not panel.note.text()
    assert panel.checked.isHidden() and not panel.heat.isEnabled() and panel.back.isEnabled()
    panel.checked.setChecked(True)
    panel._heat()
    assert panel.step == panel.PREPARE
    panel.checked.setChecked(False)
    reads(jumps, 50)
    assert panel.heading.text() == STILL_HOT and not told
    reads(jumps, 49)
    run_until(lambda: panel.words.text() == BEFORE[loading])
    done = "You can load filament now." if loading else "You can unload filament now."
    assert told == [("The nozzle has cooled", done)] and panel.heading.text() != STILL_HOT
    assert not panel.checked.isHidden()
    reads(jumps, 50), reads(jumps, 49)      # the last degree can go up and down
    assert told == [("The nozzle has cooled", done)]
    panel.checked.click()
    run_until(panel.heat.isEnabled)


def test_hands_may_go_in_as_soon_as_it_reads_cold_after_heat(jumps):
    """Nothing waits for a number of minutes as well."""
    worker = jumps.worker
    heat(jumps, "M104 S190")
    assert worker.too_soon_for_hands() == "The nozzle is being heated."
    reads(jumps, 190, after=5)
    heat(jumps, "M104 S0")
    run_until(lambda: worker.too_soon_for_hands() == f"{UNDER}.")
    reads(jumps, 49, after=8)
    assert worker.too_soon_for_hands() == ""


def test_a_reading_that_cannot_be_right(jumps):
    """From 190 to 24 in a second: the sensor has slipped out or broken."""
    reads(jumps, 190, after=5)
    panel = before_loading(jumps)
    reads(jumps, 24)
    assert "does not look right" in jumps.worker.too_soon_for_hands()
    run_until(lambda: "does not look right" in panel.words.text())
    assert panel.heading.text() == "Not yet" and "Keep the hood down" in panel.words.text()
    assert not any(button.isEnabled() for button in buttons(jumps))


def test_an_old_reading_does_not_count(connected, monkeypatch):
    """The Mac slept, or the printer is busy: nobody knows how hot it is now."""
    worker = connected.worker
    run_until(lambda: worker.too_soon_for_hands() == "")
    monkeypatch.setattr(worker, "_tell_reading", lambda *read: None)
    worker._nozzle.heard_at -= 11
    worker._ready_at -= 11
    assert worker.too_soon_for_hands() == NO_READING


def test_with_the_cable_out_the_hood_stays_down(jumps, told):
    panel, worker = jumps.filament, jumps.worker
    reads(jumps, 80, after=5)
    before_loading(jumps)
    run_until(lambda: panel.heading.text() == STILL_HOT)
    jumps.connection.port.unplug()
    run_until(lambda: worker.link.state == L.DISCONNECTED)
    run_until(lambda: NO_READING in panel.words.text())
    assert panel.heading.text() == "Not yet" and panel.note.text() == "Connect to a printer first."
    assert panel.checked.isHidden() and not panel.heat.isEnabled() and not told
    assert "Lift the hood" not in panel.words.text()


def test_the_page_looks_again_only_while_it_waits(connected):
    panel = before_loading(connected)
    run_until(lambda: panel.words.text() == BEFORE[True])
    assert not panel._look_again.isActive()


def test_a_reading_from_before_the_hood_went_up_does_not_count(jumps, told):
    """Nobody knows what happened meanwhile: it can be hot now."""
    panel, worker = jumps.filament, jumps.worker
    run_until(lambda: worker.too_soon_for_hands() == "")
    before_loading(jumps)
    reads(jumps, 80, after=5)                   # so the page waits
    reads(jumps, 55)
    run_until(lambda: panel.heading.text() == STILL_HOT)
    said, refresh = [], panel._refresh

    def watched():
        refresh()
        said.append(panel.words.text())

    panel._refresh = watched
    printer(jumps).hood_up()
    run_until(lambda: worker.link.state == L.NOT_ANSWERING)
    assert worker.too_soon_for_hands() == NO_READING
    worker._nozzle.degrees = 24                     # even if it was cold then
    worker._nozzle.at -= 60 * 60
    with jumps.connection.port.lock:
        printer(jumps).nozzle.stuck_at = 120
    printer(jumps).close_hood()
    wait_reading(jumps, lambda reading: reading.nozzle == 120)
    assert said and not any("Lift the hood" in words for words in said) and not told


@pytest.mark.parametrize("again", [False, True], ids=["just opened", "connected again"])
@pytest.mark.parametrize("loading", [True, False], ids=["load", "unload"])
@pytest.mark.parametrize("degrees, then", [
    (24, "Lift the hood"), (120, UNDER), (2, "does not look right")], ids=["cold", "hot", "sensor out"])
def test_no_hood_is_lifted_before_the_first_reading(window, told, monkeypatch, degrees, then, loading, again):
    """The app was only just opened or connected: the nozzle can still be hot from before."""
    worker, panel, tell, held = window.worker, window.filament, window.worker._tell_reading, [not again]
    monkeypatch.setattr(worker, "_tell_reading", lambda *read: held[0] or tell(*read))
    monkeypatch.setattr("vector3.safety.HeaterWatch.check", lambda *_: None)     # as in jumps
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
    assert panel.heading.text() == "Not yet" and panel.checked.isHidden() and not panel.heat.isEnabled()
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


def test_minutes_are_named_only_where_the_printer_is_switched_off():
    """With the power on, the reading says when. With it off, there is none."""
    for words in (*BEFORE.values(), *FINISHED.values(), *POOR.values()):
        assert "under 50 °C" in words and "minutes" not in words
    assert not any("minutes" in text for title, text in guide.STEPS if "cool" in title)
    for problem in went_wrong.PROBLEMS:
        for step in problem.steps:
            assert ("let it cool for at least 12 minutes" in step.how) == ("printer off and let it cool" in step.how)
            assert "cool first, for" not in step.how
