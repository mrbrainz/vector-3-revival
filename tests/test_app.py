"""The app window, run against the pretend printer without showing anything."""
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication

from vector3 import link as L
from vector3.app import only_copy
from vector3.fake_printer import FakePort
from vector3.window import MainWindow
from vector3.worker import PrinterWorker

ROOT = Path(__file__).resolve().parents[1]


def run_until(check, limit=8):
    """Let the window run until check() is true."""
    end = time.monotonic() + limit
    while True:
        QApplication.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 10)
        if check():
            return
        assert time.monotonic() < end, "timed out"
        time.sleep(0.002)


@pytest.fixture
def window(tmp_path):
    QApplication.instance() or QApplication([])
    worker = PrinterWorker(poll=0.05, guard_args=["--quiet"], log_dir=tmp_path, start_timeout=3, quiet=0.1)
    made = MainWindow(worker, make_port=lambda: FakePort(speed=50), close_wait=6)
    made.show()
    yield made
    made.safe_to_close = True
    made.close()
    if made.connection.port:
        printer(made).silent = False            # so that tidying up is quick
        made.connection.port.speed = 50
    worker.finish()
    if worker._close_thread:
        worker._close_thread.join(20)
        assert not worker._close_thread.is_alive()
    if made.connection.port:                    # a failed heat-off leaves its guard trying
        subprocess.run(["pkill", "-KILL", "-f", f"guard.py {made.connection.port.path}"])
    made.connection.close_port()
    assert not worker._thread.is_alive()


@pytest.fixture
def connected(window):
    window.connection.button.click()
    run_until(lambda: window.worker.link.state == L.READY
              and window.temperatures.bed.value.text() == "21 °C")
    window.material.buttons["PLA"].click()
    run_until(lambda: window.worker.link.gate.material and not window.connection._doing)
    return window


def printer(window):
    return window.connection.port.printer


def heat(window, *commands):
    for command in commands:
        done = window.worker.ask(command)
        run_until(done.done)
        done.result()


def slow_heat(window):
    """Start an M109 that takes a few seconds. The printer is deaf until it ends."""
    window.connection.port.speed = 10

    def work(supervisor):
        supervisor.expect_busy(60)
        return supervisor.link.ask("M109 S190", timeout=60)
    done = window.worker.submit(work, doing="Heating the nozzle")
    run_until(lambda: printer(window).nozzle.target == 190)
    return done


def test_nothing_connects_by_itself(window):
    soon = time.monotonic() + 0.3
    run_until(lambda: time.monotonic() > soon)
    assert window.worker.link.state == L.DISCONNECTED
    assert window.connection.port is None
    assert window.connection.heading.text() == "Not connected"
    assert "power switch" in " ".join(
        label.text() for label in window.findChildren(type(window.connection.heading)))


def test_shows_live_temperatures(connected):
    temps = connected.temperatures
    assert connected.connection.heading.text() == "Connected"
    assert temps.nozzle.value.text() == "21 °C" and temps.nozzle.target.text() == "Heater off"
    heat(connected, "M104 S190", "M140 S50")
    run_until(lambda: temps.nozzle.value.text() >= "100 °C" and len(temps.nozzle.value.text()) == 6)
    run_until(lambda: temps.bed.value.text() != "21 °C")
    assert temps.nozzle.target.text() == "Heating to 190 °C"
    assert temps.bed.target.text() == "Heating to 50 °C"


def test_hood_up_is_explained_and_old_readings_are_marked(connected, monkeypatch):
    monkeypatch.setattr("vector3.panels.temperatures.OLD_AFTER", 0.5)
    printer(connected).hood_up()
    run_until(lambda: connected.connection.heading.text() == "Not answering")
    assert "hood" in connected.connection.detail.text()
    run_until(lambda: "seconds ago" in connected.temperatures.nozzle.age.text())
    printer(connected).close_hood()
    run_until(lambda: connected.temperatures.nozzle.age.text() == "Live")


