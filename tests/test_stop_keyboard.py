"""STOP gets the keyboard only when a person goes there with Tab, by the rules of a Mac."""
import pytest
import shiboken6
from app_helpers import go, printer, run_until
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QAbstractButton, QApplication, QDialog, QPushButton
from test_filament import ready_for_an_answer
from test_setup import (begin, cold_stop, fast, practise, to_heat, to_start_button,  # noqa: F401
                        wait_page)

from vector3 import places


@pytest.fixture(params=["keyboard navigation", "without it"])
def mac(request):
    """There a click on a button does not give it the keyboard. With "Keyboard navigation" on, Tab
    goes to the buttons as well, and so does Qt when something with the keyboard hides or goes grey."""
    hints = QApplication.styleHints()
    before = hints.tabFocusBehavior()
    hints.setTabFocusBehavior(Qt.TabFocusBehavior.TabFocusAllControls if request.param == "keyboard navigation"
                              else Qt.TabFocusBehavior.TabFocusTextControls)

    def rules(window):
        for button in window.findChildren(QAbstractButton):
            if button.focusPolicy() != Qt.FocusPolicy.NoFocus:
                button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        window.activateWindow()
        run_until(window.isActiveWindow)
        window.surprises = []
        window.stop.clicked.connect(lambda: window.surprises.append("STOP"))
        return window

    yield rules
    hints.setTabFocusBehavior(before)


def click(button):
    QTest.mouseClick(button, Qt.MouseButton.LeftButton)


def with_the_keyboard(button):
    """As somebody who uses Tab and the Space bar."""
    run_until(lambda: button.isVisible() and button.isEnabled(), 30)
    button.setFocus()
    QTest.keyClick(button, Qt.Key.Key_Space)


def nothing_by_surprise(window):
    for _ in range(3):
        QApplication.processEvents()
    pressed = []
    for button in window.findChildren(QAbstractButton):
        button.pressed.connect(lambda button=button: pressed.append(button.text()))
    stopped = window.worker.link.gate.stopped           # it is, just after the Stop test pressed it
    assert window.focusWidget() is not window.stop
    for key in (Qt.Key.Key_Space, Qt.Key.Key_Return):
        QTest.keyClick(window.focusWidget() or window, key)
    assert not pressed and not window.surprises and window.worker.link.gate.stopped == stopped


# ---- never by itself -----------------------------------------------------------------------
def test_just_after_opening(window, mac):
    nothing_by_surprise(mac(window))


@pytest.mark.parametrize("name", [places.PRINT, places.FILAMENT, places.BED, places.HELP])
def test_leaving_any_place(connected, mac, name):
    """Whatever has the keyboard there, each button in turn."""
    window = mac(connected)
    go(window, name)
    tried = 0
    for button in window.pages[name].findChildren(QAbstractButton):
        if not (button.isVisible() and button.isEnabled()):
            continue
        button.setFocus()
        tried += 1
        other = places.HELP if name != places.HELP else places.PRINT
        click(window.places.buttons[other])
        assert window.place == other
        nothing_by_surprise(window)
        click(window.places.buttons[name])
        assert window.focusWidget() is not window.stop
    assert tried


@pytest.mark.parametrize("how", ["hides", "goes grey", "its box hides", "its box goes grey"])
def test_what_had_the_keyboard_goes(connected, mac, how):
    """The last button of a page, which has STOP as the next in line."""
    window = mac(connected)
    go(window, places.BED)
    run_until(window.bed.bottom.isEnabled)
    button = [each for each in window.pages[places.BED].findChildren(QPushButton)
              if each.isVisible() and each.isEnabled()][-1]
    button.setFocus()
    assert window.focusWidget() is button
    part = button.parentWidget() if "box" in how else button
    part.hide() if "hides" in how else part.setEnabled(False)
    nothing_by_surprise(window)


