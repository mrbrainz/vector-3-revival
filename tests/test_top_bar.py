"""The temperatures in the top bar, and what they say once the printer no longer answers (B66)."""
import pytest
from app_helpers import go, heat, printer, run_until, where

from vector3 import link as L
from vector3 import places, ports
from vector3.panels import temperatures as T
from vector3.window import NOT_ANY_MORE


@pytest.fixture
def clock(monkeypatch):
    """Moves the time of the top bar on, and nothing else."""
    real, more = T.now, [0.0]
    monkeypatch.setattr(T, "now", lambda: real() + more[0])

    def later(window, seconds):
        more[0] += seconds
        window.temperatures._tick()
    return later


def words(part):
    return part.value.text(), part.target.text().strip(), part.age.text()


def pull_the_cable(window):
    window.connection.port.unplug()
    run_until(lambda: window.worker.link.state == L.DISCONNECTED
              and window.temperatures.nozzle.value.text() == "--")


def test_heating_then_set_to(connected):
    nozzle, bed = connected.temperatures.nozzle, connected.temperatures.bed
    heat(connected, "M104 S190", "M140 S50")
    run_until(lambda: nozzle.target.text() == "Heating to 190 °C")
    assert bed.target.text() == "Heating to 50 °C"
    run_until(lambda: nozzle.target.text() == "Set to 190 °C")
    assert int(nozzle.value.text().split()[0]) >= 187
    for degrees in (186, 180, 191, 170):                    # to and fro: it stays
        nozzle.show_reading(degrees, 190)
        assert nozzle.target.text() == "Set to 190 °C"
    nozzle.show_reading(170, 200)
    assert nozzle.target.text() == "Heating to 200 °C"
    nozzle.show_reading(170, 0)
    assert nozzle.target.text() == "Heater off"


def test_cable_out_while_heating(connected, clock):
    """Both last readings and their age, on every page and in the smallest window, counting on."""
    nozzle, bed = connected.temperatures.nozzle, connected.temperatures.bed
    heat(connected, "M104 S190", "M140 S50")
    run_until(lambda: int(nozzle.value.text().split()[0]) > 100)
    pull_the_cable(connected)
    connected.resize(1, 1)
    for later, age in ((20, "2"), (45, "1 min ago"), (60, "2 min ago"), (7200, "2 hours ago")):
        clock(connected, later)
        for part in (nozzle, bed):
            large, small, last = words(part)
            assert (large, small) == ("--", "") and last.startswith("Was ") and "°C, " in last
            assert age in last and "Live" not in last
    assert "seconds" not in nozzle.age.text()
    assert int(nozzle.age.text().split()[1]) > 100
    for place in places.PLACES:
        if connected.places.buttons[place].isVisible():
            go(connected, place)
            for part in (nozzle, bed):
                assert part.age.isVisible() and words(part)[0] == "--"
                assert part.age.sizeHint().width() <= part.age.width()          # not cut off
                assert not where(connected, part).intersects(where(connected, connected.stop))


def test_ages_in_words():
    assert [T.ago(each) for each in (0, 1.9, 20.7, 59.9, 60, 119, 120, 7199, 7200)] == [
        "1 second ago", "1 second ago", "20 seconds ago", "59 seconds ago", "1 min ago", "1 min ago",
        "2 min ago", "119 min ago", "2 hours ago"]


def test_a_new_reading_replaces_it_at_once(connected):
    nozzle = connected.temperatures.nozzle
    pull_the_cable(connected)
    assert nozzle.age.text().startswith("Was 21 °C")
    connected.connection.port.plug_in()
    connected.connection.button.click()
    run_until(lambda: connected.worker.link.state == L.STARTING)
    assert nozzle.age.text().startswith("Was 21 °C")        # the same printer
    run_until(lambda: nozzle.age.text() == "Live")
    assert nozzle.value.text() == "21 °C" and nozzle.target.text() == "Heater off"


def test_none_since_the_app_opened(window):
    for part in (window.temperatures.nozzle, window.temperatures.bed):
        assert words(part) == ("--", "", "No reading yet")


