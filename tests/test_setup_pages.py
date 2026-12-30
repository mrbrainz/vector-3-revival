"""Set up one page at a time, and "press STOP" as it is said in every place."""
import re
import time

import pytest
from app_helpers import at_real_speed, go, printer, run_until, where
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QPushButton
from test_bed_height import PRINTER
from test_paper_test import Person
from test_setup import (SPEED, begin, cold_stop, failed, fast, hot_stop, practise, press,  # noqa: F401
                        to_heat, wait_page)

from vector3 import bed_height, moves, places, ports, proof
from vector3 import link as L
from vector3 import slicer_presets as presets
from vector3.gate import Refused
from vector3.panels import setup as S

ELSEWHERE = [place for place in places.PLACES if place != places.SET_UP]


def shown(window):
    """Every word on the screen."""
    for _ in range(3):
        QApplication.processEvents()
    return "\n".join(each.text() for each in window.findChildren(QLabel) if each.isVisible())


# ---- the list and the pages ---------------------------------------------------------
def test_every_step_can_be_read_and_reading_does_nothing(connected):
    window, panel = connected, connected.setup
    run_until(lambda: not window.worker.doing)
    before = [line for line in printer(window).executed if line != "M105"]
    assert panel.heading.text() == "Next: Before you start" and panel.list.isVisible()
    for step in S.NAMES:
        panel.rows[step][1].click()
        assert panel.at == step and S.NAMES[step] in panel.heading.text() and not panel.list.isVisible()
        if step in (S.LEVEL, S.PAPER, S.PROFILE, S.FILAMENT, S.STOP):
            assert not panel.main.isVisible() and not panel.other.isVisible()       # not its turn
            assert 'This step comes after step 1, "Before you start".' == panel.status.text()
        panel.back.click()
        assert not panel.at and panel.list.isVisible()
    assert panel.step() == S.BEFORE and not proof.marks(True) and not proof.practised()
    assert [line for line in printer(window).executed if line != "M105"] == before


def test_only_the_step_of_now_can_be_marked(connected):
    panel = connected.setup
    proof.save("", dict.fromkeys(proof.FACTS, True), {}, practice=True)
    panel._refresh()
    assert panel.step() == S.LEVEL and "level the bed" in panel.heading.text()
    panel.turn_to(S.FILAMENT)
    panel._press(1)
    panel._go_on(S.FILAMENT, "mark:" + proof.FILAMENT)
    assert not proof.marks(True)
    panel.turn_to(S.LEVEL)
    assert panel.other.text() == "It is already level"
    panel.other.click()
    assert panel.step() == S.PAPER and not panel.at
    panel.turn_to(S.LEVEL)                              # to read it again, and go there
    assert panel.main.isVisible() and not panel.other.isVisible()
    panel.turn_to(S.STOP)
    assert not panel.main.isVisible() and "once every step is done" in panel.status.text()


def test_nothing_is_left_out_of_the_introduction(connected):
    connected.setup.main.click()
    connected.setup.check.setChecked(True)
    connected.setup.main.click()
    run_until(lambda: connected.setup.step() == S.STOP)
    assert connected.setup.heading.text() == "Next: The Stop test, about 10 minutes"
    connected.setup.main.click()
    read = shown(connected)
    assert not connected.setup.check.isVisible()
    connected.setup.main.click()
    read += shown(connected)
    for words in (S.INTRO, S.BE_READY, S.NEVER_YET, "power switch"):
        assert words in read
    assert connected.setup.check.isVisible() and connected.setup.main.text() == "Start the Stop test"


def test_a_quick_double_space_starts_nothing(connected):
    """The same button has other words on the next page."""
    window, panel = connected, connected.setup
    panel._ready_said = True
    panel.check.setChecked(True)
    panel._refresh()
    run_until(lambda: panel.step() == S.STOP)
    window.activateWindow()
    panel.main.setFocus()
    for _ in range(4):
        QTest.keyClick(window.focusWidget() or window, Qt.Key.Key_Space)
    assert panel.at == S.STOP and not panel._second and panel.test is None


