"""Connecting, the status messages and the Stop button, on the pretend printer."""
import threading
import time
from types import SimpleNamespace

import pytest
from app_helpers import asked, choose_pla, go, heat, printer, run_until, slow_heat

from PySide6.QtWidgets import QLabel

from vector3 import link as L
from vector3 import places, ports
from vector3.fake_printer import FakePort
from vector3.gate import Refused
from vector3.panels import find_panels

PORT = "/dev/cu.usbserial-A94RR9HL"


def heading(window):
    return window.connection.heading.text()


def detail(window):
    return window.connection.detail.text()


@pytest.fixture(autouse=True)
def at_the_printer(request):
    """These tests look at the Printer place, which the app does not open first."""
    if "window" in request.fixturenames:
        go(request.getfixturevalue("window"), places.PRINTER)


def stop_is_ready(window):
    """Stop can be seen and pressed, and nothing sits on top of it."""
    middle = window.stop.mapTo(window, window.stop.rect().center())
    return (window.stop.isVisible() and window.stop.isEnabled()
            and window.rect().contains(middle) and window.childAt(middle) is window.stop)


def start_slowly(window):
    window.connection._make_port = lambda: FakePort(speed=4)    # starts in about 3 s
    window.worker.link.start_timeout = 10
    window.connection.button.click()
    run_until(lambda: heading(window) == "Starting the printer")


# ---- each state has a plain message ------------------------------------------
def test_disconnected(window):
    assert heading(window) == "Not connected"
    assert "Choose a printer" in detail(window)
    assert window.connection.button.isVisible() and window.connection.button.isEnabled()
    assert not window.connection.disconnect_button.isVisible() and stop_is_ready(window)


def test_starting_shows_the_wait(window, monkeypatch):
    start_slowly(window)
    assert detail(window) == "This takes about 15 seconds." and window.connection.bar.isVisible()
    assert not window.connection.choices.isVisible()
    run_until(lambda: window.connection.bar.value() > 5)
    monkeypatch.setattr("vector3.panels.connection.STARTS_IN", .1)      # long past it
    monkeypatch.setattr("vector3.panels.connection.SLOW_AFTER", 1)
    run_until(lambda: "longer than usual" in detail(window))
    assert window.connection.bar.value() < window.connection.bar.maximum()      # it has not answered yet
    assert stop_is_ready(window)
    run_until(lambda: heading(window) == "Connected")
    assert not window.connection.bar.isVisible()


def test_ready_with_temperatures_and_nothing_more(connected):
    panel = connected.connection
    run_until(lambda: not connected.worker.doing)
    assert (heading(connected), detail(connected)) == ("Connected", "")
    assert not panel.detail.isVisible() and panel.disconnect_button.isEnabled()
    assert panel.disconnect_button.width() < panel.width() / 2
    assert "pretend printer" in panel.which.text() and panel.which.isVisible()
    assert connected.temperatures.nozzle.value.text() == "21 °C"
    assert not any("Homed" in each.text() for each in panel.findChildren(QLabel))


def test_the_bed_page_says_when_homing_matters(connected):
    """The Printer page said "Homed: no". Here it is said where somebody must act."""
    go(connected, places.BED)
    heat(connected, "M84")
    run_until(lambda: any("does not know where the bed is" in each.text() for each in
                          connected.bed.findChildren(QLabel) if each.isVisible()))
    heat(connected, "G28")
    run_until(lambda: not any("does not know where the bed is" in each.text() for each in
                              connected.bed.findChildren(QLabel) if each.isVisible()))


def test_hood_up(connected):
    printer(connected).hood_up()
    run_until(lambda: heading(connected) == "Close the hood fully")
    assert detail(connected).startswith("The printer does not answer while it is up.")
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