def test_stays_responsive_during_m109(connected):
    beats, shown = [], set()
    timer = QTimer(interval=10)
    timer.timeout.connect(lambda: beats.append(time.monotonic()))
    timer.start()
    done = slow_heat(connected)
    begin = len(beats)
    while not done.done():
        run_until(lambda: True)
        shown.add(connected.temperatures.nozzle.value.text())
        connected.resize(620 + len(shown), 560)
        assert connected.worker.link.state == L.READY
    assert done.result()[-1] == "ok"
    beats = beats[begin:]
    assert beats[-1] - beats[0] > 1                     # M109 really did take a while
    assert max(b - a for a, b in zip(beats, beats[1:])) < 0.3
    assert len(shown) > 10                              # and the numbers kept moving


def test_abs_is_shown_locked_and_choice_matches_the_gate(connected):
    locked = connected.material.buttons["ABS"]
    assert not locked.isEnabled() and "locked" in locked.text()
    done = connected.worker.choose_material("ABS")      # even if something got past the button
    run_until(done.done)
    run_until(lambda: connected.notice.isVisible())
    assert "locked" in connected.notice.label.text()
    assert connected.material.buttons["PLA"].isChecked() and not locked.isChecked()
    assert not locked.isEnabled()


def test_closing_turns_both_heaters_off_first(connected):
    heat(connected, "M104 S190", "M140 S50")
    assert printer(connected).nozzle.target == 190 and printer(connected).bed.target == 50
    connected.close()
    assert connected.isVisible()                        # waits for the printer's answer
    run_until(lambda: not connected.isVisible())
    assert printer(connected).nozzle.target == 0 and printer(connected).bed.target == 0
    assert {"M104 S0", "M140 S0"} <= set(printer(connected).executed)
    assert connected._question is None


def test_closing_without_connecting_just_closes(window):
    window.close()
    run_until(lambda: not window.isVisible())


def test_closing_during_start_up_does_not_wait_for_it(window):
    window.connection._make_port = lambda: FakePort(speed=1)
    window.connection.button.click()
    run_until(lambda: window.connection.heading.text() == "Starting up")
    window.close()
    run_until(lambda: not window.isVisible(), limit=3)


def asked(window):
    return window._question is not None and window._question.isVisible()


def test_says_so_if_heat_off_failed_and_stays_open(connected):
    heat(connected, "M104 S190")
    printer(connected).silent = True
    connected.close()
    run_until(lambda: asked(connected), limit=15)
    assert "could not turn the heaters off" in connected._question.text()
    assert "power switch" in connected._question.informativeText().lower()
    assert "may still be on" in connected.danger.label.text()
    connected.keep_open.click()
    assert connected.isVisible() and not asked(connected)
    run_until(lambda: not connected.worker._close_in_progress(), limit=15)

    printer(connected).silent = False
    connected.close()                                   # trying again now works
    run_until(lambda: not connected.isVisible(), limit=20)
    assert printer(connected).nozzle.target == 0


def test_can_close_anyway_after_switching_off(connected):
    heat(connected, "M104 S190")
    printer(connected).silent = True
    connected.close()
    run_until(lambda: asked(connected), limit=15)
    connected.close_anyway.click()
    assert not connected.isVisible()


def test_says_so_if_closing_is_slow_then_closes_when_confirmed(connected, monkeypatch):
    real = connected.worker.supervisor.close
    monkeypatch.setattr(connected.worker.supervisor, "close", lambda: (time.sleep(1), real())[1])
    connected._patience.setInterval(200)
    connected.close()
    run_until(lambda: asked(connected))
    assert "not confirmed" in connected._question.informativeText()
    run_until(lambda: not connected.isVisible())


def test_dropped_work_does_not_leave_the_window_wrong(window, monkeypatch):
    release = threading.Event()
    blocked = window.worker.submit(lambda _: release.wait(5))
    monkeypatch.setattr(window.worker, "_close", lambda: None)
    window.connection.button.click()
    window.material.buttons["PLA"].click()
    window._patience.setInterval(50)
    window.close()
    run_until(lambda: asked(window))
    window.keep_open.click()
    release.set()
    run_until(blocked.done)
    run_until(window.connection.button.isEnabled)
    assert not window.material.buttons["PLA"].isChecked()


