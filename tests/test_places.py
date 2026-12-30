"""The list of places: everything reached, Stop and the messages always there, and a hot
filament job never ended by a stray click."""
import re
from pathlib import Path

import pytest
from app_helpers import choose_pla, go, heat, printer, prove, run_until, where
from PySide6.QtCore import QPoint
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import QApplication
from test_bed_height import PRINTER
from test_filament import begin, confirmed_off, ended, feed, hot
from test_setup import begin as begin_stop_test
from test_printjob import BODY, END, START
from test_setup import failed, fast, practise, press, to_heat  # noqa: F401

from vector3 import bed_height, places, ports, proof
from vector3 import link as L
from vector3 import window as W
from vector3.gate import NOT_KNOWN
from vector3.panels import setup as S


def listed(window):
    return [name for name, button in window.places.buttons.items() if button.isVisible()]


def on_top(window, widget):
    """It is all in the window, and nothing covers it."""
    middle = widget.mapTo(window, widget.rect().center())
    found = window.childAt(middle)
    return (widget.isVisible() and window.centralWidget().rect().contains(where(window, widget))
            and (found is widget or widget.isAncestorOf(found)))


def everything_done(practice=False):
    if practice:
        proof.save("", dict.fromkeys(proof.FACTS, True), {}, practice=True)
        bed_height.save_practice(133.56, 134.1)
    else:
        ports.remember(PRINTER)
        bed_height.save(133.56, 134.1)
        prove(PRINTER.key)
    for name in (proof.LEVELLED, proof.PROFILE, proof.FILAMENT):
        proof.mark(name, practice=practice)


# ---- the list ------------------------------------------------------------------
def test_every_panel_has_a_place_and_one_place_shows_at_a_time(window):
    assert listed(window) == list(places.PLACES) and window.place == places.SET_UP
    seen = []
    for name in places.PLACES:
        go(window, name)
        shown = [panel for panel in window.panels if panel.isVisible()]
        assert shown and all(window.place_of(panel) == name for panel in shown)
        assert [n for n, b in window.places.buttons.items() if b.isChecked()] == [name]
        seen += shown
        if name == places.FILAMENT:             # its other card shows instead of the first
            window.filament.jam.click()
            assert window.jam.isVisible() and not window.filament.isVisible()
            seen.append(window.jam)
    assert not window.spool.isVisible()         # until there is something to say: see test_spool.py
    seen.append(window.spool)
    assert len(seen) == len(window.panels) and set(seen) == set(window.panels)


def test_a_second_click_changes_nothing(window):
    go(window, places.BED)
    go(window, places.BED)
    assert window.places.buttons[places.BED].isChecked() and window.paper_test.isVisible()


@pytest.mark.parametrize("name", ["connection", "paper_test", "filament"])
def test_setup_leads_to_the_right_place(window, name):
    window.resize(window.minimumSizeHint())
    window.setup.go_to.emit(name)
    panel = getattr(window, name)
    assert panel.isVisible()
    run_until(lambda: where(window, window._scroll).top() - 1 <= where(window, panel).top()
              < where(window, window._scroll).bottom())


def test_the_fixed_parts_show_everywhere_in_the_smallest_window(connected):
    connected._halt("The printer is stopped. " * 3)
    connected.notice.say("Something went wrong. " * 3)
    for size in ((1, 1), (1000, 900)):
        connected.resize(*size)
        for name in listed(connected):
            go(connected, name)
            for _ in range(3):
                QApplication.processEvents()
            for part in (connected.stop, connected.temperatures.nozzle, connected.temperatures.bed,
                         connected.practice, connected.halted, connected.notice,
                         *connected.places.buttons.values()):
                assert on_top(connected, part), (name, part)
            assert connected.stop.isEnabled()
            assert connected._scroll.horizontalScrollBar().maximum() == 0, name


def test_no_setup_page_is_too_wide_for_the_smallest_window(window):
    """These can come later than the first look at how wide everything is."""
    window.resize(1, 1)
    panel = window.setup

    class Test:
        practice = True
        _cancel = type("Never", (), {"is_set": staticmethod(lambda: False), "set": lambda: None})
        cancel = staticmethod(lambda: None)
    panel.test = Test
    for page in S.PAGES:
        panel.page = page
        panel._refresh()
        QApplication.processEvents()
        assert window._scroll.horizontalScrollBar().maximum() == 0, page
    panel.test = None
    for step in (*S.NAMES, S.READY):
        panel.step = lambda done=None, step=step: step
        panel._open = True
        panel._refresh()
        QApplication.processEvents()
        assert window._scroll.horizontalScrollBar().maximum() == 0, step


# ---- how each place stands ---------------------------------------------------------
def says(window, place, words):
    run_until(lambda: window.places.buttons[place].status == words, 30)


