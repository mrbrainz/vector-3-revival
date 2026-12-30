"""The cards of the Bed page: the keys, the half second, and what shows elsewhere meanwhile."""
import pytest
from app_helpers import go, printer, run_until
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QKeyEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QAbstractButton, QApplication, QLineEdit
from test_bed_height import files  # noqa: F401  (temporary copies of everything saved)
from test_levelling import Leveller
from test_paper_test import connected_person, nothing_saved, safe  # noqa: F401

from vector3 import bed_height, places, style
from vector3 import link as L
from vector3.panels.bed_pictures import HOOD_DOWN, HOOD_UP, PAPER, PENCIL, SHEETS
from vector3.panels.paper_test import QUESTIONS, SETTLE_SECONDS
from vector3.paper_test import MOST_SHEETS, POINTS

KEYS = {1: Qt.Key.Key_1, 2: Qt.Key.Key_2, 3: Qt.Key.Key_3}


@pytest.fixture
def person(connected_person):  # noqa: F811
    connected_person.reads_on = False
    return connected_person


@pytest.fixture
def leveller(person):
    each = Leveller(person.window, (-0.1,) * len(POINTS))
    each.reads_on = False
    return each


def key(person, which, **more):
    """As a person would: to whatever has the keyboard."""
    window = person.window
    window.activateWindow()
    run_until(window.isActiveWindow)
    QTest.keyClick(window.focusWidget() or window, which, **more)


def read_on(person):
    person.reads_on = True
    person.settle()
    person.reads_on = False


def to_paper(person):
    person.press("start")
    while person.panel.page == "pencil":
        read_on(person)
        person.press("pencil_fits")
    read_on(person)


def sent(person):
    """All that may move, heat or stop something. The questions about the heat go on."""
    return [line for line in printer(person.window).executed if not line.startswith("M105")]


# ---- the cards -----------------------------------------------------------------------------
def test_the_first_time_every_step_has_a_card(person):
    panel = person.panel
    person.press("start")
    seen = []
    while panel.next.isVisible():
        assert not any(button.isVisible() for page, button in panel.buttons.values())
        seen.append(panel.picture.kind)
        panel.next.click()
    assert seen == [HOOD_UP, PENCIL, HOOD_DOWN]
    assert panel.heading.text() == "Did the pencil fit?" and panel.map.isVisible()
    assert panel.where.text() == "Paper test, point 1 of 4: front left"
    while panel.page == "pencil":
        read_on(person)
        person.press("pencil_fits")
    seen = []
    while panel.next.isVisible():
        seen.append(panel.picture.kind)
        panel.next.click()
    assert seen == [HOOD_UP, PAPER, HOOD_DOWN] and panel.heading.text() == "How did the paper feel?"
    assert panel.last.text() == "Paper out and hood fully closed? Then answer."


def test_later_it_is_one_short_card(person):
    panel = person.panel
    person.reads_on = True
    person.press("start")
    while person.panel._run.point == 0:
        person.step()
    person.reads_on = False
    while panel.page == "pencil":
        assert not panel.next.isVisible()
        person.step()
    assert not panel.next.isVisible() and panel.buttons["drags"][1].isVisible()
    assert panel.text.text().splitlines() == [
        "Lift the hood.", "Slide the paper under the nozzle and move it about.", "Take the paper out."]
    assert panel.last.text() == "Close the hood fully, then answer."      # the last thing before the answers
    assert panel.last.y() < panel.answers["paper"].y()


def test_each_step_again_until_the_test_ends(person):
    panel = person.panel
    person.reads_on = True
    person.press("start")
    while panel._run.point == 0:
        person.step()
    person.reads_on = False
    panel.each.click()
    assert panel.next.isVisible() and panel.picture.kind == HOOD_UP
    for _ in range(2):                              # and for the questions after this one
        read_on(person)
        person.step()
        assert panel.next.isVisible()
    panel.leave.click()
    run_until(panel.buttons["start"][1].isEnabled, 30)
    person.press("start")
    assert not panel._each