# ---- the way back from where a step is done -----------------------------------------------
def test_the_line_shows_only_for_somebody_sent_by_set_up(connected):
    window, panel = connected, connected.setup
    proof.save("", dict.fromkeys(proof.FACTS, True), {}, practice=True)
    panel._refresh()
    go(window, places.BED)
    assert not window.strip.isVisible()
    go(window, places.SET_UP)
    panel.main.click()
    panel.main.click()
    assert window.place == places.BED and window.strip.isVisible()
    assert window.strip.doing.text() == "Step 4 of 7: Tape and level the bed"
    window.strip.button.click()
    assert window.place == places.SET_UP and not panel.at and not window.strip.isVisible()
    go(window, places.BED)                              # by the list: not on an errand any more
    assert not window.strip.isVisible()
    panel.turn_to(S.LEVEL)
    panel.main.click()
    assert window.strip.isVisible()
    go(window, places.HELP)
    assert not window.strip.isVisible()
    go(window, places.BED)
    assert not window.strip.isVisible()


def test_the_line_says_when_the_step_is_done(window):
    panel = window.setup
    panel._ready_said = True
    panel._refresh()
    panel.main.click()
    panel.main.click()
    line, back = window.strip.doing, window.strip.button
    assert line.text() == "Step 2 of 7: Choose and connect your printer" and back.property("role") == ""
    window.connection.button.click()
    run_until(lambda: line.text() == "Step 2 of 7 is done.")
    assert back.property("role") == "main" and window.place == places.PRINTER
    window.connection.port.unplug()             # and not any more
    run_until(lambda: line.text() == "Step 2 of 7: Choose and connect your printer")
    assert back.property("role") == ""


@pytest.mark.parametrize("step, there", [(S.LEVEL, places.BED), (S.PAPER, places.BED), (S.FILAMENT, places.FILAMENT)])
def test_the_other_steps_say_it_too(connected, step, there):
    window, panel = connected, connected.setup
    proof.save("", dict.fromkeys(proof.FACTS, True), {}, practice=True)
    earlier = {S.LEVEL: (), S.PAPER: (proof.LEVELLED,), S.FILAMENT: (proof.LEVELLED, proof.PROFILE)}[step]
    for mark in earlier:
        proof.mark(mark, True)
    if step == S.FILAMENT:
        bed_height.save_practice(133.56, 134.1)
    panel._refresh()
    assert panel.step() == step
    panel.main.click()
    panel.main.click()
    assert window.place == there and S.NAMES[step] in window.strip.doing.text()
    if step == S.PAPER:
        bed_height.save_practice(133.56, 134.1)
        panel._refresh()
    else:
        panel._mark({S.LEVEL: proof.LEVELLED, S.FILAMENT: proof.FILAMENT}[step])
    assert window.strip.doing.text() == f"Step {panel.number(step)} of 7 is done."


# ---- somebody who has done it all before this version ------------------------------------------
@pytest.mark.parametrize("marks", [True, False])
def test_who_was_ready_before_is_asked_for_nothing(window, marks):
    """With the files as the app wrote them then, word for word. Without the marks: from before
    there was a setup at all, and then only the Stop test was added."""
    ports.remember(PRINTER)
    bed_height.save(133.56, 134.1)
    old = "\n".join(("# The Stop test passed on this printer. Delete this file to do it again.", "version = 1",
                     f'printer = "{PRINTER.key}"', "passed = 2026-12-24",
                     "stop_restarted_it_while_the_bed_moved = true", "bed_was_not_at_the_bottom = true",
                     "person_saw_the_bed_stop = true", "stop_was_confirmed_while_hot = true",
                     "both_heaters_cooled_or_stayed_level = true", "guard_turned_the_heat_off = true",
                     "heat_confirmed_off_at_the_end = true", "stopped_at = 46", "highest_after = 83", ""))
    proof.TESTS.mkdir(parents=True, exist_ok=True)
    kept = proof.TESTS / f"{PRINTER.key}.toml"
    kept.write_text(old, encoding="utf-8")
    if marks:
        proof.MARKS.mkdir(parents=True, exist_ok=True)
        (proof.MARKS / f"{PRINTER.key}.toml").write_text(
            "# Steps of the first-time setup that are done.\nfilament_loaded = true\nlevelled = true\n"
            "profile_imported = true\n",
            encoding="utf-8")
    panel = window.setup
    panel._refresh()
    assert panel.step() == S.READY and panel.done() == set(S.NAMES) and panel.finished
    assert panel.standing == "Done" and panel.heading.text() == "Set up is done"
    go(window, places.PRINT)
    assert not window.places.buttons[places.SET_UP].isVisible()         # part of Printer now
    go(window, places.PRINTER)
    panel.toggle.click()                                                # looking changes nothing
    for step in S.NAMES:
        panel.rows[step][1].click()
        panel.back.click()
    panel.again.click()
    panel.main.click()
    panel.back.click()
    assert kept.read_text(encoding="utf-8") == old and proof.passed(PRINTER.key) and panel.step() == S.READY


