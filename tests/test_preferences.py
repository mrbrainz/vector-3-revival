"""Settings, and connecting to the chosen printer as the app opens (B121).

The pretend printer is taken for the real one. No real port is ever opened: see no_real_ports.py.
"""

import pytest
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import QLabel
from app_helpers import go, run_until
from test_app import start_copy
from test_connection import PORT, choose, found, heading, look, plugged_in, usb  # noqa: F401

from vector3 import bed_height, chosen, places, ports, preferences
from vector3 import link as L
from vector3.panels import settings as S


# ---- remembering it ---------------------------------------------------------
def test_off_until_it_is_turned_on_and_then_remembered():
    assert not preferences.FILE.exists() and preferences.connect_at_start() is False
    preferences.set_connect_at_start(True)
    assert preferences.connect_at_start() is True
    preferences.set_connect_at_start(False)
    assert preferences.connect_at_start() is False


@pytest.mark.parametrize("text", [
    "", "connect_at_start", "connect_at_start = 1", 'connect_at_start = "true"',
    "connect_at_start = [true]", "other = true", "\0\0\0", "connect_at_start = true true"])
def test_a_file_that_makes_no_sense_means_off(text):
    preferences.FILE.parent.mkdir(parents=True, exist_ok=True)
    preferences.FILE.write_text(text)
    assert preferences.connect_at_start() is False
    preferences.FILE.write_bytes(b"\xff\xfe connect_at_start = true")
    assert preferences.connect_at_start() is False


# ---- the page ---------------------------------------------------------------
def test_the_box_is_kept_at_once(window):
    panel = window.settings
    go(window, places.SETTINGS)
    assert not panel.at_start.isChecked() and panel.no_printer.isVisible() and not panel.not_saved.isVisible()
    panel.at_start.click()
    assert preferences.connect_at_start() and panel.at_start.isChecked()
    assert window.worker.link.state == L.DISCONNECTED and not window.worker.doing     # not now
    ports.remember(chosen.Device(PORT, "A94RR9HL", 0x0403, 0x6001, "FT232R USB UART"))
    go(window, places.HELP)
    go(window, places.SETTINGS)
    assert panel.at_start.isChecked() and not panel.no_printer.isVisible()
    panel.at_start.click()
    assert not preferences.connect_at_start() and not panel.at_start.isChecked()


@pytest.mark.parametrize("on", [False, True])
def test_a_choice_that_cannot_be_kept_goes_back(window, monkeypatch, on):
    preferences.set_connect_at_start(on)
    panel = window.settings
    go(window, places.SETTINGS)

    def full(*_):
        raise OSError("disk full")
    with monkeypatch.context() as patch:
        patch.setattr(chosen, "write", full)
        panel.at_start.click()
    assert panel.at_start.isChecked() is preferences.connect_at_start() is on
    assert panel.not_saved.isVisible() and panel.not_saved.text() == S.NOT_SAVED
    panel.at_start.click()
    assert preferences.connect_at_start() is not on and not panel.not_saved.isVisible()


def test_nothing_about_heat_or_height_is_here(window):
    go(window, places.SETTINGS)
    words = " ".join(each.text() for each in window.settings.findChildren(QLabel)).lower()
    assert not any(word in words for word in ("°c", "limit", "stop", " mm"))


def test_the_mac_menu_opens_it(window):
    assert window.open_settings.menuRole() == QAction.MenuRole.PreferencesRole
    assert window.open_settings.shortcut() == QKeySequence(QKeySequence.StandardKey.Preferences)
    window.open_settings.trigger()
    assert window.place == places.SETTINGS and window.places.buttons[places.SETTINGS].isChecked()
    go(window, places.PRINT)
    window._still_on = "Stopped by you."
    window._show_danger()
    window.open_settings.trigger()
    assert window.place == places.PRINT and window.danger.isVisible() and not window.settings.isVisible()
    window._danger_over()
    window.open_settings.trigger()
    assert window.settings.isVisible()


def test_the_menu_asks_before_a_hot_job_is_left(connected, monkeypatch):
    go(connected, places.FILAMENT)
    monkeypatch.setattr(type(connected.filament), "hot", True)
    connected.open_settings.trigger()
    assert connected.place == places.FILAMENT and connected.leaving.isVisible()
    connected.leaving.stay.click()
    assert connected.place == places.FILAMENT


def test_no_words_send_anybody_to_the_old_place():
    from vector3 import app
    from vector3.panels import guide, paper_test
    for words in (app.IMPROVED, bed_height.UNFINISHED, paper_test.UPDATE, str(guide.STEPS)):
        assert "Set up PrusaSlicer, under Settings" in words
        assert "PrusaSlicer, under Printer" not in words


# ---- as the app opens -------------------------------------------------------
@pytest.fixture
def ready(window, plugged_in):  # noqa: F811
    """Chosen earlier and plugged in, and the app has not looked yet."""
    go(window, places.PRINTER)
    look(window)
    choose(window, "B7001XYZ")
    run_until(lambda: not window.connection._looking.is_alive() and not window.worker.doing)
    window.connection._found = None
    return plugged_in


def settle(window):
    """Time enough for what must not happen."""
    window.connection.look_for_printer()
    run_until(lambda: window.connection._found is not None)
    for _ in range(3):
        look(window)


