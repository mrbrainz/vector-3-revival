"""Connecting, the status messages and the Stop button, on the pretend printer."""
import threading
import time

import pytest
from app_helpers import asked, heat, printer, run_until, slow_heat

from vector3 import link as L
from vector3 import ports
from vector3.fake_printer import FakePort
from vector3.panels import find_panels

PORT = "/dev/cu.usbserial-A94RR9HL"


def heading(window):
    return window.connection.heading.text()


def detail(window):
    return window.connection.detail.text()


def stop_is_ready(window):
    """Stop can be seen and pressed, and nothing sits on top of it."""
    middle = window.stop.mapTo(window, window.stop.rect().center())
    return (window.stop.isVisible() and window.stop.isEnabled()
            and window.rect().contains(middle) and window.childAt(middle) is window.stop)


def start_slowly(window):
    window.connection._make_port = lambda: FakePort(speed=4)    # starts in about 3 s
    window.worker.link.start_timeout = 10
    window.connection.button.click()
    run_until(lambda: heading(window) == "Starting up")


# ---- each state has a plain message ------------------------------------------
def test_disconnected(window):
    assert heading(window) == "Not connected"
    assert "Choose a printer" in detail(window)
    assert window.connection.button.isVisible() and window.connection.button.isEnabled()
    assert not window.connection.position.isVisible() and stop_is_ready(window)


def test_starting_counts_the_wait(window):
    start_slowly(window)
    assert "11 to 15 seconds" in detail(window)
    assert not window.connection.choices.isVisible()
    run_until(lambda: "2 so far" in detail(window))
    assert stop_is_ready(window)
    run_until(lambda: heading(window) == "Connected")


def test_ready_with_temperatures_and_homed_or_not(connected):
    panel = connected.connection
    assert (heading(connected), detail(connected)) == ("Connected", "Ready.")
    assert "pretend printer" in panel.which.text() and panel.which.isVisible()
    assert connected.temperatures.nozzle.value.text() == "21 °C"
    assert "Homed: no" in panel.position.text()
    heat(connected, "G28")
    run_until(lambda: "Homed: yes" in panel.position.text())
    heat(connected, "M84")                      # motors off: it could be pushed anywhere
    run_until(lambda: "Homed: no" in panel.position.text())


def test_hood_up(connected):
    printer(connected).hood_up()
    run_until(lambda: heading(connected) == "Not answering")
    assert detail(connected).startswith("First check the hood is fully down")
    printer(connected).close_hood()
    run_until(lambda: heading(connected) == "Connected")


def test_no_false_alarm_while_the_sensors_wake_up(window):
    """The real printer says 2 C for a moment after it restarts."""
    seen, words = set(), []
    window.worker.reading.connect(lambda reading: seen.update((reading.nozzle, reading.bed)))
    window.worker.reading.connect(lambda _: words.append(heading(window)))
    window.connection.button.click()
    run_until(lambda: {21, None} <= seen and len(words) > 8)
    assert 2 not in seen and "Something is wrong" not in words


def test_error_unplugged_sensor(connected):
    printer(connected).unplug_nozzle()
    run_until(lambda: heading(connected) == "Something is wrong")
    assert "cannot read the nozzle temperature" in detail(connected)
    assert connected.temperatures.nozzle.value.text() == "No reading"
    printer(connected).plug_in_nozzle()
    run_until(lambda: heading(connected) == "Connected")


def test_error_printer_never_starts(window):
    def switched_off():
        port = FakePort(speed=50)
        port.printer.silent = True
        return port
    window.connection._make_port = switched_off
    window.connection.button.click()
    run_until(lambda: heading(window) == "Could not connect")
    assert "Is it switched on?" in detail(window)
    run_until(window.connection.button.isEnabled)
    printer(window).silent = False
    window.connection.button.click()            # and trying again works
    run_until(lambda: heading(window) == "Connected")


# ---- the real printer, which must stay out of reach ---------------------------
def found(window, *args, **kwargs):
    run_until(lambda: not window.connection._looking.is_alive())
    run_until(lambda: True)                     # the first look's own news is in
    window.connection._show_found(ports.Found(*args, **kwargs))
    return window.connection.real_detail.text()


def test_real_printer_is_shown_but_switched_off(window):
    assert "Found." in found(window, PORT)
    assert "supervised first test (B14)" in window.connection.real_detail.text()
    assert not window.connection.real_button.isEnabled()
    window.connection.real_button.click()
    window.connection.connect_real()            # even if something got past the button
    assert window.worker.link.state == L.DISCONNECTED and not window.connection._doing
    done = window.worker.connect_to(PORT)       # or past the window
    run_until(done.done)
    assert isinstance(done.exception(), L.CannotConnect) and "B14" in str(done.exception())


def test_says_who_has_the_port(window):
    assert "Pronterface is using the printer" in found(window, PORT, used_by="Pronterface")
    assert "could not check" in found(window, PORT, unsure=True)
    assert "Not found" in found(window)