def test_the_pretend_printer_cannot_start(window):
    """The Mac now and then has no port for it. That was not caught, so nothing happened at all."""
    works = window.connection._make_port

    def none_left():
        raise OSError("out of pty devices")
    window.connection._make_port = none_left
    window.connection.button.click()
    assert heading(window) == "Could not connect" and "restart the Mac" in detail(window)
    assert window.connection.port is None and not window.connection.which.isVisible()
    assert "restart the Mac" in window.connection.connect_again()       # from the danger page
    assert window.connection.button.isVisible() and window.connection.button.isEnabled()
    window.connection._make_port = works
    window.connection.button.click()
    run_until(lambda: heading(window) == "Connected")


# ---- Disconnect -----------------------------------------------------------------
def test_disconnect_waits_for_a_job(connected):
    panel = connected.connection
    run_until(panel.disconnect_button.isEnabled)
    claim = connected.worker.claim("The paper test")
    run_until(lambda: not panel.disconnect_button.isEnabled())
    assert panel.disconnect_button.isVisible() and "The paper test is using" in panel.why_not.text()
    claim.release()
    run_until(panel.disconnect_button.isEnabled)
    assert not panel.why_not.isVisible()
    done = slow_heat(connected)
    run_until(lambda: not panel.disconnect_button.isEnabled())
    assert "Heating the nozzle" in panel.why_not.text()
    connected.connection.port.speed = 200
    run_until(done.done)
    run_until(panel.disconnect_button.isEnabled)
    panel.disconnect_button.click()
    run_until(lambda: heading(connected) == "Not connected")
    assert printer(connected).nozzle.target == printer(connected).bed.target == 0


@pytest.mark.parametrize("why", ["guard gone", "unknown"])
def test_the_way_out_is_never_grey(connected, monkeypatch, why):
    """Also while something runs. The app then says why it cannot be done yet."""
    panel, worker = connected.connection, connected.worker
    claim = worker.claim("The paper test")
    if why == "unknown":
        monkeypatch.setattr(worker.link.gate, "unknown", "The printer does not answer like a Vector 3.")
    else:
        monkeypatch.setattr(type(worker), "guard_gone", property(lambda _: True))
    panel._refresh()
    assert panel.disconnect_button.isVisible() and panel.disconnect_button.isEnabled()
    assert "The paper test is using" in panel.why_not.text()
    panel._doing = "Moving the bed"
    panel._refresh()
    assert panel.disconnect_button.isEnabled()
    panel.disconnect_button.click()
    run_until(lambda: "The paper test is using" in connected.notice.label.text())
    claim.release()
    panel._doing = ""
    panel.disconnect_button.click()
    run_until(lambda: heading(connected) == "Not connected")


# ---- the real printer ---------------------------------------------------------
def found(window, *args, **kwargs):
    run_until(lambda: not window.connection._looking.is_alive())
    run_until(lambda: True)                     # the first look's own news is in
    window.connection._show_found(ports.Found(*args, **kwargs))
    return window.connection.real_detail.text()


def test_real_printer_can_be_switched_off(window, monkeypatch):
    monkeypatch.setattr(ports, "REAL_PRINTER_ALLOWED", False)
    assert "Found." in found(window, PORT)
    assert "switched off in this copy" in window.connection.real_detail.text()
    assert not window.connection.real_button.isEnabled()
    window.connection.real_button.click()
    window.connection.connect_real()            # even if something got past the button
    assert window.worker.link.state == L.DISCONNECTED and not window.connection._doing
    done = window.worker.connect_to(PORT)       # or past the window
    run_until(done.done)
    assert isinstance(done.exception(), L.CannotConnect) and "switched off" in str(done.exception())


def test_says_who_has_the_port(window):
    assert "Pronterface is using the printer" in found(window, PORT, used_by="Pronterface")
    assert "could not check" in found(window, PORT, unsure=True)
    assert "Plug in your printer." in found(window)


def test_button_rules(window, monkeypatch):
    """With the connecting itself cut off."""
    asked_for = []
    monkeypatch.setattr(window.worker, "connect_to", asked_for.append)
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