def test_it_does_what_the_button_does(window, ready):
    panel, fake = window.connection, ready.fake
    window.connection.real_button.setEnabled(False)
    panel.connect_at_start()
    assert fake.connections == 0                    # not before the app has looked
    panel.look_for_printer()
    run_until(lambda: heading(window) == "Connected")
    by_itself, connections = list(fake.printer.executed), fake.connections
    assert connections == 1 and "REAL" in panel.which.text()
    assert not {word.split()[0] for word in by_itself} & {"G0", "G1", "G28", "M104", "M109", "M140", "M190"}
    window.worker.disconnect_printer()
    run_until(lambda: heading(window) == "Not connected" and not window.worker.doing)
    settle(window)
    assert fake.connections == connections          # once, and never again by itself
    fake.printer.executed.clear()
    panel.real_button.click()
    run_until(lambda: heading(window) == "Connected")
    asked = set(fake.printer.executed)
    assert set(by_itself) == asked


def test_without_it_nothing_connects(window, ready):
    settle(window)
    assert ready.fake.connections == 0 and heading(window) == "Not connected"


def test_not_plugged_in_is_no_error(window, ready):
    gone = ready.there.pop(0)
    window.connection.connect_at_start()
    settle(window)
    assert heading(window) == "Not connected" and window.notice.isHidden()
    ready.there.append(gone)                        # plugged in later: as today
    settle(window)
    assert ready.fake.connections == 0 and window.connection.real_button.isEnabled()


@pytest.mark.parametrize("there", [
    dict(), dict(port=PORT, used_by="Pronterface"), dict(port=PORT, unsure=True),
    dict(port=PORT, used_by="the Vector 3 crash guard")])
def test_never_what_the_button_would_not_do(window, monkeypatch, there):
    asked_for = []
    monkeypatch.setattr(window.worker, "connect_to", asked_for.append)
    found(window)
    window.connection._found = None
    window.connection.connect_at_start()
    found(window, **there)
    found(window, PORT)                             # free a moment later: the person decides
    assert not asked_for and window.notice.isHidden()


def test_nothing_chosen_or_switched_off(window, monkeypatch):
    asked_for = []
    monkeypatch.setattr(window.worker, "connect_to", asked_for.append)
    monkeypatch.setattr(ports, "REAL_PRINTER_ALLOWED", False)
    found(window)
    window.connection._found = None
    window.connection.connect_at_start()
    found(window, PORT)
    assert not asked_for


def test_another_printer_is_not_opened(window, ready):
    ready.there[:] = [usb(ready.fake.path, "SOMEBODY-ELSES")]
    window.connection.connect_at_start()
    settle(window)
    assert ready.fake.connections == 0 and window.notice.isHidden()


@pytest.mark.parametrize("does", ["pretend", "list", "stop"])
def test_whoever_does_something_first_decides(window, ready, does):
    panel = window.connection
    panel.connect_at_start()
    if does == "pretend":
        panel.button.click()                        # refused here, where all ports count as real
        run_until(lambda: heading(window) == "Could not connect" and not window.worker.doing)
    elif does == "list":
        panel.change_button.click()
    else:
        window.stop.click()
        run_until(lambda: "not connected" in window.notice.label.text())
    settle(window)
    assert ready.fake.connections == 0 and window.worker.link.state == L.DISCONNECTED


# ---- the whole app, as a program of its own ---------------------------------
WHOLE = """
import os, sys, tempfile
os.environ["VECTOR3_SETTINGS"] = tempfile.mkdtemp(dir=sys.argv[1])
import tests.no_real_ports
from types import SimpleNamespace
import serial.tools.list_ports
from PySide6.QtCore import QTimer
from vector3 import app, chosen, ports, preferences
from vector3.fake_printer import FakePort
fake = FakePort(speed=50)
usb = SimpleNamespace(device=fake.path, serial_number="B7", vid=0x403, pid=0x6001, product="FT232R")
serial.tools.list_ports.comports = lambda: [usb]
ports.is_real = lambda port: True
chosen.write_choice(chosen.Device(fake.path, "B7", 0x403, 0x6001, "FT232R"))
if sys.argv[2] == "on":
    preferences.set_connect_at_start(True)
worker, window = app.PrinterWorker, app.MainWindow
app.PrinterWorker = lambda log_dir: worker(guard_args=["--quiet"], log_dir=sys.argv[1], quiet=0.1)
def make(it):
    made = window(it)
    clock = QTimer(made, interval=50)
    def look():
        if made.connection.heading.text() == "Connected" or clock.left == 0:
            clock.stop()
            print(made.connection.heading.text(), fake.connections, made.notice.isHidden())
            made.close()
        clock.left -= 1
    clock.left = 80
    clock.timeout.connect(look)
    clock.start()
    return made
app.MainWindow = make
code = app.main()
fake.close()
sys.exit(code)
"""


@pytest.mark.parametrize("setting, said", [("on", "Connected 1 True"), ("off", "Not connected 0 True")])
def test_the_whole_app(tmp_path, setting, said):
    copy = start_copy(tmp_path, WHOLE, str(tmp_path), setting)
    try:
        out, errors = copy.communicate(timeout=60)
        assert out.strip() == said and copy.returncode == 0, errors
    finally:
        copy.kill()
        copy.communicate()
