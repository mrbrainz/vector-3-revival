"""First-time setup in the window: from nothing to ready, and leaving and coming back."""
import os
import time

import pytest
from app_helpers import at_real_speed, choose_pla, go, printer, prove, run_until, time_to_cool, where
from PySide6.QtWidgets import QApplication
from test_bed_height import PRINTER
from test_connection import choose, look, plugged_in  # noqa: F401
from test_own_settings import SECOND
from test_paper_test import Person

from vector3 import bed_height, places, ports, proof
from vector3 import link as L
from vector3 import stop_test as T
from vector3.panels import setup as S

SPEED = 25
PICTURES = os.environ.get("SETUP_PICTURES")         # a folder, to look at the screens


def picture(window, name, top=None):
    if not PICTURES:
        return
    window.resize(700, 900)
    window.show_panel(top or window.setup)
    for _ in range(5):
        QApplication.processEvents()
    window._scroll.verticalScrollBar().setValue(0)
    for _ in range(5):
        QApplication.processEvents()
    window.grab().save(os.path.join(PICTURES, f"{name}.png"))


@pytest.fixture
def fast(window):
    """The app's clock runs as fast as the pretend printer."""
    window.worker.supervisor.clock = lambda: time.monotonic() * SPEED
    return window


def settled(window):
    run_until(lambda: not window.worker.doing and not window.worker.in_the_way(), 60)


def practise(window):
    window.connection.button.click()
    window.connection.port.speed = SPEED
    run_until(lambda: window.worker.link.state == L.READY and window.temperatures.bed.value.text() == "21 °C")


def ready_to_start(window):
    panel = window.setup
    if panel.step() == S.BEFORE:
        panel.turn_to(S.BEFORE)
        panel.check.setChecked(True)
        panel.main.click()


def to_start_button(window):
    """To the second page about the Stop test, with the tick."""
    ready_to_start(window)
    panel = window.setup
    panel.turn_to(S.STOP)
    assert panel.main.text() == "Next" and T.MINUTES in panel.text.text()
    panel.main.click()
    assert S.BE_READY in panel.text.text() and S.NEVER_YET in panel.text.text()
    panel.check.setChecked(False)
    assert not panel.main.isEnabled()
    panel.check.setChecked(True)


def begin(window):
    """To the page that asks to move the bed down."""
    to_start_button(window)
    run_until(window.setup.main.isEnabled)
    assert window.setup.main.text() == "Start the Stop test"
    window.setup.main.click()
    wait_page(window, "lower?")


def wait_page(window, page):
    run_until(lambda: window.setup.page == page or window.setup.test is None, 60)
    assert window.setup.page == page, window.setup.note.text()


def press(window):
    panel = window.setup
    run_until(lambda: panel.main.isEnabled(), 60)
    panel.main.click()


def cold_stop(window):
    press(window)
    at = printer(window).actual["Z"]
    run_until(lambda: printer(window).actual["Z"] > at + 3)
    at_real_speed(window.connection.port, window.stop.click, SPEED)
    wait_page(window, "check_bed?")


def to_heat(window):
    begin(window)
    cold_stop(window)
    press(window)
    wait_page(window, "heat?")


def hot_stop(window):
    press(window)
    wait_page(window, "press")
    window.stop.click()
    wait_page(window, "guard?")
    assert not window.setup.main.isEnabled() and "Cooling can take" in window.setup.status.text()
    with window.connection.port.lock:
        printer(window).nozzle.temp = 35


def stop_test(window):
    to_heat(window)
    hot_stop(window)
    press(window)
    run_until(lambda: window.setup.test is None, 60)


def failed(window, words=""):
    panel = window.setup
    run_until(lambda: panel.test is None, 60)
    assert "did not pass" in panel.note.text() or "You did not press STOP in time." in panel.note.text()
    assert words in panel.note.text(), panel.note.text()
    assert not proof.practised() and not list(proof.TESTS.glob("*"))
    assert panel.step() == (S.STOP if window.worker.link.state == L.READY else panel.step())
    run_until(lambda: printer(window).nozzle.target == printer(window).bed.target == 0, 60)