# ---- choosing a printer -------------------------------------------------------
def usb(port, serial):
    return SimpleNamespace(device=port, serial_number=serial, vid=0x0403, pid=0x6001,
                           product="FT232R USB UART")


@pytest.fixture
def plugged_in(window, monkeypatch):
    """What the Mac says is on USB. The pretend printer is one of them, taken for real."""
    fake = FakePort(speed=50)
    there = [usb(fake.path, "B7001XYZ"), usb(PORT, "A94RR9HL")]
    monkeypatch.setattr("serial.tools.list_ports.comports", lambda: list(there))
    monkeypatch.setattr(ports, "is_real", lambda port: True)
    window.connection._look = ports.look
    yield SimpleNamespace(fake=fake, there=there)
    window.worker.disconnect_printer()
    run_until(lambda: window.worker.link.state == L.DISCONNECTED and not window.worker.doing)
    fake.close()


def look(window):
    run_until(lambda: not window.connection._looking.is_alive())
    window.connection._found = None
    window.connection.look_for_printer()
    run_until(lambda: window.connection._found is not None)


def choose(window, serial):
    panel = window.connection
    panel.devices.setCurrentIndex([each.serial for each in panel._listed].index(serial))
    panel.choose_button.click()
    run_until(lambda: panel._found is not None and panel._found.port)


def test_another_printer_is_chosen_remembered_and_only_opened_by_a_click(window, plugged_in):
    panel, fake = window.connection, plugged_in.fake
    look(window)
    assert panel.chooser.isVisible() and panel.devices.count() == 2
    assert panel.devices.currentIndex() == -1 and not panel.choose_button.isEnabled()
    assert not panel.real_button.isEnabled() and "Choose your printer" in panel.real_detail.text()
    panel.connect_real()
    panel.devices.setCurrentIndex(0)
    look(window)
    assert panel.devices.currentIndex() == 0        # looking again does not undo the pick
    choose(window, "B7001XYZ")
    assert ports.remembered().serial == "B7001XYZ"
    assert not panel.chooser.isVisible() and panel.change_button.isVisible()
    assert fake.connections == 0 and window.worker.link.state == L.DISCONNECTED

    panel.real_button.click()
    run_until(lambda: heading(window) == "Connected")
    assert fake.connections == 1 and "REAL" in panel.which.text()
    assert panel.disconnect_button.isVisible()


def test_the_remembered_printer_is_absent(window, plugged_in):
    look(window)
    choose(window, "B7001XYZ")
    gone = plugged_in.there.pop(0)
    panel = window.connection
    panel.real_button.click()               # before the app has noticed
    run_until(lambda: heading(window) == "Could not connect")
    assert "not plugged in" in detail(window) and plugged_in.fake.connections == 0
    look(window)
    assert not panel.real_button.isEnabled() and "was not found" in panel.real_detail.text()
    assert panel.chooser.isVisible() and panel.devices.count() == 1
    plugged_in.there.append(gone)
    look(window)
    assert panel.real_button.isEnabled()


def test_changing_the_choice(window, plugged_in):
    look(window)
    choose(window, "A94RR9HL")
    panel = window.connection
    panel.change_button.click()
    assert panel.chooser.isVisible()
    choose(window, "B7001XYZ")
    run_until(lambda: panel._found.port == plugged_in.fake.path)
    assert ports.remembered().serial == "B7001XYZ" and not panel.chooser.isVisible()


def test_a_choice_that_cannot_be_saved(window, plugged_in, monkeypatch):
    def full(*_):
        raise OSError("disk full")
    look(window)
    monkeypatch.setattr(ports, "remember", full)
    window.connection.devices.setCurrentIndex(0)
    window.connection.choose_button.click()
    assert "could not be saved" in detail(window)
    assert not window.connection.real_button.isEnabled()