def test_each_place_says_how_it_stands(window):
    says(window, places.SET_UP, "Step 1 of 7")
    says(window, places.PRINT, "Not ready")
    says(window, places.FILAMENT, "Not chosen")
    says(window, places.BED, "Not measured")
    says(window, places.PRINTER, "Not connected")
    assert window.places.buttons[places.HELP].status == window.places.buttons[places.SETTINGS].status == ""
    ports.remember(PRINTER)
    bed_height.save(133.56, 134.1)
    window.setup.main.click()
    window.setup.check.setChecked(True)
    window.setup.main.click()
    says(window, places.SET_UP, "Step 2 of 7")
    says(window, places.BED, "Measured")
    window.connection.button.click()
    says(window, places.PRINTER, "Connected")
    says(window, places.SET_UP, "Step 3 of 7")
    assert window.places.buttons[places.PRINT].status == "Not ready"        # no plastic chosen
    choose_pla(window)
    says(window, places.FILAMENT, "PLA")
    says(window, places.PRINT, "Ready")
    window.stop.click()
    says(window, places.PRINTER, "Stopped")
    says(window, places.PRINT, "Not ready")
    run_until(window.halted.isVisible)
    window.halted.button.click()
    says(window, places.PRINT, "Ready")
    says(window, places.BED, "Practice only")       # it is the pretend printer that is connected


def test_never_ready_while_something_stops_a_print(connected, monkeypatch):
    says(connected, places.PRINT, "Ready")
    claim = connected.worker.claim("The test job")
    says(connected, places.PRINT, "Not ready")
    claim.release()
    says(connected, places.PRINT, "Ready")
    printer(connected).hood_up()
    says(connected, places.PRINTER, "Not answering")
    says(connected, places.PRINT, "Not ready")
    printer(connected).close_hood()
    says(connected, places.PRINT, "Ready")
    monkeypatch.setattr(proof, "why_not_print", lambda port, limits: "Do the Stop test first.")
    says(connected, places.PRINT, "Not ready")
    monkeypatch.undo()
    says(connected, places.PRINT, "Ready")
    connected.printing._path = "/not/checked.gcode"
    says(connected, places.PRINT, "Not ready")
    connected.printing._path = None
    monkeypatch.setattr("vector3.panels.printing.too_warm", lambda nozzle: "Too warm.")
    says(connected, places.PRINT, "Not ready")


def could_print(window, tmp_path):
    """A good file and every box ticked, so only the printer can stand in the way."""
    path = tmp_path / "part.gcode"
    path.write_text(START + BODY + END)
    panel = window.printing
    panel.load(str(path))
    run_until(lambda: panel._job is not None and not window.worker.doing)
    panel.accept.setChecked(True)
    panel.clear_bed.setChecked(True)
    run_until(panel.print.isEnabled)
    says(window, places.PRINT, "Ready")
    return panel


@pytest.mark.parametrize("wrong, standing, why", [
    ("hung", "Not answering", "Connect the printer"),
    ("hood", "Not answering", "Connect the printer"),
    ("cable", "Not connected", "Connect the printer"),
    ("unknown", "Not known", "does not answer like a Vector 3"),
    ("stopped", "Stopped", "Carry on"),
    ("danger", "May be hot", "heaters may still be on")])
def test_nothing_wrong_with_the_printer_is_ready(connected, tmp_path, wrong, standing, why):
    panel = could_print(connected, tmp_path)
    fake, port = printer(connected), connected.connection.port
    if wrong == "hung":
        fake.silent = True
    elif wrong == "hood":
        fake.hood_up()
    elif wrong == "unknown":
        connected.worker.link.gate.unknown = NOT_KNOWN.format("")
        connected.worker.state_changed.emit(L.READY)        # as when it has said what it is
    elif wrong == "stopped":
        connected.stop.click()
    else:
        if wrong == "danger":
            heat(connected, "M104 S190")
        port.unplug()
    says(connected, places.PRINTER, standing)
    says(connected, places.PRINT, "Not ready")
    run_until(lambda: why in panel.why_not.text())
    assert not panel.print.isEnabled()
    if wrong == "danger":
        port.plug_in()
        run_until(lambda: not connected.danger.isVisible(), 20)


@pytest.mark.parametrize("sensor", ["nozzle", "bed"])
def test_a_sensor_that_is_not_read_is_not_ready(connected, tmp_path, sensor):
    panel = could_print(connected, tmp_path)
    part = getattr(printer(connected), sensor)
    part.unplugged = True
    says(connected, places.PRINT, "Not ready")
    says(connected, places.PRINTER, "Sensor fault")
    assert not panel.print.isEnabled() and f"the {sensor} temperature" in panel.why_not.text()
    part.unplugged = False
    says(connected, places.PRINTER, "Connected")
    says(connected, places.PRINT, "Ready")
    run_until(panel.print.isEnabled)