def test_turning_a_card_sends_nothing(person):
    person.press("start")
    before, at = sent(person), dict(printer(person.window).actual)
    for _ in range(2):
        while person.panel.next.isVisible():
            key(person, Qt.Key.Key_Space)
        if person.panel.each.isVisible() and not person.panel._each:
            person.panel.each.click()
    assert person.panel.at_answers and sent(person) == before and printer(person.window).actual == at


def test_only_the_card_shows_during_a_test(person):
    window, panel = person.window, person.panel
    assert window.bed.isVisible() and panel.tuning.isVisible()
    assert panel.y() < window.bed.y() and window.bed.title() == "Move the bed by hand"
    person.press("start")
    assert not window.bed.isVisible() and not panel.tuning.isVisible()
    panel.leave.click()
    run_until(lambda: window.bed.isVisible() and panel.tuning.isVisible(), 30)


def test_uneven_points_lead_to_levelling(person):
    """The way that the review names has to work, and its buttons stand in the order of the list."""
    panel = person.panel
    person.reads_on, person.tilt = True, (0, .2, -.1, 0)
    result = person.run()
    assert result.can_save and "press Do not save, then Level the corners." in panel.text.text()
    names = [panel.buttons[f"again_{place}"][1].text().lower() for place in range(len(POINTS))]
    assert names == [name for name, _, _ in POINTS]
    at = [panel.text.text().index(f"{name}: ") for name in names]
    assert at == sorted(at)
    person.press("discard")
    run_until(panel.buttons["level"][1].isEnabled, 30)
    assert panel.title() == "Paper test"
    person.press("level")
    assert panel.page == "corner" and panel.title() == "Level the corners"
    panel.leave.click()
    run_until(lambda: panel.title() == "Paper test" and not person.window.worker.in_the_way(), 30)


def test_even_points_say_nothing_about_levelling(person):
    person.reads_on, person.tilt = True, (0, 0, 0, 0)
    person.run()
    assert "Level the corners" not in person.panel.text.text()


def test_all_the_sheets_come_out(person):
    """One left in would make the next height wrong."""
    panel = person.panel
    person.reads_on, person.tilt = True, (.35, .35, 0, 0)
    person.press("start")
    while panel._run.point == 0:
        person.step()
    while panel._run.sheets == 1:
        person.step()
    assert "Take all the sheets out." in panel.text.text().splitlines()
    person.reads_on = False
    panel.each.click()
    cards = [panel.heading.text()]
    while panel.next.isVisible():
        panel.next.click()
        cards.append(panel.heading.text())
    assert "Take all the sheets out. Close the hood fully." in cards


def sheets_drawn(picture):
    """The lines of paper to the left of the nozzle, counted in the drawing itself."""
    image, paper = picture.grab().toImage(), QColor(style.colours()["accent"])
    ratio = image.devicePixelRatio()

    def is_paper(y):
        at = image.pixelColor(round(44 * ratio), y)
        return all(abs(a - b) < 60 for a, b in zip(at.getRgb()[:3], paper.getRgb()[:3], strict=True))
    rows = [is_paper(y) for y in range(round(86 * ratio))]
    return sum(now and not before for before, now in zip([False, *rows], rows, strict=False))


@pytest.mark.parametrize("dark", [False, True])
def test_the_picture_has_as_many_sheets_as_the_words(person, monkeypatch, dark):
    """Moe, 29 December: it had two for every number, so one sheet was forgotten."""
    monkeypatch.setattr(style, "is_dark", lambda: dark)
    panel = person.panel
    to_paper(person)
    panel.each.click()
    for sheets in range(1, MOST_SHEETS + 1):
        seen = 0
        while panel.next.isVisible():
            if panel.picture.kind in (PAPER, SHEETS):
                words = panel.heading.text()
                assert ("the paper" if sheets == 1 else f"{sheets} sheets") in words
                assert sheets_drawn(panel.picture) == sheets, words
                seen += 1
            panel.next.click()
        assert seen == (1 if sheets == 1 else 2)        # "Add a sheet" and "Slide the 2 sheets"
        assert panel._run.sheets == sheets
        if sheets < MOST_SHEETS:
            while panel._run.sheets == sheets:          # the bed may come up a little first
                read_on(person)
                person.press("loose")