def test_choosing_the_plastic_and_loading(connected, mac):
    window, panel = mac(connected), connected.filament
    click(window.places.buttons[places.FILAMENT])
    with_the_keyboard(panel.load)
    nothing_by_surprise(window)
    click(window.places.buttons[places.HELP])
    nothing_by_surprise(window)
    click(window.places.buttons[places.FILAMENT])
    if panel.step != panel.PREPARE:                 # asked, or put away
        with_the_keyboard(panel.load)
    with_the_keyboard(panel.checked)
    with_the_keyboard(panel.heat)
    nothing_by_surprise(window)
    run_until(lambda: printer(window).nozzle.target == 190)
    with window.connection.port.lock:
        printer(window).nozzle.temp = 180
    ready_for_an_answer(panel, panel.READY)
    assert not window.surprises and window.focusWidget() is not window.stop


@pytest.mark.parametrize("page", ["start", "lower?", "check_bed?", "heat?"])
def test_the_stop_test_is_not_lost(fast, mac, page):  # noqa: F811
    """Its button goes grey when it is pressed. Moe, 29 December: Space then ended the test."""
    window, setup = mac(fast), fast.setup
    practise(fast)
    if page == "start":
        to_start_button(fast)
    if page == "heat?":
        to_heat(fast)
    elif page != "start":
        begin(fast)
        if page == "check_bed?":
            cold_stop(fast)
    window.surprises.clear()                    # STOP is part of the test itself
    run_until(setup.main.isEnabled, 30)
    setup.main.setFocus()                       # and now somewhere else, before it is pressed
    click(window.places.buttons[places.HELP])
    nothing_by_surprise(window)
    click(window.places.buttons[places.SET_UP])
    with_the_keyboard(setup.main)
    assert not setup.main.isEnabled() or not setup.main.isVisible()
    assert not isinstance(window.focusWidget(), QAbstractButton)        # "End the test" is next to it
    QTest.keyClick(window.focusWidget() or window, Qt.Key.Key_Space)
    assert setup.test is not None and not window.surprises


def test_coming_back_from_another_program(connected, mac):
    """Something that had the keyboard is gone altogether, and the window becomes active again."""
    window = mac(connected)
    extra = QPushButton("x", window.pages[window.place])
    extra.show()
    extra.setFocus()
    shiboken6.delete(extra)
    other = QDialog()
    for _ in range(2):
        other.show()
        other.activateWindow()
        run_until(other.isActiveWindow)
        window.activateWindow()
        run_until(window.isActiveWindow)
        nothing_by_surprise(window)
    other.close()


# ---- always when somebody wants to --------------------------------------------------------------
@pytest.mark.parametrize("mac", ["keyboard navigation"], indirect=True)     # else Tab goes only to text
@pytest.mark.parametrize("key", [Qt.Key.Key_Tab, Qt.Key.Key_Backtab])
def test_tab_reaches_stop_and_space_presses_it(connected, mac, key):
    window = mac(connected)
    for name in (places.PRINT, places.BED, places.HELP):
        click(window.places.buttons[name])
        seen = []
        while window.focusWidget() is not window.stop:
            seen.append(window.focusWidget())
            assert len(seen) < 60, "Tab never came to STOP"
            QTest.keyClick(window.focusWidget() or window, key)
        QTest.keyClick(window.focusWidget(), key)               # and it goes on from there
        assert window.focusWidget() is not window.stop
        QTest.keyClick(window.focusWidget(), Qt.Key.Key_Tab if key == Qt.Key.Key_Backtab else Qt.Key.Key_Backtab)
        assert window.focusWidget() is window.stop
    QTest.keyClick(window.stop, Qt.Key.Key_Space)
    assert window.surprises == ["STOP"]
    run_until(lambda: window.worker.link.gate.stopped)


def test_stop_keeps_the_keyboard_when_the_window_comes_back(connected, mac):
    window = mac(connected)
    window.stop.setFocus(Qt.FocusReason.TabFocusReason)
    other = QDialog()
    other.show()
    other.activateWindow()
    run_until(other.isActiveWindow)
    window.activateWindow()
    run_until(window.isActiveWindow)
    assert window.focusWidget() is window.stop
    other.close()


@pytest.mark.parametrize("name", [places.PRINT, places.HELP])
def test_a_click_on_stop_always_works(connected, mac, name):
    window = mac(connected)
    click(window.places.buttons[name])
    assert window.stop.isEnabled()
    click(window.stop)
    assert window.surprises == ["STOP"]
    run_until(lambda: window.worker.link.gate.stopped)