def test_danger_shows_in_the_list(connected):
    heat(connected, "M104 S190")
    connected.connection.port.unplug()
    says(connected, places.PRINTER, "May be hot")
    assert connected.printing.standing == "Not ready"
    connected.connection.port.plug_in()
    run_until(lambda: not connected.danger.isVisible(), 20)


def test_every_status_fits(window):
    for button in window.places.buttons.values():
        name, line = button.fonts()
        assert QFontMetrics(name).horizontalAdvance(button.text()) <= button.WIDE - 15
        for words in ("Not measured", "Not connected", "Not answering", "Step 7 of 7", "Not chosen", "Sensor fault"):
            assert QFontMetrics(line).horizontalAdvance(words) <= button.WIDE - 15
    assert window.minimumSizeHint().width() <= 582          # what it was with one long page


# ---- practice --------------------------------------------------------------------
def test_practice_is_said_only_with_the_pretend_printer(window, monkeypatch):
    assert not window.practice.isVisible()
    window.connection.button.click()
    run_until(window.practice.isVisible)            # from the start, not only once it is ready
    assert "PRACTICE" in window.practice.text()
    run_until(lambda: window.worker.link.state == L.READY)
    monkeypatch.setattr(ports, "is_real", lambda port: True)
    window.worker.state_changed.emit(L.READY)
    assert not window.practice.isVisible()
    monkeypatch.undo()
    window.worker.state_changed.emit(L.READY)
    assert window.practice.isVisible()
    window.worker.disconnect_printer()
    run_until(lambda: not window.practice.isVisible())


# ---- set up ----------------------------------------------------------------------
def test_set_up_moves_into_printer_but_not_while_it_is_read(window):
    everything_done()
    window.setup._refresh()
    assert window.setup.finished and window.setup.isVisible() and window.place == places.SET_UP
    go(window, places.PRINT)
    assert listed(window) == [name for name in places.PLACES if name != places.SET_UP]
    assert window.place_of(window.setup) == places.PRINTER
    go(window, places.PRINTER)
    assert window.setup.isVisible() and window.connection.isVisible()
    for mark in proof.MARKS.glob("*"):              # not done any more
        mark.unlink()
    for test in proof.TESTS.glob("*"):
        test.unlink()
    window.setup._refresh()
    assert not window.setup.finished and window.setup.isVisible()       # not under their eyes
    go(window, places.PRINT)
    assert listed(window)[0] == places.SET_UP
    go(window, places.SET_UP)
    assert window.setup.isVisible()


def test_set_up_stays_put_during_a_stop_test(fast):  # noqa: F811
    practise(fast)
    everything_done(practice=True)
    fast.setup._refresh()
    go(fast, places.PRINT)
    go(fast, places.PRINTER)
    fast.setup.again.click()
    fast.setup.main.click()
    fast.setup.check.setChecked(True)
    run_until(fast.setup.main.isEnabled)
    fast.setup.main.click()
    run_until(lambda: fast.setup.page == "lower?", 30)
    go(fast, places.PRINT)
    assert fast.place_of(fast.setup) == places.PRINTER and fast.setup.test is not None
    fast.setup.end_test()
    run_until(lambda: fast.setup.test is None, 30)
    assert fast.place_of(fast.setup) == places.SET_UP and places.SET_UP in listed(fast)


def test_a_stop_test_goes_on_in_another_place(fast):  # noqa: F811
    practise(fast)
    begin_stop_test(fast)
    go(fast, places.HELP)
    assert fast.setup.test is not None and fast.setup.page == "lower?"
    go(fast, places.SET_UP)
    assert fast.setup.main.isVisible() and fast.setup.main.text() == "Move the bed down"


# ---- leaving a hot filament job -----------------------------------------------------
def try_to_leave(window, name=places.PRINT):
    window.places.buttons[name].click()


@pytest.mark.parametrize("step", ["heating", "ready", "ask"])
def test_leaving_a_hot_job_asks_first(connected, step):
    if step == "heating":
        connected.connection.port.speed = 5
        panel = begin(connected)
    else:
        panel = hot(connected)
    if step == "ask":
        feed(connected)
    try_to_leave(connected)
    assert connected.leaving.isVisible() and on_top(connected, connected.stop)
    assert connected.place == places.FILAMENT and panel.isVisible() and panel.step == step
    assert connected.places.buttons[places.FILAMENT].isChecked()
    assert not connected.places.buttons[places.PRINT].isChecked()
    assert printer(connected).nozzle.target == 190

    connected.leaving.stay.click()
    assert not connected.leaving.isVisible() and panel.step == step
    assert printer(connected).nozzle.target == 190

    try_to_leave(connected)
    connected.leaving.leave.click()
    assert connected.place == places.PRINT and not connected.leaving.isVisible()
    ended(connected, "Loading stopped")
    assert confirmed_off(connected)