def test_the_way_out_is_small_and_at_the_right_on_every_card(person):
    panel = person.panel
    person.window.connection.port.speed = 5
    panel.buttons["start"][1].click()
    run_until(lambda: panel.page == "wait" and panel.leave.isVisible())
    QApplication.processEvents()
    first = panel.leave.geometry()
    person.window.connection.port.speed = 200
    person.settle()
    QApplication.processEvents()
    assert panel.next.isVisible() and panel.leave.geometry() == first and first.width() < panel.width() / 2


# ---- the keys --------------------------------------------------------------------------------
def test_every_key_presses_its_answer(person, monkeypatch):
    to_paper(person)
    asked = []
    monkeypatch.setattr(person.panel, "_answer", lambda method, *args: asked.append((method.__qualname__, args)))
    for number in KEYS:
        key(person, KEYS[number])
    clicked, asked[:] = list(asked), []
    for name in ("loose", "drags", "stuck"):
        person.panel.buttons[name][1].click()
    assert len(asked) == 3 and clicked == asked


def test_a_key_answers_once_and_not_while_the_bed_moves(person):
    panel = person.panel
    person.press("start")
    read_on(person)
    person.window.connection.port.speed = 5
    key(person, KEYS[1])
    assert panel._moving and panel.heading.text() == "The bed is moving"
    assert panel.text.text() == "Keep the hood closed and your hands clear."
    again, submit = [], panel._submit
    panel._submit = lambda *args: (again.append(args), submit(*args))
    for number in KEYS:
        key(person, KEYS[number])
    key(person, Qt.Key.Key_Space)
    assert panel._moving and not any(b.isVisible() for _, b in panel.buttons.values())
    person.window.connection.port.speed = 200
    person.settle()
    assert panel.running and not person.window.worker.link.gate.stopped
    assert not again


@pytest.mark.parametrize("when", ["on a card to read", "elsewhere", "another key too", "held down", "stopped",
                                  "typing", "on the review"])
def test_a_key_that_must_do_nothing(person, monkeypatch, when):
    window, panel = person.window, person.panel
    more, extra = {}, None
    if when == "on the review":
        person.reads_on = True
        person.run()
    else:
        person.press("start")
        if when != "on a card to read":
            read_on(person)
    asked = []
    monkeypatch.setattr(panel, "_answer", lambda *args: asked.append(args))
    monkeypatch.setattr(panel, "_submit", lambda *args: asked.append(args))
    page = panel.page
    if when == "elsewhere":
        go(window, places.HELP)
    elif when == "another key too":
        more = {"modifier": Qt.KeyboardModifier.ControlModifier}
    elif when == "stopped":
        window.worker.link.gate.stopped = True
    elif when == "typing":
        extra = QLineEdit(panel)
        extra.show()
        extra.setFocus()
    if when == "held down":
        for _ in range(3):
            QApplication.sendEvent(window.focusWidget(), QKeyEvent(
                QEvent.Type.KeyPress, Qt.Key.Key_1, Qt.KeyboardModifier.NoModifier, "1", True))
    else:
        for number in KEYS:
            key(person, KEYS[number], **more)
    if when == "stopped":
        window.worker.link.gate.stopped = False
    assert asked == [] and panel.page == page
    assert extra is None or extra.text() == "123"


def test_space_never_answers_nor_stops(person):
    """Not when the last card is turned in a hurry, nor when the bed starts to move."""
    panel, window = person.panel, person.window
    person.press("start")
    for _ in range(8):
        key(person, Qt.Key.Key_Space)
    assert panel.at_answers and panel.page == "pencil"
    before = sent(person)
    window.connection.port.speed = 5
    panel.buttons["pencil_fits"][1].click()
    for _ in range(3):
        key(person, Qt.Key.Key_Space)
    assert panel._moving and not window.worker.link.gate.stopped and panel.running
    window.connection.port.speed = 200
    person.settle()
    assert len(sent(person)) > len(before)