def test_the_line_makes_room_for_a_job(connected):
    window, panel = connected, connected.setup
    proof.save("", dict.fromkeys(proof.FACTS, True), {}, practice=True)
    panel._refresh()
    panel.turn_to(S.LEVEL)
    panel.main.click()
    assert window.strip.isVisible()
    person = Person(window)
    run_until(window.paper_test.buttons["start"][1].isEnabled)
    person.press("start")
    run_until(lambda: not window.strip.isVisible())
    window.paper_test.leave.click()
    run_until(lambda: window.strip.isVisible() and "Step 4 of 7" in window.strip.doing.text())


# ---- press STOP, from every place ------------------------------------------------------------
@pytest.mark.parametrize("place", [places.SET_UP, *ELSEWHERE])
def test_the_first_stop_from_every_place(fast, place):  # noqa: F811
    window, panel = fast, fast.setup
    practise(window)
    begin(window)
    go(window, place)
    panel.main.click()                              # as if they had just gone there
    at = printer(window).actual["Z"]
    run_until(lambda: printer(window).actual["Z"] > at + 3)
    run_until(lambda: window.places.buttons[places.SET_UP].status == "Watch the bed")
    read = shown(window)
    if place == places.SET_UP:
        assert not window.strip.isVisible() and panel.big.text() == "Press STOP when the bed moves"
    else:
        assert window.strip.doing.text() == "Watch the bed. Press STOP as soon as you see it move."
        assert window.place == place                # the page never changes by itself
    assert not re.search(r"\bnow\b.*STOP|STOP.*\bnow\b|seconds left", read, re.I)
    assert window.stop.isVisible() and window.stop.isEnabled()
    at_real_speed(window.connection.port, window.stop.click, SPEED)
    wait_page(window, "check_bed?")
    assert not window.halted.isVisible()
    if place != places.SET_UP:
        run_until(lambda: window.strip.doing.text() ==
                  "STOP was pressed in time. Did the bed stop? Answer in Set up.")
        window.strip.button.click()
    assert window.place == places.SET_UP and panel.main.text() == "Yes, it stopped"
    assert panel.main.property("role") == (panel.other.property("role") or "") == ""    # neither stands out
    press(window)
    wait_page(window, "heat?")
    assert panel.main.property("role") == "main"


@pytest.mark.parametrize("place", [places.SET_UP, *ELSEWHERE])
def test_the_second_stop_from_every_place(fast, place):  # noqa: F811
    window, panel = fast, fast.setup
    practise(window)
    to_heat(window)
    press(window)
    go(window, place)
    wait_page(window, "press")
    run_until(lambda: window.places.buttons[places.SET_UP].status == "Press STOP now")
    where_ = panel.left if place == places.SET_UP else window.strip.doing
    assert re.search(r"\b1?\d seconds left\.", where_.text()) and where_.isVisible()
    if place == places.SET_UP:
        assert panel.big.isVisible() and panel.big.text() == "PRESS STOP NOW"
    else:
        assert where_.text().startswith("Press STOP now. ")
    window.stop.click()
    run_until(lambda: panel.own_stop)
    run_until(lambda: "seconds left" not in shown(window))
    wait_page(window, "cooling")
    assert not window.halted.isVisible()
    if place != places.SET_UP:
        run_until(lambda: window.strip.doing.text() == "STOP worked. The test goes on in Set up.")
    wait_page(window, "guard?")
    assert window.place == place and panel.test is not None