def test_two_minutes_without_a_reading_while_connected(connected, clock):
    """A raised hood: grey at first, and after two minutes the same as with the cable out."""
    nozzle = connected.temperatures.nozzle
    heat(connected, "M104 S190")
    run_until(lambda: int(nozzle.value.text().split()[0]) > 60)
    connected.worker.reading.disconnect()
    a = nozzle.value.text()
    clock(connected, 90)
    assert nozzle.value.text() == a and not nozzle.value.isEnabled()
    assert nozzle.age.text() == "Last reading 1 min ago"
    clock(connected, 31)
    assert words(nozzle) == ("--", "", f"Was {a}, 2 min ago")
    nozzle.show_reading(150, 190)
    assert words(nozzle) == ("150 °C", "Heating to 190 °C", "Live") and nozzle.value.isEnabled()


def test_the_0_of_an_unplugged_sensor_is_never_a_last_reading(connected):
    nozzle = connected.temperatures.nozzle
    printer(connected).unplug_nozzle()
    run_until(lambda: nozzle.value.text() == "No reading")
    pull_the_cable(connected)
    assert nozzle.age.text().startswith("Was 21 °C")


def test_the_0_alone_is_no_reading_at_all(connected):
    nozzle = connected.temperatures.nozzle
    nozzle.forget()
    nozzle.show_reading(0, 0)
    nozzle.lose()
    assert words(nozzle) == ("--", "", "No reading yet")


def test_another_printer_clears_it(connected, monkeypatch):
    nozzle = connected.temperatures.nozzle
    pull_the_cable(connected)
    asked_for = []
    monkeypatch.setattr(connected.worker, "connect_to", asked_for.append)
    connected.connection.start()                            # the pretend one again
    assert nozzle.age.text().startswith("Was ")
    monkeypatch.setattr(ports, "REAL_PRINTER_ALLOWED", True)
    connected.connection._found = ports.Found("/dev/pretend-only")
    connected.connection.connect_real()
    assert asked_for[-1] == "/dev/pretend-only"             # nothing was opened
    assert nozzle.age.text() == connected.temperatures.bed.age.text() == "No reading yet"


def test_a_late_reading_after_the_cable_came_out_changes_nothing(connected):
    pull_the_cable(connected)
    connected.worker._tell_reading(21, 21)
    assert connected.temperatures.nozzle.value.text() == "--"


def test_nothing_can_ask_for_the_old_number(connected):
    """It is only words, so that nothing can decide by it that something is cool."""
    pull_the_cable(connected)
    for part in (connected.temperatures, connected.temperatures.nozzle, connected.temperatures.bed):
        kept = {name: each for name, each in vars(part).items() if not name.endswith("_at")}
        assert not any(isinstance(each, (int, float)) and not isinstance(each, bool) and each
                       for each in kept.values()), kept


# ---- "The printer is not connected any more" ------------------------------------------------
def lose_it_after_a_stop(window):
    window.stop.click()
    run_until(lambda: window.halted.isVisible())
    window.connection.port.unplug()
    run_until(lambda: window.notice.isVisible() and window.notice.label.text() == NOT_ANY_MORE)


def connect_again(window):
    window.connection.port.plug_in()
    window.connection.button.click()
    run_until(lambda: window.worker.link.state == L.READY)


def test_it_goes_away_once_connected_again(connected):
    lose_it_after_a_stop(connected)
    connect_again(connected)
    run_until(lambda: not connected.notice.isVisible())


def test_any_other_message_stays(connected):
    connected.notice.say("Something that still needs doing.")
    connected._state_changed(L.READY)
    assert connected.notice.isVisible() and connected.notice.label.text() == "Something that still needs doing."


def test_danger_stays_until_the_heat_is_known_to_be_off(connected):
    heat(connected, "M104 S190")
    run_until(lambda: connected.temperatures.nozzle.target.text() == "Heating to 190 °C")
    connected.connection.port.unplug()
    run_until(connected.danger.isVisible)
    assert not connected.notice.isVisible()
    connected._state_changed(L.READY)                       # as long as the heat is not known off
    assert connected.danger.isVisible()