# ---- the half second -------------------------------------------------------------------------
def test_two_quick_presses_never_skip_a_card(person):
    panel = person.panel
    person.press("start")
    panel.settle_seconds = 60
    for press in (lambda: key(person, Qt.Key.Key_Space), panel.next.click):
        panel._since = 0.0                          # it has been there for a while
        card = panel._card
        press()
        press()
        assert panel._card == card + 1
    assert SETTLE_SECONDS == 0.5


def test_holding_space_turns_one_card(person):
    panel = person.panel
    person.press("start")
    person.window.activateWindow()
    run_until(person.window.isActiveWindow)
    assert person.window.focusWidget() is panel.next
    for number in range(20):
        QApplication.sendEvent(person.window.focusWidget(), QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_Space, Qt.KeyboardModifier.NoModifier, " ", number > 0))
    QTest.keyRelease(person.window.focusWidget(), Qt.Key.Key_Space)
    assert panel._card == 1


@pytest.mark.parametrize("how", ["key", "click"])
def test_an_answer_in_a_hurry_does_not_count(person, how):
    panel = person.panel
    person.press("start")
    panel._since = 0.0
    read_on(person)                                 # the question has only just come
    panel.settle_seconds = 60
    before = sent(person)

    def answer():
        key(person, KEYS[1]) if how == "key" else panel.buttons["pencil_fits"][1].click()

    answer()
    assert not panel._moving and sent(person) == before
    panel._since = 0.0
    answer()
    assert panel._moving
    panel.settle_seconds = 60
    run_until(lambda: not panel._moving and not panel._doing, 30)
    assert not panel.settled                        # a new check: it starts again


def test_ending_the_test_counts_at_once(person):
    person.press("start")
    person.panel.settle_seconds = 60
    person.panel.leave.click()
    run_until(lambda: not person.panel.running and not person.window.worker.in_the_way(), 30)
    assert safe(person.window)


# ---- the corners -----------------------------------------------------------------------------
def test_a_corner_is_chosen_on_the_map_or_by_key(leveller):
    panel = leveller.panel
    leveller.press("level")
    assert panel.page == "corner" and not panel.next.isVisible() and panel.map.isVisible()
    QTest.mouseClick(panel.map, Qt.MouseButton.LeftButton, pos=QPoint(75, 55))      # not a corner
    assert not panel._moving
    QTest.mouseClick(panel.map, Qt.MouseButton.LeftButton, pos=panel.map._spot(1).toPoint())
    leveller.settle()
    assert panel._run.point == 1 and panel.where.text() == "Levelling: front right"
    QTest.mouseClick(panel.map, Qt.MouseButton.LeftButton, pos=panel.map._spot(0).toPoint())
    assert not panel._moving                        # not while another question shows
    leveller.reads_on = True
    leveller.settle()
    while panel.page != "corner":
        leveller.press({"pencil": "pencil_fits", "paper": "drags", "near": "tight", "high": "lowered",
                        "turn": "turned"}[panel.page])
    assert panel.map.done == (1,) and panel.buttons["corner_1"][1].text() == "2   Front right  ✓"
    key(leveller, KEYS[3])
    leveller.settle()
    assert panel._run.point == 2
    panel.leave.click()
    run_until(lambda: not leveller.window.worker.in_the_way(), 30)


def test_the_map_knows_its_corners(leveller):
    leveller.press("level")
    bed = leveller.panel.map
    assert [bed.corner_at(QPointF(bed._spot(n))) for n in range(3)] == [0, 1, 2]
    assert bed.corner_at(QPointF(1, 1)) is None


