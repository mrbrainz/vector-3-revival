"""The "Print a file" area, run against the pretend printer without showing anything."""
import time

import pytest
from app_helpers import carry_on, choose_pla, printer, run_until, wait_reading
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from test_printjob import BODY, CUBE, END, START

from vector3 import link as L
from vector3 import print_words
from vector3 import printjob as P
from vector3.panels.printing import LID, time_left

SPEED = 25


@pytest.fixture
def ready(connected, monkeypatch, tmp_path):
    """Connected, PLA chosen, and a short file waiting to be checked."""
    connected.connection.port.speed = SPEED
    monkeypatch.setattr(type(connected.printing), "clock",
                        staticmethod(lambda: time.monotonic() * SPEED))
    # A shorter warm-up, but not warm enough for the watchdog to find it strange.
    printer(connected).bed.temp, printer(connected).nozzle.temp = 47, 55
    path = tmp_path / "part.gcode"
    path.write_text(START + BODY + END)
    return connected, path


def choose(window, path):
    window.printing.load(str(path))
    run_until(lambda: window.printing._job is not None and not window.printing._doing)


def begin(ready):
    window, path = ready
    choose(window, path)
    window.printing.accept.click()
    window.printing.clear_bed.click()
    assert window.printing.print.isEnabled()
    window.printing.print.click()
    return window.printing


def at(panel, phase):
    run_until(lambda: panel.phase.text() == phase, 20)


def ended(panel, limit=40):
    run_until(lambda: panel._ending is not None, limit)
    assert panel._run is None and panel.ended.isVisibleTo(panel)
    return panel._ending


def test_says_what_is_missing_first(window):
    panel = window.printing
    assert panel.ready.isVisibleTo(panel) and "Connect" in panel.first.text()      # before any file
    assert not panel.print.isEnabled() and not panel.print.isVisibleTo(panel)
    panel.load(str(CUBE))
    assert "plastic first" in panel.why_not.text()
    choose_pla(window)      # the check follows the material by itself
    run_until(lambda: panel._job is not None)
    assert "Line 25" in panel.details.text() and "37 min" in panel.facts.text()
    assert "Connect" in panel.why_not.text() and not panel.print.isEnabled()


def test_both_boxes_must_be_ticked(ready):
    window, path = ready
    panel = window.printing
    choose(window, path)
    assert "no brim" in panel.findings.text() or "Could not tell" in panel.findings.text()
    assert panel.why_not.text() == "Tick both boxes first."
    panel.clear_bed.click()
    assert "warnings" in panel.why_not.text() and not panel.print.isEnabled()
    panel.clear_bed.click(), panel.accept.click()
    assert "Check the printer" in panel.why_not.text() and not panel.print.isEnabled()
    panel.clear_bed.click()
    assert panel.print.isEnabled() and panel.lid.text() == LID and panel.lid.isVisibleTo(panel)
    choose(window, path)                        # chosen again: to be ticked again
    assert not panel.accept.isChecked() and not panel.clear_bed.isChecked()


def test_a_bad_file_cannot_be_printed(ready):
    window, path = ready
    path.write_text(START.replace("S190", "S250") + BODY + END)
    choose(window, path)
    panel = window.printing
    assert "too hot for PLA" in panel.findings.text()
    assert not panel.print.isEnabled() and not panel.accept.isVisibleTo(panel)


def test_prints_to_the_end(ready):
    window, _ = ready
    panel = begin(ready)
    assert not panel.choose.isEnabled()
    at(panel, P.WARMING["bed"])
    assert panel.detail.text().startswith(
        "Warming up the bed to 50 °C. Then the nozzle heats up, and printing starts.")
    assert not window.material.buttons["PLA"].isEnabled()
    at(panel, P.PRINTING)
    run_until(lambda: panel.bar.value() > 5)
    assert "left" in panel.left.text() and window.temperatures.nozzle.target.text() == "Set to 190 °C"
    assert ended(panel).kind == P.FINISHED
    assert printer(window).nozzle.target == printer(window).bed.target == 0
    assert panel.again.isEnabled() and not panel.print.isEnabled()     # tick the boxes again


def test_cancel_asks_first(ready):
    window, _ = ready
    panel = begin(ready)
    at(panel, P.WARMING["bed"])
    wait_reading(window, lambda it: it.nozzle_target > 0)
    panel.cancel.click()
    assert panel.yes.isVisibleTo(panel) and not panel.cancel.isVisibleTo(panel)
    panel.no.click()
    assert panel._run is not None and panel.cancel.isVisibleTo(panel)
    panel.cancel.click()
    panel.yes.click()
    assert panel.phase.text() == "Cancelling..." and "STOP" in panel.detail.text()
    assert ended(panel).kind == P.CANCELLED
    assert printer(window).nozzle.target == 0 and not window.halted.isVisible()


def test_stop_button_ends_the_print(ready):
    window, _ = ready
    panel = begin(ready)
    at(panel, P.PRINTING)
    window.stop.click()
    assert ended(panel).kind == P.STOPPED
    carry_on(window)
    run_until(lambda: "Carry on" not in panel.why_not.text())
    assert panel._run is None and printer(window).nozzle.target == 0


def test_cable_out_then_back(ready):
    window, _ = ready
    panel = begin(ready)
    at(panel, P.WARMING["bed"])
    window.connection.port.unplug()
    ending = ended(panel)
    assert ending.kind == P.FAILED and "may still be on" in panel.ended_detail.text()
    assert "Nothing was printed." in panel.ended_detail.text()
    window.connection.port.plug_in()
    run_until(lambda: panel._ending.heaters_off, 20)
    assert "heaters are off now" in panel.ended_detail.text()
    assert "Nothing was printed." in panel.ended_detail.text()