# ---- the whole way -------------------------------------------------------------
def test_from_nothing_to_ready_on_the_pretend_printer(fast):
    window, panel = fast, fast.setup
    assert panel.is_open and panel.step() == S.BEFORE and not panel.at
    panel.main.click()
    assert panel.at == S.BEFORE and not panel.main.isEnabled()
    assert not window.connection.port                       # nothing starts by itself
    picture(window, "1_before", window.connection)
    ready_to_start(window)
    assert panel.step() == S.CONNECT
    picture(window, "2_connect")
    practise(window)
    assert panel.step() == S.STOP and "Practice" in panel.about.text()
    panel.main.click()
    picture(window, "3_stop_test")
    panel.show_commands.click()
    assert "M104 S110" in panel.commands.text() and panel.commands.isVisible()
    picture(window, "3b_commands")
    panel.show_commands.click()

    begin(window)
    assert window.worker.in_the_way()
    picture(window, "4_first_stop")
    cold_stop(window)
    picture(window, "5_did_it_stop")
    press(window)
    wait_page(window, "heat?")
    assert not window.halted.isVisible()
    picture(window, "6_heat")
    press(window)
    wait_page(window, "press")
    picture(window, "7_press_stop")
    window.stop.click()
    wait_page(window, "cooling")
    picture(window, "8_cooling")
    wait_page(window, "guard?")
    picture(window, "9_guard")
    with window.connection.port.lock:
        printer(window).nozzle.temp = 35
    press(window)
    wait_page(window, "silent")
    picture(window, "10_silent")
    run_until(lambda: panel.test is None, 60)
    assert "has passed" in panel.note.text() and proof.practised()
    assert panel.step() == S.LEVEL and not window.halted.isVisible()
    picture(window, "11_level")

    button = window.paper_test.buttons["level"][1]
    with window.connection.port.lock:
        printer(window).nozzle.temp = printer(window).bed.temp = 25
        window.connection.port.speed = 200
    run_until(lambda: "hot a short while ago" in window.paper_test.status.text())     # by the Stop test
    assert not button.isEnabled()
    time_to_cool(window)
    run_until(window.paper_test.buttons["level"][1].isEnabled, 30)
    level = Person(window, (0, 0, 0, 0))
    level.press("level")
    for corner in range(3):
        level.press(f"corner_{corner}")
        while window.paper_test.page != "corner":
            page = window.paper_test.page
            level.press({"pencil": "pencil_fits", "paper": "drags", "near": "slides",
                         "turn": "turned"}[page] if page != "paper" or level.clear() < 0.05 else "loose")
    window.paper_test.leave.click()
    assert panel.step() == S.PAPER
    settled(window)
    person = Person(window)
    run_until(window.paper_test.buttons["start"][1].isEnabled)    # levelling is letting go
    person.run()
    person.press("save")
    assert panel.step() == S.PROFILE
    panel.main.click()
    picture(window, "12_profile")
    run_until(lambda: panel.main.text() == "Done" and not panel.other.isVisible())       # in practice
    panel.main.click()
    assert panel.step() == S.FILAMENT

    assert window.material.standing == "Not chosen"         # the Stop test gave its plastic back
    choose_pla(window)
    run_until(lambda: window.material.standing == "PLA" and window.filament._material == "PLA")
    settled(window)
    load = window.filament
    load.load.click()
    load.checked.click()
    run_until(load.heat.isEnabled)
    window.connection.port.speed = SPEED
    load.heat.click()
    run_until(lambda: printer(window).nozzle.target == 190)
    with window.connection.port.lock:       # only now: warming up unasked sets off the alarm
        printer(window).nozzle.temp = 180
    run_until(lambda: load.step == load.READY and load.feed.isEnabled() and load.settled, 40)
    load.feed.click()
    run_until(lambda: load.step == load.ASK)
    load.good.click()
    run_until(lambda: panel.step() == S.READY)
    assert not panel.is_open and panel.heading.text() == "Set up is done"
    assert "Nothing of it counts for a real printer" in panel.text.text()   # it was only practice
    panel.toggle.click()
    assert panel.is_open
    picture(window, "13_ready")

    # Nothing of this counts for a real printer.
    assert not list(proof.TESTS.glob("*")) and not list(proof.MARKS.glob("*"))
    ports.remember(PRINTER)
    assert not proof.passed(PRINTER.key) and not proof.marks(False) and not proof.measured(False)


def test_a_real_printer_is_locked_until_it_has_passed(fast, plugged_in):  # noqa: F811
    window, panel = fast, fast.setup
    look(window)
    choose(window, "B7001XYZ")
    plugged_in.fake.speed = SPEED
    window.connection.port = plugged_in.fake            # so that the helpers find its printer
    window.connection.real_button.click()
    run_until(lambda: window.worker.link.state == L.READY and panel._reading and panel._reading[1])
    key = bed_height.printer_key()
    choose_pla(window)
    settled(window)
    assert "Practice" not in panel.about.text()
    assert not window.filament.load.isEnabled() and "Stop test first" in window.filament.words.text()
    done = window.worker.ask("M104 S190")
    run_until(done.done)
    assert "Stop test first" in str(done.exception()) and printer(window).nozzle.target == 0
    stop_test(window)
    assert proof.passed(key) and not proof.practised() and panel.step() == S.LEVEL
    run_until(window.filament.load.isEnabled)
    done = window.worker.ask("M104 S190")
    run_until(done.done)
    assert not done.exception()
    window.connection.port = None


# ---- leaving it and coming back ----------------------------------------------------
def test_resumes_where_it_was_left(window, monkeypatch):
    """Everything is read from the settings folder, so a new window knows as much as this one."""
    def again():
        return S.SetupPanel(window.worker)
    ports.remember(PRINTER)
    assert again().step() == S.BEFORE
    prove(PRINTER.key)
    panel = again()
    assert panel.step() == S.CONNECT and not panel.practice
    monkeypatch.setattr(S.L, "READY", window.worker.link.state)         # as if connected
    assert again().step() == S.LEVEL
    panel = again()
    panel.turn_to(S.LEVEL)
    panel.other.click()                                                 # it is level already
    assert again().step() == S.PAPER
    bed_height.save(133.56, 134.1)
    assert again().step() == S.PROFILE                  # measured, but not in use before the setup
    for step in (S.PROFILE, S.FILAMENT):
        panel = again()
        panel.turn_to(step)
        panel.other.click()
    assert again().step() == S.READY and not again().is_open
    ports.remember(SECOND)                              # another printer starts from the top
    assert again().step() == S.BEFORE and again().done() <= {S.CONNECT}
    ports.remember(PRINTER)
    assert again().step() == S.READY