# ---- elsewhere ---------------------------------------------------------------------------------
@pytest.mark.parametrize("job", ["start", "level"])
def test_a_strip_leads_back_from_every_place(person, leveller, job):
    window, panel, strip = person.window, person.panel, person.window.strip
    name = "paper test" if job == "start" else "levelling"
    person.press(job)
    assert not strip.isVisible()
    card = panel.heading.text()
    for place in window.places.buttons:
        if place == places.BED or not window.places.buttons[place].isVisible():
            continue
        go(window, place)
        run_until(strip.isVisible)
        assert strip.doing.text().endswith(f"{name} is waiting for your answer.") \
            or strip.doing.text() == "Levelling is waiting for your answer."
        strip.button.click()
        assert window.place == places.BED and not strip.isVisible() and panel.heading.text() == card


@pytest.mark.parametrize("how", ["left", "stop", "cable", "restart"])
def test_the_strip_goes_with_the_test(person, how):
    window = person.window
    person.press("start")
    go(window, places.HELP)
    run_until(window.strip.isVisible)
    if how == "left":
        person.panel.leave.click()
    elif how == "stop":
        window.stop.click()
    elif how == "cable":
        window.connection.port.unplug()
    else:
        with window.connection.port.lock:
            printer(window).reset()
    run_until(lambda: not person.panel.running and not window.strip.isVisible(), 40)


def test_the_strip_says_when_the_bed_moves(person):
    window = person.window
    person.press("start")
    read_on(person)
    window.connection.port.speed = 3
    person.panel.buttons["pencil_fits"][1].click()
    go(window, places.HELP)
    run_until(lambda: window.strip.isVisible() and window.strip.doing.text() == "The paper test is moving the bed.")
    window.connection.port.speed = 200
    run_until(lambda: window.strip.doing.text() == "The paper test is waiting for your answer.", 30)


def test_practice_never_looks_measured(person, files):  # noqa: F811
    """Before, during and after a practice paper test, and what the real printer keeps."""
    window = person.window
    word = lambda: window.places.buttons[places.BED].status         # noqa: E731
    run_until(lambda: word() == "Practice only")
    person.reads_on = True
    person.run()
    assert word() == "Practice only"
    person.press("save")
    run_until(lambda: person.panel.page == "start" and not window.worker.in_the_way(), 30)
    assert word() == "Practice only" and not bed_height.is_measured()
    assert (bed_height.PRACTICE / "measured_height.toml").exists()
    window.connection.port.unplug()
    run_until(lambda: window.worker.link.state == L.DISCONNECTED, 30)
    run_until(lambda: word() == "Not measured", 5)


# ---- the smallest window -------------------------------------------------------------------------
def test_the_smallest_window_shows_each_card(person):
    window, panel = person.window, person.panel
    window.resize(window.minimumSizeHint())
    person.press("start")

    def inside(*parts):
        seen = window._scroll.viewport()
        run_until(lambda: window._scroll.horizontalScrollBar().maximum() == 0 and all(
            seen.rect().contains(part.mapTo(seen, part.rect().center())) for part in parts), 5)

    for _ in range(3):
        while panel.next.isVisible():
            inside(panel.picture, panel.heading, panel.next, panel.leave)
            panel.next.click()
        inside(panel.map, panel.heading, panel.last, panel.leave,
               *(b for page, b in panel.buttons.values() if page == panel.page))
        person.step()
    assert window.stop.isVisible() and set(panel.answers) == set(QUESTIONS)


def test_the_smallest_window_shows_the_whole_answers(person):
    """With one sheet and with two."""
    window, panel = person.window, person.panel
    window.resize(window.minimumSizeHint())
    person.reads_on, person.tilt = True, (.1, .35, 0, 0)
    person.press("start")
    seen = set()
    while len(seen) < 2:
        if panel.page == "paper" and panel._run.point == 1:
            sheets = panel._run.sheets
            view = window._scroll.viewport()
            for name in ("loose", "drags", "stuck"):
                button = panel.buttons[name][1]
                run_until(lambda: button.isVisible() and view.rect().contains(
                    button.rect().translated(button.mapTo(view, QPoint(0, 0)))), 5)
            seen.add(sheets)
        person.step()
    assert seen == {1, 2}