def test_button_rules_once_it_is_allowed(window, monkeypatch):
    """Switches the rule on for a moment, with the connecting itself cut off."""
    asked_for = []
    monkeypatch.setattr(window.worker, "connect_to", asked_for.append)
    monkeypatch.setattr(ports, "REAL_PRINTER_ALLOWED", True)
    button = window.connection.real_button
    for blocked in (dict(), dict(port=PORT, used_by="Pronterface"), dict(port=PORT, unsure=True)):
        found(window, **blocked)
        assert not button.isEnabled()
    assert found(window, PORT) == "Found. Connecting restarts the printer."
    assert button.isEnabled() and not asked_for     # finding it does not connect
    button.click()
    assert asked_for == [PORT]
    assert "REAL" in window.connection.which.text()


def test_looking_happens_off_the_window_and_only_while_disconnected(window):
    run_until(lambda: not window.connection._looking.is_alive())
    looks = []
    window.connection._look = lambda: (looks.append(threading.current_thread()),
                                       ports.Found(PORT))[1]
    window.connection.look_for_printer()
    run_until(lambda: window.connection._found == ports.Found(PORT))
    assert looks[0] is not threading.main_thread()
    window.connection.button.click()
    run_until(lambda: heading(window) == "Connected")
    window.connection.look_for_printer()
    assert len(looks) == 1


# ---- Stop ---------------------------------------------------------------------
def test_stop_while_starting_gives_up_connecting(window):
    start_slowly(window)
    begin = time.monotonic()
    window.stop.click()
    run_until(lambda: heading(window) == "Not connected")
    run_until(lambda: "not connected" in window.notice.label.text())
    assert time.monotonic() - begin < 2
    assert not window.worker._open and not window.halted.isVisible()
    window.connection.port.speed = 50
    run_until(window.connection.button.isEnabled)
    window.connection.button.click()            # connecting again is fine
    run_until(lambda: heading(window) == "Connected")


@pytest.mark.parametrize("busy", ["M109", "G28"])
def test_stop_while_the_printer_is_busy(connected, busy):
    heat(connected, "M140 S50")
    if busy == "M109":
        slow_heat(connected)
    else:
        connected.connection.port.speed = 5

        def home(supervisor):
            supervisor.expect_busy(60)
            supervisor.link.ask("G28", timeout=60)
        connected.worker.submit(home, "Homing")
        run_until(lambda: "G28" in printer(connected).executed and connected.connection._doing)
        assert not printer(connected).homed >= {"Z"}
    assert connected.connection._doing and stop_is_ready(connected)
    connected.stop.click()
    run_until(connected.halted.isVisible)
    assert printer(connected).nozzle.target == 0 and printer(connected).bed.target == 0
    assert heading(connected) == "Stopped" and stop_is_ready(connected)
    connected.halted.button.click()
    run_until(lambda: heading(connected) == "Connected")


def test_stop_while_stopping(connected, monkeypatch):
    heat(connected, "M104 S190")
    real, stops = connected.worker.supervisor.stop, []

    def slow(reason):
        stops.append(reason)
        time.sleep(0.4)
        return real(reason)
    monkeypatch.setattr(connected.worker.supervisor, "stop", slow)
    for _ in range(10):
        assert stop_is_ready(connected)
        connected.stop.click()
        run_until(lambda: bool(stops))
    run_until(lambda: connected.worker._stop_thread is None)
    assert len(stops) == 2                      # one more, not ten
    run_until(connected.halted.isVisible)
    assert printer(connected).nozzle.target == 0


def test_stop_with_nothing_connected(window):
    window.stop.click()
    run_until(window.notice.isVisible)
    assert "nothing to stop" in window.notice.label.text()
    assert "power switch" in window.notice.label.text()
    assert window.connection.port is None


def test_failed_stop_warns_until_resolved(connected):
    heat(connected, "M104 S190")
    printer(connected).silent = True
    connected.stop.click()
    run_until(connected.danger.isVisible, limit=15)
    assert "POWER SWITCH" in connected.danger.label.text()
    assert heading(connected) == "Heaters may still be on" and stop_is_ready(connected)
    connected.notice.button.click()             # dismissing other news changes nothing
    soon = time.monotonic() + 1
    run_until(lambda: time.monotonic() > soon)
    assert connected.danger.isVisible() and not connected.halted.isVisible()
    assert "pretend" in connected.connection.which.text() and connected.connection.which.isVisible()
    printer(connected).silent = False
    run_until(lambda: not connected.danger.isVisible(), limit=15)
    run_until(connected.halted.isVisible)
    assert printer(connected).nozzle.target == 0


def test_stop_stays_in_reach_when_closing_failed(connected):
    heat(connected, "M104 S190")
    printer(connected).silent = True
    connected.close()
    run_until(lambda: asked(connected) and not connected.worker.close_in_progress(), limit=15)
    assert not connected._question.isModal() and stop_is_ready(connected)
    printer(connected).silent = False
    connected.stop.click()                      # works, and so the closing goes on
    run_until(lambda: not connected.isVisible(), limit=20)
    assert printer(connected).nozzle.target == 0


def test_stop_stays_in_reach_with_every_banner_in_a_small_window(window):
    for banner in (window.danger, window.halted, window.notice):
        banner.say("A long message that needs more than one line to fit. " * 3)
    window.resize(window.minimumSizeHint())
    run_until(lambda: True)
    assert stop_is_ready(window)


def test_panels_are_found_in_order(window):
    names = [name for name, _ in find_panels()]
    assert names[:2] == ["temperatures", "material"] and "connection" not in names
    assert window.panels[:2] == [window.connection, window.temperatures]