def test_somebody_who_has_been_printing_only_has_the_stop_test_left(window):
    ports.remember(PRINTER)
    bed_height.save(133.56, 134.1)
    panel = window.setup
    panel._refresh()
    assert {S.LEVEL, S.PAPER, S.PROFILE, S.FILAMENT} <= panel.done() and S.STOP not in panel.done()
    prove(PRINTER.key)
    panel._refresh()
    assert panel.step() == S.READY and not panel.is_open
    picture(window, "14_set_up", window.connection)


def test_doing_it_again_locks_the_printer_until_it_passes(fast):
    practise(fast)
    proof.save("", dict.fromkeys(proof.FACTS, True), {}, practice=True)
    for name in (proof.LEVELLED, proof.PROFILE, proof.FILAMENT):
        proof.mark(name, practice=True)
    bed_height.save_practice(133.56, 134.1)
    panel = fast.setup
    panel.again.click()
    panel.main.click()
    assert panel.step() == S.READY and not panel.main.isEnabled()
    panel.check.setChecked(True)
    run_until(panel.main.isEnabled)
    assert proof.practised()
    panel.main.click()
    assert not proof.practised() and panel.test is not None
    run_until(lambda: panel.page == "lower?", 30)
    panel.leave.click()
    failed(fast, "You ended")


# ---- what must not count ---------------------------------------------------------------
def test_person_says_the_bed_did_not_stop(fast):
    practise(fast)
    begin(fast)
    cold_stop(fast)
    assert fast.setup.other.text() == "No, or I am not sure"
    fast.setup.other.click()
    failed(fast, "bed did not stop")


def test_left_between_the_steps(fast):
    practise(fast)
    to_heat(fast)
    fast.setup.leave.click()
    failed(fast, "You ended the test")
    picture(fast, "15_failed")
    assert not {"M104 S110", "M140 S50"} & set(printer(fast).executed)


@pytest.mark.parametrize("how", ["stop", "cable", "disconnect"])
def test_interrupted_between_the_steps(fast, how):
    practise(fast)
    to_heat(fast)
    if how == "stop":
        fast.stop.click()
    elif how == "cable":
        fast.connection.port.unplug()
    else:
        fast.worker.disconnect_printer()
    failed(fast)


@pytest.mark.parametrize("page", ["lower", "press", "silent"])
def test_app_closed_midway(fast, page):
    """With Stop in sight to the last, the heat off, and nothing recorded."""
    practise(fast)
    begin(fast)
    if page == "lower":
        press(fast)
        run_until(lambda: "G28 Z" in printer(fast).executed[-2:])
    else:
        cold_stop(fast)
        press(fast)
        wait_page(fast, "heat?")
        if page == "silent":
            hot_stop(fast)
        press(fast)
        wait_page(fast, page)
        assert printer(fast).nozzle.target == 110 or page == "silent"
    assert fast.stop.isVisible() and fast.stop.isEnabled()
    fast.close()
    run_until(lambda: not fast.isVisible(), 30)
    assert printer(fast).nozzle.target == printer(fast).bed.target == 0
    assert not proof.practised()


def test_stop_during_the_guard_test(fast):
    practise(fast)
    to_heat(fast)
    hot_stop(fast)
    press(fast)
    wait_page(fast, "silent")
    fast.stop.click()
    run_until(fast.halted.isVisible, 40)
    failed(fast)


def test_ending_while_hot_turns_the_heat_off(fast):
    practise(fast)
    to_heat(fast)
    press(fast)
    run_until(lambda: printer(fast).nozzle.target == 110, 30)
    fast.setup.leave.click()
    assert not fast.setup.leave.isEnabled()
    failed(fast, "You ended the test")


def test_heat_waits_for_a_click_and_a_cool_nozzle(fast):
    practise(fast)
    to_heat(fast)
    with fast.connection.port.lock:
        printer(fast).nozzle.temp = 55      # any hotter and the watchdog steps in
    run_until(lambda: "under 45" in fast.setup.status.text())
    assert not fast.setup.main.isEnabled()
    fast.setup._next()
    assert fast.setup.page == "heat?" and printer(fast).nozzle.target == 0


def test_nothing_is_cut_off_and_stop_is_outside(fast):
    for step in ("", *S.NAMES):
        fast.setup.turn_to(step)
        assert fast.setup.heading.text() and fast.setup.at == step
    assert fast.minimumSizeHint().width() <= 700
    assert not where(fast, fast.stop).intersects(where(fast, fast._scroll))
    assert T.MINUTES in S.INTRO