@pytest.mark.parametrize("place", [places.SET_UP, places.HELP])
def test_not_pressed_in_time(fast, place):  # noqa: F811
    window, panel = fast, fast.setup
    practise(window)
    to_heat(window)
    press(window)
    go(window, place)
    wait_page(window, "press")
    seen = []
    panel.counting.connect(lambda: seen.append(panel.seconds_left))
    run_until(lambda: panel.test is None, 60)
    assert seen == sorted(seen, reverse=True) and seen[0] <= S.T.PRESS_SECONDS
    assert printer(window).nozzle.target == printer(window).bed.target == 0
    assert panel._note == ("You did not press STOP in time. The heat is off. Nothing starts until you press "
                           "a button.")
    failed(window)
    if place == places.HELP:
        assert window.notice.isVisible() and window.notice.label.text() == (
            f"{panel._note} Go to Set up to try again.")
        assert window.place == places.HELP
        go(window, places.SET_UP)                   # which says it too
        assert panel.note.isVisible() and not window.notice.isVisible()
    else:
        assert panel.note.isVisible() and not window.notice.isVisible()
    assert not window.strip.isVisible() and panel.test is None and not panel.at


def test_old_news_is_gone_when_the_next_test_starts(fast):  # noqa: F811
    window, panel = fast, fast.setup
    practise(window)
    begin(window)
    go(window, places.HELP)
    panel.end_test()
    run_until(lambda: "You ended the test" in window.notice.label.text() and window.notice.isVisible())
    begin(window)                                   # as if from Set up, but nobody has looked there
    assert window.place == places.HELP and not window.notice.isVisible()


def test_voiceover_is_told_once(fast, monkeypatch):  # noqa: F811
    window, panel, said = fast, fast.setup, []
    monkeypatch.setattr(panel, "announce", said.append)
    practise(window)
    to_heat(window)
    press(window)
    run_until(lambda: panel.test is None, 60)
    assert said == ["Watch the bed. Press STOP as soon as you see it move.", "Press STOP now."]


def test_time_is_up_before_the_test_says_so(fast, monkeypatch):  # noqa: F811
    window, panel = fast, fast.setup
    practise(window)
    to_heat(window)
    press(window)
    go(window, places.BED)
    wait_page(window, "press")
    panel._press_by = 0
    panel._show_seconds()
    assert window.strip.doing.text() == panel.left.text() == "Time is up. The app is turning the heat off."


def test_the_heat_is_off_only_if_it_is(fast, monkeypatch):  # noqa: F811
    window, panel = fast, fast.setup
    practise(window)
    to_heat(window)
    monkeypatch.setattr(type(window.worker.link.gate.state), "heating", property(lambda _: True))
    panel._over(S.TOO_LATE)
    assert "The heat is off" not in panel._note and "still making sure" in panel._note


@pytest.mark.parametrize("how", ["cable", "ended", "hood"])
@pytest.mark.parametrize("page", ["lower", "press"])
def test_the_strip_never_stays_behind(fast, page, how):  # noqa: F811
    window, panel = fast, fast.setup
    practise(window)
    if page == "press":
        to_heat(window)
        press(window)
    else:
        begin(window)
        window.connection.port.speed = 3
        press(window)
    go(window, places.HELP)
    run_until(lambda: bool(panel.asks), 60)
    if how == "cable":
        window.connection.port.unplug()
    elif how == "ended":
        panel.end_test()
        assert not panel.asks and "ending" in window.strip.doing.text()
    else:
        printer(window).hood_up()
    window.connection.port.speed = SPEED
    run_until(lambda: panel.test is None, 90)
    run_until(lambda: not window.strip.isVisible())
    assert not proof.practised() and "PRESS STOP" not in shown(window)


