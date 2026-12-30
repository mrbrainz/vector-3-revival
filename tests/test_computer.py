"""What differs between computers is in one place, and only on a Mac is there a real printer (B124).

These run on a Mac that says it is something else. They do not show that the app runs elsewhere.
"""
import re
from pathlib import Path

import pytest
from app_helpers import go, run_until
from PySide6.QtWidgets import QLabel, QPushButton
from test_bed_height import PRINTER
from test_connection import PORT, found, look, plugged_in, usb  # noqa: F401

from vector3 import computer, notify, places, ports, preferences
from vector3 import link as L
from vector3.link import CannotConnect
from vector3.panels import setup as U

ROOT = Path(__file__).parents[1]


@pytest.fixture
def elsewhere(monkeypatch):
    monkeypatch.setattr(computer, "MAC", False)


def shown(widget):
    return " ".join(each.text() for each in widget.findChildren(QLabel) if each.isVisible())


# ---- on the Mac all is as it was ---------------------------------------------
def test_on_the_mac_nothing_has_moved():
    assert computer.MAC and ports.real_allowed()
    assert computer.own_files() == Path.home() / "Library" / "Application Support"
    assert computer.LOCKS == Path("/tmp") and computer.WHO_USES == "/usr/sbin/lsof"
    assert computer.STAY_AWAKE == ("caffeinate", "-ims", "-w")
    assert computer.both_names("/dev/cu.x") == ("/dev/cu.x", "/dev/tty.x")


def test_it_is_all_in_one_place():
    tells = re.compile(r"sys\.platform|platform\.system|/usr/sbin/|/usr/bin/|/bin/ps|caffeinate|Application Support\"|fcntl\.LOCK_NB")
    where = {path.name for path in (ROOT / "vector3").rglob("*.py") if tells.search(path.read_text())}
    # guard.py stands alone, mac_notify.py is only for a Mac, and the pretend printer has a lock of its own.
    assert where - {"guard.py", "mac_notify.py", "fake_printer.py"} == {"computer.py"}


# ---- anywhere else -----------------------------------------------------------
@pytest.mark.parametrize("name", ["/dev/ttyUSB0", "/dev/ttyACM0", "COM3", PORT])
def test_a_real_printer_is_refused_before_anybody_looks(elsewhere, name):
    ports.remember(PRINTER)
    with pytest.raises(CannotConnect, match="only practise for now"):
        ports.check_may_connect(name, find=lambda: pytest.fail("it looked"))


def test_the_worker_does_not_open_one_either(elsewhere, window, monkeypatch):
    opened = []
    monkeypatch.setattr(window.worker.supervisor, "connect", lambda: opened.append(1))
    said = []
    window.worker.problem.connect(said.append)
    window.worker.connect_to("/dev/ttyUSB0")
    run_until(lambda: said)
    assert computer.PRACTICE_ONLY in said[0] and not opened


def test_the_printer_page_offers_practice_only(elsewhere, window):
    go(window, places.PRINTER)
    panel = window.connection
    panel._show_found(ports.Found(PORT, devices=(PRINTER,), chosen=True))
    assert panel.real_detail.text() == computer.PRACTICE_ONLY
    assert not panel.real_button.isEnabled() and panel.button.isEnabled()
    assert not panel.chooser.isVisible() and not panel.change_button.isVisible()
    panel.connect_real()
    panel._real = True
    assert panel.connect_again() and window.worker.link.state == L.DISCONNECTED


def test_it_does_not_look_or_connect_as_it_opens(elsewhere, window, monkeypatch):
    preferences.set_connect_at_start(True)
    panel, asked = window.connection, []
    monkeypatch.setattr(panel, "_look", lambda: asked.append(1))
    monkeypatch.setattr(window.worker, "connect_to", asked.append)
    panel._looking = None
    panel.connect_at_start()
    panel.look_for_printer(at_once=True)
    assert panel._looking is None and not asked


def test_there_is_no_settings(elsewhere, window):
    assert not window.places.buttons[places.SETTINGS].isVisible() and not hasattr(window, "menu")
    assert window.places.buttons[places.HELP].isVisible()


def test_set_up_sends_nobody_where_they_cannot_go(elsewhere, window):
    go(window, places.SET_UP)
    setup = window.setup
    for step in U.NAMES:
        setup.turn_to(step)
        buttons = [each.text() for each in setup.findChildren(QPushButton) if each.isVisible()]
        assert not any("Printer" in each or "PrusaSlicer" in each and "." not in each for each in buttons), step
    setup.turn_to(U.PROFILE)
    assert U.PRACTICE_PROFILE in shown(setup)


def test_set_up_starts_the_practice(elsewhere, window):
    setup = window.setup
    go(window, places.SET_UP)
    setup._ready_said = True
    setup.turn_to(U.CONNECT)
    assert computer.PRACTICE_ONLY in shown(setup) and setup.main.text() == "Start the pretend printer"
    setup.main.click()
    run_until(lambda: window.worker.link.state == L.READY, 60)
    assert not ports.is_real(window.worker.supervisor.port)
    run_until(lambda: U.CONNECT in setup.done())


def test_the_guide_says_whom_it_is_for(elsewhere, window):
    assert computer.PRACTICE_ONLY in window.guide.about.text()


def test_no_mac_notification(elsewhere, monkeypatch):
    monkeypatch.delenv("QT_QPA_PLATFORM", raising=False)
    monkeypatch.setattr(notify, "_send", lambda *_: pytest.fail("sent"))
    notify.tell("a", "b")
