"""The page while heat may still be on: from every place, and always with a way back (B66)."""
import time

import pytest
from app_helpers import asked, carry_on, go, heat, printer, run_until, time_to_cool, wait_reading, where
from PySide6.QtCore import QMimeData, QPoint, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QAbstractButton, QApplication, QFileDialog, QPushButton
from test_printing_panel import at, begin, choose, ready  # noqa: F401  (a fixture)

from vector3 import link as L
from vector3 import places, ports
from vector3 import printjob as P
from vector3.panels import trouble


def settle():
    for _ in range(5):
        QApplication.processEvents()


def only_the_page(window):
    """The top bar with Stop, and the danger page. Nothing else, and nothing cut off."""
    settle()
    page, whole = window.danger, window.centralWidget().rect()
    for each in (window.below, window.notice, window.halted, window.strip, window.leaving, *window.panels):
        assert not each.isVisible()
    for each in (window.stop, page.heading, page.how, page.as_hot):
        assert each.isVisible() and whole.contains(where(window, each)), each
    for each in (page.heading, page.how, page.as_hot):                      # all of its words
        words = each.fontMetrics().boundingRect(each.rect(), Qt.TextFlag.TextWordWrap, each.text())
        assert each.height() >= words.height() and each.width() >= words.width()
    assert window.stop.isEnabled() and not where(window, window.stop).intersects(where(window, page))
    assert page.heading.text() == "Switch the printer off now"
    assert window.temperatures.nozzle.isVisible()


def cable_out_while_hot(window):
    wait_reading(window, lambda it: it.nozzle is not None)
    heat(window, "M104 S190")
    wait_reading(window, lambda it: it.nozzle_target == 190 and it.nozzle and it.nozzle > 50)
    window.connection.port.unplug()
    run_until(window.danger.isVisible, 20)


def back_by_itself(window):
    window.connection.port.plug_in()
    run_until(lambda: not window.danger.isVisible(), 30)


@pytest.mark.parametrize("size", [(1, 1), (760, 780)])
def test_from_every_place_and_back_to_it(connected, size):
    connected.resize(*size)
    for name, button in connected.places.buttons.items():
        if not button.isVisible():
            continue
        go(connected, name)
        settle()
        before, moved = connected.size(), len(printer(connected).executed)
        cable_out_while_hot(connected)
        only_the_page(connected)
        assert connected.width() == before.width() and connected.height() <= max(before.height(), 552)
        assert connected.danger.trying.isVisible() and not connected.danger.again.isVisible()
        back_by_itself(connected)
        assert connected.place == name and connected.pages[name].isVisible()
        assert printer(connected).nozzle.target == 0
        sent = printer(connected).executed[moved:]
        assert not [each for each in sent if each.split()[0] in ("G0", "G1", "G28")], sent
        carry_on(connected)


def test_a_printer_that_hangs(connected):
    heat(connected, "M104 S190")
    printer(connected).silent = True
    connected.stop.click()
    run_until(connected.danger.isVisible, 20)
    only_the_page(connected)
    assert connected.danger.happened.text() == "What happened: You pressed STOP."
    printer(connected).silent = False
    run_until(lambda: not connected.danger.isVisible(), 30)
    carry_on(connected)
    assert connected.below.isVisible()


@pytest.mark.parametrize("fault", ["nozzle", "bed", "restart", "hood up"])
def test_faults_that_turn_the_heat_off_are_not_danger(connected, fault):
    heat(connected, "M104 S190")
    if fault == "restart":
        with connected.connection.port.lock:
            printer(connected).reset()
    elif fault == "hood up":                        # it cannot answer, but it can be restarted
        printer(connected).hood_up()
        connected.stop.click()
    else:
        getattr(printer(connected), fault).unplugged = True
    run_until(connected.halted.isVisible, 30)
    assert not connected.danger.isVisible() and connected.below.isVisible()
    assert printer(connected).nozzle.target == 0
    printer(connected).nozzle.unplugged = printer(connected).bed.unplugged = False
    printer(connected).close_hood()