def test_stop_for_another_reason_still_waits_for_carry_on(fast):  # noqa: F811
    """Only the presses that the test asks for do without the message."""
    window, panel = fast, fast.setup
    practise(window)
    to_heat(window)
    hot_stop(window)
    press(window)
    wait_page(window, "silent")
    window.stop.click()
    run_until(window.halted.isVisible, 40)
    assert not panel.own_stop


def test_all_in_sight_in_the_smallest_window(fast):  # noqa: F811
    window, panel = fast, fast.setup
    window.resize(1, 1)
    practise(window)

    def in_sight(*widgets):
        for _ in range(5):
            QApplication.processEvents()
        area = where(window, window._scroll)
        for each in widgets:
            assert each.isVisible(), each
            if each in (window.stop, window.strip):
                assert window.centralWidget().rect().contains(where(window, each))
                assert not where(window, each).intersects(area)
            else:
                assert area.contains(where(window, each)), each.text()
    in_sight(window.stop, panel.main)
    begin(window)
    in_sight(window.stop, panel.main, panel.text)
    window.connection.port.speed = 3
    press(window)
    run_until(lambda: panel.asks == "watch")
    in_sight(window.stop, panel.big)
    go(window, places.HELP)
    in_sight(window.stop, window.strip)
    go(window, places.SET_UP)
    window.connection.port.speed = SPEED
    at = printer(window).actual["Z"]
    run_until(lambda: printer(window).actual["Z"] > at + 3)
    at_real_speed(window.connection.port, window.stop.click, SPEED)
    wait_page(window, "check_bed?")
    in_sight(window.stop, panel.main, panel.other)
    press(window)
    wait_page(window, "heat?")
    in_sight(window.stop, panel.main)
    press(window)
    wait_page(window, "press")
    in_sight(window.stop, panel.big, panel.left)
    go(window, places.HELP)
    in_sight(window.stop, window.strip)


def yellow(window):
    return [each.text() for each in window.centralWidget().findChildren(QPushButton)
            if each.isVisible() and each.property("role") == "main"]


def measured_printer():
    ports.remember(PRINTER)
    proof.save(PRINTER.key, dict.fromkeys(proof.FACTS, True), {}, practice=False)
    proof.mark(proof.LEVELLED, False)


def test_step_6_goes_to_set_up_prusaslicer_and_back(window, monkeypatch):
    done = S.SetupPanel.done                    # as if the real one is connected, which no test does
    monkeypatch.setattr(S.SetupPanel, "done", lambda panel: done(panel) | {S.CONNECT})
    measured_printer()
    bed_height.save(133.56, 134.1)
    folder = bed_height.SETTINGS / "PrusaSlicer"
    folder.mkdir()
    (folder / "PrusaSlicer.ini").write_text("version = 2.9.8\n")
    monkeypatch.setattr(presets, "is_open", lambda: False)
    panel = window.setup
    panel._ready_said = True
    panel._refresh()
    panel.turn_to(S.PROFILE)
    assert panel.main.text() == "Go to Set up PrusaSlicer" and panel.other.text() == "I set up my slicer myself"
    panel.main.click()
    card = window.slicer
    run_until(lambda: card._doing is None and card.found.page == presets.MISSING)
    assert window.place == places.SETTINGS and window.strip.doing.text() == "Step 6 of 7: Set up PrusaSlicer"
    assert yellow(window) == ["Set up PrusaSlicer"]
    card.main.click()
    assert yellow(window) == []                         # the question
    card.main.click()
    run_until(lambda: card._doing is None and card.found.page == presets.UP_TO_DATE)
    run_until(lambda: window.strip.doing.text() == "Step 6 of 7 is done.")
    assert yellow(window) == ["Back to the steps"]
    window.strip.button.click()
    assert panel.isVisible() and S.PROFILE in panel.done()