# ---- the keyboard, as on a Mac -------------------------------------------------------------------
@pytest.fixture
def on_a_mac(person):
    """There a click on a button does not give it the keyboard, and with "Keyboard navigation" on, Qt
    passes the keyboard from something that hides to the next button: STOP. Here a click does."""
    window, hints = person.window, QApplication.styleHints()
    before = hints.tabFocusBehavior()
    for button in window.findChildren(QAbstractButton):
        if button.focusPolicy() != Qt.FocusPolicy.NoFocus:
            button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
    hints.setTabFocusBehavior(Qt.TabFocusBehavior.TabFocusAllControls)
    yield person
    hints.setTabFocusBehavior(before)


def space_is_harmless(person):
    """Space and Return press nothing that stops, starts, answers or leaves."""
    window, stops, before = person.window, [], sent(person)
    window.stop.clicked.connect(lambda: stops.append(1))
    for each in (Qt.Key.Key_Space, Qt.Key.Key_Return):
        assert window.focusWidget() is not window.stop
        key(person, each)
    assert not stops and not window.worker.link.gate.stopped and sent(person) == before


def click(button):
    QTest.mouseClick(button, Qt.MouseButton.LeftButton)


def with_space(button):
    """As somebody who goes there with Tab."""
    button.setFocus()
    QTest.keyClick(button, Qt.Key.Key_Space)


@pytest.mark.parametrize("at", ["a card to read", "the answers", "the bed moves", "the review", "the corners"])
def test_another_page_never_gives_the_keyboard_to_stop(on_a_mac, at):
    person, window, panel = on_a_mac, on_a_mac.window, on_a_mac.panel
    if at == "the review":
        person.reads_on = True
        person.run()
    else:
        click(panel.buttons["level" if at == "the corners" else "start"][1])
        person.settle()
        if at in ("the answers", "the bed moves"):
            read_on(person)
    if at == "the bed moves":
        window.connection.port.speed = 2
        click(panel.buttons["pencil_fits"][1])
    card = panel._card
    for place, button in window.places.buttons.items():
        if place == places.BED or not button.isVisible():
            continue
        click(button)
        if at == "the bed moves":
            assert window.focusWidget() is not window.stop
            key(person, Qt.Key.Key_Space)
            assert not window.worker.link.gate.stopped
        else:
            space_is_harmless(person)
        assert window.place == place and panel.running
        click(window.strip.button)
        assert window.place == places.BED and window.focusWidget() is not window.stop
        for _ in range(3):
            QApplication.processEvents()
        assert window.focusWidget() is (panel.next if panel.next.isVisible() else panel.heading)
    assert panel.running and (panel._card == card or at == "the bed moves")
    window.connection.port.speed = 200
    person.settle()


@pytest.mark.parametrize("job", ["start", "level"])
@pytest.mark.parametrize("at", ["a card", "the answers"])
@pytest.mark.parametrize("press", [click, with_space])
def test_the_end_of_a_test_never_gives_the_keyboard_to_stop(on_a_mac, job, at, press):
    person, window, panel = on_a_mac, on_a_mac.window, on_a_mac.panel
    click(panel.buttons[job][1])
    person.settle()
    if at == "the answers":
        read_on(person)
    press(panel.leave)
    assert window.focusWidget() is not window.stop
    run_until(lambda: panel.page == "start" and not window.worker.in_the_way(), 30)
    space_is_harmless(person)
    assert not panel.running


@pytest.mark.parametrize("answer", ["discard", "save"])
@pytest.mark.parametrize("press", [click, with_space])
def test_the_keyboard_after_the_review(on_a_mac, press, answer):
    person, panel = on_a_mac, on_a_mac.panel
    person.reads_on = True
    person.run()
    space_is_harmless(person)
    assert panel.page == "review"
    press(panel.buttons[answer][1])
    run_until(lambda: panel.page == "start" and not person.window.worker.in_the_way(), 30)
    space_is_harmless(person)
    assert not panel.running