def test_closing_during_m109_ends_with_heat_off(connected):
    slow_heat(connected)
    later = connected.worker.ask("M104 S200")           # waiting work must not heat it again
    connected.close()
    assert later.cancelled() and connected.worker.ask("M104 S200").cancelled()
    run_until(lambda: not connected.isVisible(), limit=20)
    assert printer(connected).nozzle.target == 0
    assert "M104 S200" not in printer(connected).executed


def test_work_already_running_cannot_leave_heat_on(connected):
    def work(supervisor):
        time.sleep(0.5)
        supervisor.link.ask("M104 S190")
    done = connected.worker.submit(work)
    run_until(lambda: connected.worker._doing)
    connected.close()
    run_until(lambda: not connected.isVisible())
    run_until(done.done)
    assert printer(connected).nozzle.target == 0


def test_stop_is_shown_until_carry_on(connected):
    heat(connected, "M104 S190")
    connected.worker.stop_printer("Testing.")
    run_until(connected.halted.isVisible)
    assert "Heaters are off" in connected.halted.label.text()
    assert printer(connected).nozzle.target == 0
    connected.halted.button.click()
    assert not connected.halted.isVisible()
    heat(connected, "M104 S190")                        # and work goes on


def test_lost_cable_while_hot_warns_until_heat_is_off(connected):
    heat(connected, "M104 S190")
    connected.connection.port.unplug()
    run_until(connected.danger.isVisible)
    assert "power switch" in connected.danger.label.text().lower()
    run_until(lambda: "keeps trying" in connected.connection.detail.text())
    assert not connected.connection.button.isVisible()
    connected.connection.port.plug_in()                 # it reconnects by itself
    run_until(lambda: connected.halted.isVisible() and not connected.danger.isVisible())
    assert connected.worker.link.state == L.READY
    assert printer(connected).nozzle.target == 0


def test_reconnects_after_losing_a_cold_printer(connected):
    connected.connection.port.unplug()
    run_until(connected.connection.button.isVisible)
    connected.connection.button.click()                 # still unplugged
    run_until(lambda: "Could not open" in connected.notice.label.text()
              and connected.connection.button.isEnabled())
    assert not connected.danger.isVisible()
    connected.connection.port.plug_in()
    connected.connection.button.click()
    run_until(lambda: connected.connection.heading.text() == "Connected")


# ---- only one copy, as real separate programs -------------------------------
def start_copy(home, code):
    env = {**os.environ, "HOME": str(home), "QT_QPA_PLATFORM": "offscreen",
           "PYTHONUNBUFFERED": "1"}
    return subprocess.Popen([sys.executable, "-c", code], cwd=ROOT, env=env, text=True,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE)


FIRST = """
import sys
from PySide6.QtCore import QTimer
from vector3 import app
shown = app.MainWindow.show
app.MainWindow.show = lambda self: (shown(self), QTimer.singleShot(0, lambda: print("open")))
sys.exit(app.main())
"""
SECOND = """
import sys
from PySide6.QtWidgets import QMessageBox
from vector3 import app
QMessageBox.warning = lambda *words: print(words[-1])
def never(*_, **__): raise AssertionError("a second copy opened")
app.MainWindow = app.PrinterWorker = never
sys.exit(app.main())
"""


def test_second_copy_refuses_to_start(tmp_path):
    copies = [start_copy(tmp_path, FIRST)]
    try:
        assert copies[0].stdout.readline().strip() == "open"
        copies.append(start_copy(tmp_path, SECOND))
        said, errors = copies[1].communicate(timeout=20)
        assert copies[1].returncode == 1 and "already open" in said, errors
        assert copies[0].poll() is None                 # the first is unharmed

        copies[0].send_signal(signal.SIGTERM)           # asks it to close, the safe way
        assert copies[0].wait(10) == 0
        copies.append(start_copy(tmp_path, FIRST))      # and now there is room again
        assert copies[2].stdout.readline().strip() == "open"
    finally:
        for copy in copies:
            copy.kill()
            copy.communicate()


def test_lock_is_released(tmp_path):
    held = only_copy(tmp_path / "deep" / "app.lock")
    assert held and only_copy(tmp_path / "deep" / "app.lock") is None
    held.close()
    again = only_copy(tmp_path / "deep" / "app.lock")
    assert again
    again.close()