def test_step_6_in_practice_has_nothing_to_do(connected):
    panel = connected.setup
    proof.save("", dict.fromkeys(proof.FACTS, True), {}, practice=True)
    proof.mark(proof.LEVELLED, True)
    bed_height.save_practice(133.56, 134.1)
    panel._refresh()
    assert panel.step() == S.PROFILE
    panel.turn_to(S.PROFILE)
    assert panel.main.text() == "Done" and not panel.other.isVisible()
    panel.main.click()
    assert panel.step() == S.FILAMENT


def test_who_comes_to_level_gets_that_button_in_yellow(connected):
    """Larry: the paper test is the next step, not this one."""
    window, panel = connected, connected.setup
    proof.save("", dict.fromkeys(proof.FACTS, True), {}, practice=True)
    go(window, places.BED)
    assert yellow(window) == ["Start the paper test"]
    go(window, places.SET_UP)
    panel._refresh()
    panel.turn_to(S.LEVEL)
    panel.main.click()
    assert window.place == places.BED and yellow(window) == ["Level the corners"]
    window.paper_test.levelled.emit()
    run_until(lambda: window.strip.doing.text() == "Step 4 of 7 is done.")
    assert yellow(window) == ["Back to the steps"]
    window.strip.button.click()
    go(window, places.BED)
    assert yellow(window) == ["Start the paper test"]


@pytest.mark.parametrize("page", ["check_bed?", "guard?"])
def test_after_the_stop_of_the_test_no_page_names_a_button_that_is_not_there(fast, page):  # noqa: F811
    """Moe: Filament said "Press Carry on", but the Stop test goes on by itself."""
    practise(fast)
    if page == "guard?":
        to_heat(fast)
        hot_stop(fast)
    else:
        begin(fast)
        cold_stop(fast)
    for place in ELSEWHERE:
        go(fast, place)
        words = shown(fast)
        assert "Carry on" not in words, (place, [each for each in words.splitlines() if "Carry on" in each])
        assert fast.strip.button.isVisible() and fast.strip.button.text() == "Back to the Stop test"
        if place in (places.PRINT, places.FILAMENT):
            assert 'Press "Back to the Stop test" first.' in words


def test_when_the_test_is_left_after_its_stop_the_pages_name_carry_on(fast):  # noqa: F811
    practise(fast)
    to_heat(fast)
    hot_stop(fast)
    go(fast, places.SET_UP)
    fast.setup.leave.click()
    run_until(lambda: fast.setup.test is None and fast.halted.button.isVisible(), 60)
    for place in (places.PRINT, places.FILAMENT, places.PRINTER):
        go(fast, place)
        if place != places.PRINT:                       # which has the Stop test to name first
            run_until(lambda: "Carry on" in shown(fast).replace(fast.halted.label.text(), ""), 5)
        assert "Stop test is not over" not in shown(fast) and fast.halted.button.isVisible()


def test_the_hood_goes_up_just_before_the_bed_moves(fast, monkeypatch):  # noqa: F811
    """B109: the app asked for STOP for 90 s, while nothing moved."""
    window, panel, link = fast, fast.setup, fast.worker.link
    practise(window)
    begin(window)
    ask, up_at = link.ask, []

    def hood_first(command, *rest, **more):
        if command.startswith("G28"):
            printer(window).hood_up()
            up_at.append(time.monotonic())
        return ask(command, *rest, **more)

    monkeypatch.setattr(link, "ask", hood_first)
    before = printer(window).actual["Z"]
    press(window)
    run_until(lambda: panel.test is None, 60)
    assert 26 < time.monotonic() - up_at[0] < 45        # a good way down may take 26 s, so not sooner
    assert "Is the hood fully down?" in shown(window) and moves.STILL_MOVES in shown(window)
    assert not panel.asks and not proof.practised() and printer(window).actual["Z"] == before
    assert not link.gate.state.homed            # it is not at the bottom, and may go there any moment
    printer(window).close_hood()
    run_until(lambda: printer(window).actual["Z"] > before + 40)        # so it had to be said
    run_until(lambda: link.state == L.READY)
    assert not link.gate.state.homed
    with pytest.raises(Refused, match="does not know where the bed is"):
        moves.gap(window.worker.supervisor)