def test_doing_what_it_says_when_the_app_keeps_trying(connected):
    """Switched off, cooled, and switched on again: it finds the printer by itself."""
    cable_out_while_hot(connected)
    page = connected.danger
    assert page.trying.text() == trouble.TRYING and page.after.text() == trouble.BY_ITSELF
    with connected.connection.port.lock:
        printer(connected).reset()                  # off and on
    back_by_itself(connected)
    carry_on(connected)
    heat(connected, "M105")
    assert connected.connection.standing == "Connected"


@pytest.mark.parametrize("why", ["heat", "print", "filament"])
@pytest.mark.parametrize("how", ["cable", "power", "power, port gone"])
def test_the_app_connects_by_itself_as_it_says(ready, why, how):  # noqa: F811
    """With the power off, the printer's USB port may stay or go."""
    window, _ = ready
    fake, port = printer(window), window.connection.port
    if why == "print":
        at(begin(ready), P.PRINTING)
    elif why == "filament":
        time_to_cool(window)                            # it starts at 55 C, and then the page waits
        go(window, places.FILAMENT)
        run_until(window.filament.load.isEnabled)
        window.filament.load.click()
        window.filament.checked.click()
        run_until(window.filament.heat.isEnabled)
        window.filament.heat.click()
        run_until(lambda: fake.nozzle.target)
    else:
        heat(window, "M104 S190")
    if how == "power":
        fake.silent = True
    else:
        port.unplug()
    run_until(window.danger.isVisible, 40)
    assert window.danger.after.text() == trouble.BY_ITSELF
    a_while = time.monotonic() + 3                      # the app has tried a few times in vain
    run_until(lambda: time.monotonic() > a_while)
    assert window.danger.isVisible() and window.danger.after.text() == trouble.BY_ITSELF
    if how != "cable":
        with port.lock:
            fake.reset()                                # switched on: it starts from nothing
        fake.silent = False
    if how != "power":
        port.plug_in()
    run_until(lambda: not window.danger.isVisible(), 40)
    assert window.worker.link.state == L.READY and fake.nozzle.target == 0
    carry_on(window)
    heat(window, "M105")


def test_doing_what_it_says_when_the_app_has_given_up(connected):
    """Disconnecting failed: with the list hidden, the page itself has to be the way out."""
    page = connected.danger
    cable_out_while_hot(connected)
    connected.worker.disconnect_printer()
    run_until(lambda: page.again.isVisible() and page.again.isEnabled(), 30)
    only_the_page(connected)
    assert not page.trying.isVisible() and page.after.text() == trouble.CONNECT
    page.again.setFocus()
    page.again.click()                              # too early: the cable is still out
    assert not page.again.isEnabled() and not isinstance(connected.focusWidget(), QPushButton)
    run_until(lambda: page.again.isEnabled(), 30)
    assert page.isVisible() and page.news.isVisible() and page.news.text() == trouble.NOT_CONNECTED
    assert "SWITCH" not in page.news.text() and "may still" not in page.news.text()
    assert not connected.notice.isVisible()
    connected.connection.port.plug_in()
    page.again.click()
    run_until(lambda: not page.isVisible() and connected.worker.link.state == L.READY, 30)
    assert printer(connected).nozzle.target == 0 and not connected.worker.supervisor.danger
    run_until(lambda: connected.connection.standing == "Connected")
    assert connected.below.isVisible() and not connected.halted.isVisible()
    heat(connected, "M105")


def test_the_real_one_that_is_not_there_says_so(connected):
    panel = connected.connection
    panel._real, panel._found = True, ports.Found()
    assert panel.connect_again() == "Not found. Check the USB cable, and that the printer is switched on."
    panel._real = False