def test_every_way_out_asks(connected):
    panel = hot(connected)
    for way in (connected.show_guide, lambda: connected.setup.go_to.emit("paper_test"),
                *(lambda name=name: try_to_leave(connected, name)
                  for name in listed(connected) if name != places.FILAMENT)):
        way()
        assert connected.leaving.isVisible() and panel.isVisible() and panel.hot
        try_to_leave(connected, places.FILAMENT)            # as good as "Stay here"
        assert not connected.leaving.isVisible() and panel.hot
    connected.setup.go_to.emit("paper_test")
    connected.leaving.leave.click()
    assert connected.paper_test.isVisible()                 # where they were going
    ended(connected, "Loading stopped")
    assert confirmed_off(connected)


@pytest.mark.parametrize("how", ["stop", "time", "button"])
def test_the_question_goes_when_the_job_ends_by_itself(connected, how):
    panel = hot(connected)
    try_to_leave(connected)
    if how == "stop":
        connected.stop.click()
    elif how == "time":
        panel._deadline = 0
    else:
        panel.leave.click()
    run_until(lambda: not connected.leaving.isVisible())
    assert connected.place == places.FILAMENT and panel.isVisible()
    ended(connected, "Loading stopped")
    run_until(lambda: confirmed_off(connected))
    try_to_leave(connected)                                 # nothing to ask any more
    assert connected.place == places.PRINT


def test_no_question_when_nothing_is_hot(connected):
    go(connected, places.FILAMENT)
    run_until(connected.filament.load.isEnabled)
    connected.filament.load.click()
    go(connected, places.PRINT)
    assert not connected.leaving.isVisible()


def test_heat_off_that_ends_out_of_sight_does_not_move_the_page(connected):
    hot(connected)
    connected.resize(1, 1)
    try_to_leave(connected, places.HELP)
    connected.leaving.leave.click()
    ended(connected, "Loading stopped")
    for _ in range(5):
        QApplication.processEvents()
    assert connected._scroll.verticalScrollBar().value() == 0


@pytest.mark.parametrize("how", ["cable", "close"])
def test_cable_out_or_closing_with_the_question_open(connected, how):
    hot(connected)
    try_to_leave(connected)
    if how == "cable":
        connected.connection.port.unplug()
        run_until(connected.danger.isVisible, 20)
        assert not connected.leaving.isVisible() and on_top(connected, connected.stop)
        connected.connection.port.plug_in()
        run_until(lambda: not connected.danger.isVisible(), 20)
    else:
        connected.close()
        run_until(lambda: not connected.isVisible(), 20)
        assert connected._wanted is None
    assert confirmed_off(connected)


def test_leaving_during_the_hot_part_of_the_stop_test(fast):  # noqa: F811
    """Nobody presses STOP: the heat goes off by itself, and the test does not count."""
    practise(fast)
    to_heat(fast)
    press(fast)
    run_until(lambda: printer(fast).nozzle.target == 110, 30)
    go(fast, places.HELP)
    failed(fast)
    assert fast.place == places.HELP and not proof.practised()
    go(fast, places.SET_UP)
    assert fast.setup.note.isVisible()


# ---- nothing over Stop, and words that are true ------------------------------------------
def test_questions_about_closing_are_not_over_stop(window):
    window.resize(1, 1)
    def clear_of_stop(box):
        stop = window.stop.rect().translated(window.stop.mapToGlobal(QPoint(0, 0)))
        return box.isVisible() and not box.frameGeometry().intersects(stop)
    window._ask_about_print()
    assert clear_of_stop(window._print_question)
    window._heat_not_off("x")                       # not closing: only the danger page
    assert not window._print_question.isVisible() and window._question is None
    window._closing = True
    window._heat_not_off("The printer has not confirmed it yet.")
    assert clear_of_stop(window._question)
    window._question.hide()
    window._closing = False


def test_no_words_say_stop_is_at_the_bottom():
    code = Path(W.__file__).parent
    for file in (*code.glob("*.py"), *code.glob("panels/*.py"), *code.parent.glob("docs/*.md")):
        text = re.sub(r'"\s*f?"|\\?\s*\n\s*', " ", file.read_text())
        text = re.sub(r"\s+", " ", text)
        assert not re.search(r"(?:STOP|red)\b[^.:]{0,40}at the bottom", text), file
        assert "bottom of this window" not in text, file