def test_a_changed_file_is_checked_again_not_printed(ready):
    window, path = ready
    panel = window.printing
    choose(window, path)
    path.write_text(START.replace("S190", "S250") + BODY + END)
    panel.accept.click(), panel.clear_bed.click()
    panel.print.click()
    assert panel._run is None and "changed" in panel.note.text()
    run_until(lambda: panel._job is not None)
    assert not panel._job.check.ok
    assert printer(window).nozzle.target == 0


def test_closing_the_window_during_a_print(ready):
    window, _ = ready
    panel = begin(ready)
    at(panel, P.PRINTING)
    window.close()
    window.end_print.click()
    run_until(lambda: not window.isVisible(), 20)
    assert window.safe_to_close and window.worker.link.state == L.DISCONNECTED
    assert printer(window).nozzle.target == printer(window).bed.target == 0


def asking(window):
    return window._print_question is not None and window._print_question.isVisible()


def sent(window):
    return len(printer(window).executed)


def test_closing_asks_first_and_the_print_goes_on_meanwhile(ready):
    window, _ = ready
    panel = begin(ready)
    at(panel, P.PRINTING)
    window.close()
    box = window._print_question
    assert asking(window) and window.isVisible()
    assert box.defaultButton() is box.escapeButton() is window.keep_printing
    assert not box.isModal() and window.stop.isEnabled()
    before = sent(window)
    run_until(lambda: sent(window) > before + 5)
    assert printer(window).nozzle.target == 190 and not window.worker._closing
    window.close()                                  # again: still only one question
    assert asking(window) and window._print_question is box
    QTest.keyClick(box, Qt.Key.Key_Escape)
    run_until(lambda: not asking(window))
    window.close()
    QTest.keyClick(window.keep_printing, Qt.Key.Key_Space)
    run_until(lambda: not asking(window))
    assert window.isVisible()
    assert ended(panel).kind == P.FINISHED and not window.notice.isVisible()


def test_closing_asks_as_soon_as_print_is_pressed(ready):
    window, _ = ready
    panel = begin(ready)
    window.close()
    assert asking(window)
    window.end_print.click()
    run_until(lambda: not window.isVisible(), 20)
    assert panel._ending is None or panel._ending.kind != P.FINISHED
    assert printer(window).nozzle.target == printer(window).bed.target == 0


@pytest.mark.parametrize("how", ["finished", "stop", "cancelled"])
def test_print_that_ends_while_asking(ready, how):
    window, _ = ready
    panel = begin(ready)
    at(panel, P.PRINTING)
    window.close()
    if how == "stop":
        window.stop.click()
    elif how == "cancelled":
        panel.cancel.click(), panel.yes.click()
    assert ended(panel).kind == {"finished": P.FINISHED, "stop": P.STOPPED,
                                 "cancelled": P.CANCELLED}[how]
    assert not asking(window) and window.isVisible() and not window._closing
    assert panel.ended.isVisibleTo(panel)           # how it went can still be read
    run_until(lambda: "stayed open" in window.notice.label.text())
    window.close()                                  # and now it does not ask
    assert not asking(window)
    run_until(lambda: not window.isVisible(), 20)
    assert printer(window).nozzle.target == printer(window).bed.target == 0


def test_lost_cable_while_asking(ready):
    window, _ = ready
    panel = begin(ready)
    at(panel, P.PRINTING)
    window.close()
    window.connection.port.unplug()
    run_until(lambda: not asking(window), 20)
    assert window.danger.isVisible() and window.isVisible() and not panel.running


@pytest.mark.parametrize("question_open", [False, True])
def test_closing_by_signal_never_asks(ready, question_open):
    window, _ = ready
    panel = begin(ready)
    at(panel, P.PRINTING)
    if question_open:
        window.close()
        assert asking(window)
    window.close_without_asking()
    assert not asking(window)
    run_until(lambda: not window.isVisible(), 20)
    assert window.safe_to_close and printer(window).nozzle.target == printer(window).bed.target == 0


@pytest.mark.parametrize("seconds, words", [
    (None, ""), (30, "Less than a minute left"), (61, "About 1 min left"),
    (36 * 60, "About 35 min left"), (3600, "About 1 h left"), (5000, "About 1 h 25 min left")])
def test_time_left_is_never_too_exact(seconds, words):
    assert time_left(seconds) == words


@pytest.mark.parametrize("seconds, words, short", [
    (None, "", ""), (30, "A few minutes left", "A few minutes left"),
    (119, "At least 1 min left", "1+ min left"), (19.9 * 60, "At least 19 min left", "19+ min left"),
    (39.9 * 60, "At least 35 min left", "35+ min left"), (3600, "At least 1 h left", "1+ h left"),
    (5390, "At least 1 h 25 min left", "1 h 25+ min left")])
def test_a_time_that_is_not_sure_promises_nothing(seconds, words, short):
    assert time_left(seconds, sure=False) == words
    assert print_words.in_the_list(words) == short


def test_waits_until_a_warm_nozzle_has_cooled(ready, monkeypatch):
    # A jump to 170 C with the heat off is a fault, which is not what is tested here.
    monkeypatch.setattr("vector3.safety.HeaterWatch.check", lambda *_: None)
    window, path = ready
    choose(window, path)
    window.printing.accept.click()
    window.printing.clear_bed.click()
    run_until(window.printing.print.isEnabled)
    window.connection.port.speed = 1
    with window.connection.port.lock:
        printer(window).nozzle.temp = 170
    run_until(lambda: not window.printing.print.isEnabled())
    assert "under 100 °C" in window.printing.why_not.text()
    with window.connection.port.lock:
        printer(window).nozzle.temp = 95
    run_until(window.printing.print.isEnabled)