@pytest.mark.parametrize("answer", ["keep", "close"])
def test_closing_during_danger(connected, answer):
    cable_out_while_hot(connected)
    connected.close()
    run_until(lambda: asked(connected), 20)
    only_the_page(connected)
    assert not where(connected, connected.stop).intersects(where(connected, connected._question))
    if answer == "close":
        connected.close_anyway.click()
        assert not connected.isVisible()
        connected.connection.port.plug_in()
        return
    connected.keep_open.click()
    run_until(lambda: not connected.worker.close_in_progress(), 20)
    assert connected.danger.isVisible()
    connected.connection.port.plug_in()
    run_until(lambda: not connected.danger.isVisible() or connected.danger.again.isEnabled(), 30)
    if connected.danger.isVisible():
        connected.danger.again.click()
    run_until(lambda: not connected.danger.isVisible(), 30)
    assert printer(connected).nozzle.target == 0


def test_a_print_with_every_question_open(ready):  # noqa: F811
    """They close, the page covers the print, and afterwards Print says what happened."""
    window, _ = ready
    panel = begin(ready)
    at(panel, P.PRINTING)
    window.close()
    window.printing._ask_for_file()
    assert window._print_question.isVisible()
    window.connection.port.unplug()
    run_until(window.danger.isVisible, 20)
    run_until(lambda: not panel.running, 20)
    only_the_page(window)
    assert not window._print_question.isVisible()
    assert not [each for each in window.findChildren(QFileDialog) if each.isVisible()]
    assert window.danger.happened.text().startswith("What happened: Lost the connection")
    done = len(printer(window).executed)
    back_by_itself(window)
    sent = printer(window).executed[done:]
    assert not [each for each in sent if each.split()[0] in ("G0", "G1", "G28")], sent
    assert window.place == places.PRINT and panel.ended_detail.isVisible()
    carry_on(window)


def test_keys_press_nothing(connected):
    connected.activateWindow()
    go(connected, places.PRINTER)
    pressed = []
    for button in connected.findChildren(QPushButton):
        button.clicked.connect(lambda _=False, button=button: pressed.append(button.text()))
    cable_out_while_hot(connected)
    for step in range(2):
        assert connected.focusWidget() is not None and not isinstance(connected.focusWidget(), QPushButton)
        for key in (Qt.Key.Key_Space, Qt.Key.Key_Return):
            QTest.keyClick(connected.focusWidget(), key)
        if step == 0:
            back_by_itself(connected)
    assert not pressed


# ---- a heater that stays on by itself (Moe, Larry) ------------------------------------------
def a_heater_stays_on(window):
    with window.connection.port.lock:
        printer(window).nozzle.stuck_on = True
    if not window.worker.link.gate.stopped:
        window.stop.click()
    run_until(lambda: window.danger.isVisible() and window.worker.heater_stuck, 60)
    run_until(lambda: window.danger.after.text() == trouble.LEAVE_IT_OFF)


def says(page, *lines):
    """These lines and no others, in this order."""
    shown = [each.text() for each in (page.how, page.as_hot, page.happened, page.trying, page.news, page.after,
                                      page.broken) if each.isVisible()]
    assert shown == [*lines]


KEPT = "What happened: it kept getting hotter with the heat set to off."


def switched_off_and_cooled(window, still_stuck=False):
    with window.connection.port.lock:
        fake = printer(window)
        fake.nozzle.stuck_on = still_stuck
        fake.nozzle.temp = fake.bed.temp = 23
        fake.nozzle.heat = fake.nozzle.arriving = 0
        fake.reset()


@pytest.mark.parametrize("way", ["the port goes with the power", "the port stays: pull the cable",
                                 "only the cable out and in"])