def test_an_unknown_device_is_refused(window, plugged_in):
    panel, fake = window.connection, plugged_in.fake
    fake.printer.about = "FIRMWARE_NAME:Marlin 2.1 MACHINE_TYPE:Ender EXTRUDER_COUNT:1"
    look(window)
    choose(window, "B7001XYZ")
    panel.real_button.click()
    run_until(lambda: heading(window) == "The app does not know this printer")
    assert 'calls itself "Marlin 2.1"' in detail(window)
    choose_pla(window)
    for command in ("M104 S190", "M140 S50", "G28"):
        done = window.worker.ask(command)
        run_until(done.done)
        assert isinstance(done.exception(), Refused)
    assert window.worker.claim("The paper test") is None    # no long job starts either
    run_until(lambda: "does not answer like a Vector 3" in window.notice.label.text())
    window.stop.click()                                     # Stop works as always
    run_until(window.halted.isVisible)
    assert {"M104 S0", "M140 S0", "M84"} <= set(fake.printer.executed)
    assert not {"M104 S190", "M140 S50", "G28"} & set(fake.printer.executed)
    assert window.worker.carry_on()
    done = window.worker.ask("G28")                         # and Carry on opens nothing
    run_until(done.done)
    assert isinstance(done.exception(), Refused)
    run_until(panel.disconnect_button.isEnabled)
    panel.disconnect_button.click()
    run_until(lambda: heading(window) == "Not connected" and panel.choices.isEnabled())
    assert panel.real_button.isVisible()


def test_connecting_with_the_hood_up_checks_the_printer_later(window):
    def hood_up():
        port = FakePort(speed=50)
        port.printer.hood_up()
        return port
    window.connection._make_port = hood_up
    window.connection.button.click()
    run_until(lambda: heading(window) == "Close the hood fully")
    assert window.worker.link.gate.unknown
    printer(window).close_hood()
    run_until(lambda: heading(window) == "Connected")
    assert not window.worker.link.gate.unknown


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
    heat(connected, "M104 S190", "M140 S50")
    supervisor = connected.worker.supervisor
    # A watchdog that never saw the heat on takes the warmth left after Stop for a fault.
    run_until(lambda: supervisor._watches[0].target == 190)
    real, stops, pressed = supervisor.stop, [], threading.Event()

    def held(reason):
        """No stop is over before the last press, however slow the Mac is. One that the
        watchdog adds by itself is no press, so it is not counted."""
        if reason == "Stopped by you.":
            stops.append(reason)
            pressed.wait(20)
        return real(reason)
    monkeypatch.setattr(supervisor, "stop", held)
    try:
        for _ in range(10):
            assert stop_is_ready(connected)
            connected.stop.click()
            run_until(lambda: bool(stops))
        assert len(stops) == 1                  # never two at once
    finally:
        pressed.set()
    run_until(lambda: connected.worker._stop_thread is None)
    assert len(stops) == 2                      # one more, not ten
    run_until(connected.halted.isVisible)
    assert printer(connected).nozzle.target == 0 and printer(connected).bed.target == 0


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
    assert "Use its own power switch." in connected.danger.how.text() and connected.danger.how.isVisible()
    assert heading(connected) == "Heaters may still be on" and stop_is_ready(connected)
    connected.notice.button.click()             # dismissing other news changes nothing
    soon = time.monotonic() + 1
    run_until(lambda: time.monotonic() > soon)
    assert connected.danger.isVisible() and not connected.halted.isVisible()
    assert "pretend" in connected.connection.which.text() and not connected.below.isVisible()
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
    long = "A long message that needs more than one line to fit. " * 3
    window._halt(long)
    window.notice.say(long)
    window.resize(window.minimumSizeHint())
    run_until(lambda: True)
    assert stop_is_ready(window)


def test_panels_are_found_in_order(window):
    names = [name for name, _, _ in find_panels()]
    assert names[:2] == ["setup", "material"] and not {"connection", "temperatures"} & set(names)
    assert window.panels[:3] == [window.connection, window.setup, window.material]