def test_doing_what_it_says_after_a_heater_that_stays_on(connected, way):
    page, port = connected.danger, connected.connection.port
    heat(connected, "M104 S190")
    a_heater_stays_on(connected)
    only_the_page(connected)
    says(page, trouble.HOW_STUCK, trouble.AS_HOT, KEPT, trouble.LEAVE_IT_OFF)
    assert not page.again.isVisible()
    if way == "the port stays: pull the cable":
        switched_off_and_cooled(connected)
        a_while = time.monotonic() + 2
        run_until(lambda: time.monotonic() > a_while)
        says(page, trouble.HOW_STUCK, trouble.AS_HOT, KEPT, trouble.LEAVE_IT_OFF)       # still here
    port.unplug()
    run_until(lambda: page.after.text() == trouble.STAY_BESIDE_IT, 20)
    says(page, trouble.HOW, trouble.AS_HOT, KEPT, trouble.STAY_BESIDE_IT, trouble.BROKEN)
    only_the_page(connected)
    switched_off_and_cooled(connected)
    port.plug_in()
    run_until(lambda: not page.isVisible(), 30)
    run_until(connected.halted.isVisible)
    assert connected.halted.label.text().startswith(trouble.WATCH_IT)
    carry_on(connected)
    heat(connected, "M105")
    assert connected.connection.standing == "Connected"
    connected.stop.click()                              # said once: a later STOP has its own words
    run_until(connected.halted.isVisible)
    assert "Stopped by you." in connected.halted.label.text()


def test_a_heater_that_is_still_stuck_leads_back(connected):
    page, port = connected.danger, connected.connection.port
    heat(connected, "M104 S190")
    a_heater_stays_on(connected)
    port.unplug()
    run_until(lambda: page.after.text() == trouble.STAY_BESIDE_IT, 20)
    switched_off_and_cooled(connected, still_stuck=True)
    port.plug_in()
    run_until(lambda: not page.isVisible(), 30)
    run_until(page.isVisible, 60)
    run_until(lambda: page.after.text() == trouble.LEAVE_IT_OFF, 20)
    says(page, trouble.HOW_STUCK, trouble.AS_HOT, KEPT, trouble.LEAVE_IT_OFF)
    port.unplug()                                       # and it ends with the printer off
    switched_off_and_cooled(connected)
    port.plug_in()
    run_until(lambda: not page.isVisible(), 30)


def test_a_heater_that_stays_on_after_the_app_gave_up(connected):
    """Closing fails, the person keeps the app open: then the button is the way."""
    page, port = connected.danger, connected.connection.port
    heat(connected, "M104 S190")
    a_heater_stays_on(connected)
    connected.worker.disconnect_printer()
    run_until(lambda: page.again.isVisible() and page.again.isEnabled(), 40)
    assert page.after.text() == trouble.STAY_AND_CONNECT and page.broken.isVisible()
    switched_off_and_cooled(connected)
    run_until(lambda: page.again.isEnabled())
    page.again.click()
    run_until(lambda: not page.isVisible(), 40)
    assert connected.notice.isVisible() and connected.notice.label.text() == trouble.WATCH_IT


def test_a_heater_that_stays_on_after_a_print(ready):  # noqa: F811
    window, _ = ready
    panel = begin(ready)
    at(panel, P.PRINTING)
    a_heater_stays_on(window)
    window.connection.port.unplug()
    run_until(lambda: window.danger.after.text() == trouble.STAY_BESIDE_IT, 20)
    switched_off_and_cooled(window)
    window.connection.port.plug_in()
    run_until(lambda: not window.danger.isVisible() and panel.carry_on.isVisible(), 30)
    said = panel.ended_detail.text()
    assert said.count(trouble.WATCH_IT) == 1 and "heaters are off" not in said
    assert not window.halted.isVisible() and not window.notice.isVisible()


def test_another_danger_later_starts_afresh(connected):
    heat(connected, "M104 S190")
    a_heater_stays_on(connected)
    connected.connection.port.unplug()
    run_until(lambda: connected.danger.after.text() == trouble.STAY_BESIDE_IT, 20)
    switched_off_and_cooled(connected)
    back_by_itself(connected)
    carry_on(connected)
    cable_out_while_hot(connected)
    assert connected.danger.after.text() == trouble.BY_ITSELF and "Lost" in connected.danger.happened.text()


def test_keep_open_takes_the_closing_line_away(connected):
    heat(connected, "M104 S190")
    printer(connected).silent = True
    connected.stop.click()
    run_until(connected.danger.isVisible, 30)
    connected.close()
    assert "before closing" in connected.danger.news.text()
    run_until(lambda: asked(connected), 30)
    connected.keep_open.click()
    run_until(lambda: not connected.worker.close_in_progress(), 30)
    run_until(lambda: connected.danger.again.isEnabled())
    assert not connected.danger.news.isVisible() and connected.danger.after.text() == trouble.CONNECT


# ---- the keyboard, as on a Mac -------------------------------------------------------------
@pytest.fixture
def on_a_mac(ready):  # noqa: F811
    """There a click gives a button no keyboard, and with "Keyboard navigation" on Tab goes to
    all of them. When what has the keyboard hides, Qt can then hand it to STOP."""
    window, _ = ready
    hints = QApplication.styleHints()
    before = hints.tabFocusBehavior()
    hints.setTabFocusBehavior(Qt.TabFocusBehavior.TabFocusAllControls)
    for button in window.findChildren(QAbstractButton):
        button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
    window.activateWindow()
    yield ready
    hints.setTabFocusBehavior(before)


def no_button_has_the_keys(window):
    settle()
    assert not isinstance(window.focusWidget(), QAbstractButton), window.focusWidget().text()


def by_key(window, button):
    run_until(button.isEnabled)
    button.setFocus()
    assert window.focusWidget() is button
    QTest.keyClick(button, Qt.Key.Key_Space)


def test_the_keyboard_never_goes_to_stop_by_itself(on_a_mac):
    window, path = on_a_mac
    panel = window.printing
    go(window, places.PRINT)
    choose(window, path)
    panel.accept.click(), panel.clear_bed.click()
    by_key(window, panel.print)
    no_button_has_the_keys(window)
    at(panel, P.PRINTING)
    by_key(window, panel.cancel)
    no_button_has_the_keys(window)
    by_key(window, panel.no)
    no_button_has_the_keys(window)
    panel.cancel.setFocus()
    window.connection.port.unplug()
    run_until(window.danger.isVisible, 30)
    run_until(lambda: not panel.running, 30)
    no_button_has_the_keys(window)
    back_by_itself(window)
    no_button_has_the_keys(window)
    run_until(panel.carry_on.isVisible)
    by_key(window, panel.carry_on)
    no_button_has_the_keys(window)
    assert not window.worker.link.gate.stopped


def test_the_keyboard_after_cancelling(on_a_mac):
    window, _ = on_a_mac
    go(window, places.PRINT)
    panel = begin(on_a_mac)
    at(panel, P.PRINTING)
    by_key(window, panel.cancel)
    by_key(window, panel.yes)
    no_button_has_the_keys(window)
    run_until(lambda: not panel.running, 40)
    no_button_has_the_keys(window)


def test_there_is_no_button_to_say_it_is_off(connected):
    cable_out_while_hot(connected)
    seen = [each.text() for each in connected.danger.findChildren(QPushButton)]
    assert seen == ["Connect and check again"]


def test_no_file_can_be_dropped_meanwhile(connected, monkeypatch):
    go(connected, places.PRINT)
    monkeypatch.setattr(connected.printing, "can_take", lambda files: True)
    data = QMimeData()
    data.setUrls([QUrl.fromLocalFile("/part.gcode")])
    event = QDragEnterEvent(QPoint(5, 5), Qt.DropAction.CopyAction, data, Qt.MouseButton.LeftButton,
                            Qt.KeyboardModifier.NoModifier)
    assert connected._dragged(event) == ["/part.gcode"]
    cable_out_while_hot(connected)
    assert connected._dragged(event) == []
