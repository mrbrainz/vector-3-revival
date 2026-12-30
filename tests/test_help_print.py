"""What went wrong?: one thing to try at a time, never a dead end, and from the right print."""
import pytest
from app_helpers import go, run_until, where
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QAbstractButton, QApplication, QLabel, QPushButton
from test_past_in_app import done, only  # noqa: F401  (a fixture)
from test_printing_panel import at, begin, ready  # noqa: F401  (a fixture)

from vector3 import past_prints, places, went_wrong
from vector3 import printjob as P
from vector3.panels import help_print as H


@pytest.fixture
def page(window):
    go(window, places.HELP)
    return window.help_print


def shown(page):
    """Every word that is in sight, from top to bottom."""
    QApplication.processEvents()
    return [each.text() for each in page.findChildren(QLabel) if each.isVisible() and each.text()]


def pressable(page):
    return {each.text() or each.accessibleName() for each in page.findChildren(QPushButton)
            if each.isVisible() and each.isEnabled()}


def all_the_way(page, key):
    """Every step of a problem, always answering that it did not help."""
    problem = went_wrong.find(key)
    if not page.others.isVisible() and not problem.first:
        page.more.click()
    assert page.cards[key].isVisible()
    page.cards[key].click()
    for number, step in enumerate(problem.steps):
        words = shown(page)
        assert ("Try this first" if number == 0 else f"Step {number + 1} of {len(problem.steps)}") in words
        assert [problem.name, step.title, step.how, f"Why: {step.why}"] == [
            each for each in words if each in (problem.name, step.title, step.how, f"Why: {step.why}")]
        assert " ".join(filter(None, (f"{step.known}.", step.known_more))) in words
        others = {each.title for each in problem.steps} - {step.title}
        assert not others & set(words)                          # one at a time
        assert page.go.isVisible() == bool(step.place) and page.read.isVisible() == bool(step.link)
        page.not_helped.click()
        last = number + 1 == len(problem.steps)
        assert page.next.isVisible() == bool(step.sets)
        if step.sets:
            assert (H.LAST if last else H.NEXT) in shown(page) and step.title not in shown(page)
            page.next.click()
    assert f"Still no better: {problem.still}" in shown(page)
    return problem


@pytest.mark.parametrize("key", [problem.key for problem in went_wrong.PROBLEMS])
def test_each_problem_from_the_first_step_to_the_end(page, key):
    problem = all_the_way(page, key)
    ways = pressable(page)
    if problem.then:
        name = went_wrong.find(problem.then).name
        assert f"Go to \"{name}\"" in ways
        page.leads[problem.then].click()
        assert name in shown(page) and "Try this first" in shown(page)
    else:
        assert not any(way.startswith("Go to") for way in ways)
        page.back.click()
        assert H.QUESTION in shown(page)


def test_six_show_first_with_a_drawing_and_the_rest_after_a_click(page):
    first = [each.key for each in went_wrong.PROBLEMS if each.first]
    assert set(H.DRAWINGS) == set(first) and len(first) == 6
    assert [key for key, card in page.cards.items() if card.isVisible()] == first
    assert page.none.isVisible()
    page.more.click()
    assert all(card.isVisible() for card in page.cards.values()) and page.none.isVisible()
    page.more.click()
    assert [key for key, card in page.cards.items() if card.isVisible()] == first
    for key, card in page.cards.items():                        # the words stand beside it, for VoiceOver too
        problem = went_wrong.find(key)
        assert (card.accessibleName(), card.accessibleDescription()) == (problem.name, problem.looks)


def test_one_thing_on_the_page_and_the_way_to_the_guide(window, page):
    guide = window.guide
    assert guide.isVisible() and page.to_guide.isVisible()
    page.to_guide.click()
    run_until(lambda: abs(where(window, guide).top() - where(window, window._scroll).top()) < 5)
    page.cards["stick"].click()
    presses = (page.not_helped, page.next, page.helped, page.back)
    assert not guide.isVisible() and not page.to_guide.isVisible()
    for press in presses:
        press.click()
        assert guide.isVisible() == page.to_guide.isVisible() == (press is page.back)
    page.none.click()
    assert not guide.isVisible()
    go(window, places.PRINT)
    window.printing.how.click()                                 # "How to make one" always finds it
    run_until(lambda: guide.isVisible() and where(window, window._scroll).intersects(where(window, guide)))


def test_two_problems_are_in_sight_in_the_smallest_window(window, page):
    def in_sight():
        for _ in range(5):
            QApplication.processEvents()
        area = where(window, window._scroll)
        return [key for key, card in page.cards.items() if card.isVisible()
                and area.contains(where(window, card.name))]
    window.resize(1, 1)
    window._scroll.verticalScrollBar().setValue(0)
    assert len(in_sight()) >= 2 and page.cards["stick"].picture.small
    window.resize(760, 780)
    assert len(in_sight()) >= 2 and not page.cards["stick"].picture.small


def test_the_whole_card_can_be_clicked(window, page):
    window.resize(1, 1)
    QApplication.processEvents()
    for spot in ("drawing", "words", "corner"):
        card = page.cards["strings"]
        place = {"drawing": card.rect().topLeft() + card.rect().center() / 4,
                 "words": card.name.geometry().center(), "corner": card.rect().bottomRight() / 1.02}[spot]
        assert card.childAt(place) is None or card.childAt(place).testAttribute(
            Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        QTest.mouseClick(card, Qt.MouseButton.LeftButton, pos=place)
        assert "Fine strings" in shown(page) and page.answers.isVisible(), spot
        page.back.click()


def test_none_of_these(page):
    page.none.click()
    words, step = shown(page), went_wrong.NONE_OF_THESE
    assert step.title in words and step.how in words and not any(each.startswith("Why:") for each in words)
    assert not page.answers.isVisible()
    page.go.click()
    assert page.window().place == places.PAST


def test_smoke_comes_first_and_one_thing_at_a_time(page):
    only = "This page is only for how a print looks."
    for press, below in ((None, [only, H.PLA]), (page.cards["gaps"], [H.PLA]), (page.back, [only, H.PLA]),
                         (page.none, [only])):
        if press:
            press.click()
        words = shown(page)
        assert words[1].startswith("Smoke") and words[2:2 + len(below)] == below    # under the heading
        assert (H.PLA in words, only in words) == (H.PLA in below, only in below)
        if press is page.none:
            break
        for bold, text in H.BEFORE:
            assert (not bold or bold in words) and text in words


def test_it_helped(page):
    page.cards["gaps"].click()
    page.helped.click()
    assert "Good." in shown(page)                               # looking at the spool is no setting
    page.back.click()
    page.cards["stick"].click()
    page.helped.click()
    assert "Good. Keep that setting." in shown(page) and not page.how.isVisible()
    assert "Back to the list" in pressable(page)


def test_all_the_steps(page):
    page.cards["strings"].click()
    page.all.click()
    steps = went_wrong.find("strings").steps
    seen = [card.name.text() for card in page.step_cards if card.isVisible()]
    assert seen == [f"{number}. {step.title}" for number, step in enumerate(steps, 1)]
    page.step_cards[2].click()
    assert steps[2].title in shown(page) and "Step 3 of 3" in shown(page)


def test_every_place_and_every_link(window, page, monkeypatch):
    opened = []
    monkeypatch.setattr(H, "open_page", opened.append)
    for problem in went_wrong.PROBLEMS:
        for number, step in enumerate(problem.steps):
            go(window, places.HELP)
            page._open_problem(problem.key)
            page._show(H.STEP, number)
            if step.link:
                page.read.click()
                assert opened.pop() == step.link and step.link.startswith("https://")
            if step.place:
                assert page.go.text() == f"Go to {step.place}"
                page.go.click()
                assert window.place == (places.FILAMENT if step.place == places.JAM else step.place)
                assert window.jam.isVisible() == (step.place == places.JAM)
                go(window, places.HELP)                         # and it is where it was
                assert step.title in shown(page)
    assert not opened


# ---- from a print -------------------------------------------------------------------------
def test_not_right_after_a_print_leads_here_and_back(done):  # noqa: F811
    window, panel = done
    wrong = panel.turned_out.what_wrong
    assert not wrong.isVisible()
    panel.turned_out.buttons[past_prints.GOOD].click()
    assert not wrong.isVisible()
    panel.turned_out.buttons[past_prints.NOT_RIGHT].click()
    assert wrong.isVisible() and window.place == places.PRINT        # not by itself
    wrong.click()
    page = window.help_print
    assert window.place == places.HELP and H.QUESTION in shown(page)
    run_until(lambda: "About your print part.gcode" in shown(page))
    page.cards["corners"].click() if page.others.isVisible() else page.cards["stick"].click()
    page.helped.click()
    assert "Write it in the note of this print." in shown(page)
    page.to_print.click()
    assert window.place == places.PAST and window.past.name.text() == "part.gcode"
    run_until(lambda: only().turned_out == past_prints.NOT_RIGHT)


def test_from_past_prints_and_the_print_is_deleted_meanwhile(done):  # noqa: F811
    window, panel = done
    panel.turned_out.buttons[past_prints.NOT_RIGHT].click()
    panel.see_past.click()
    past, page = window.past, window.help_print
    run_until(past.turned_out.what_wrong.isVisible)
    past.turned_out.what_wrong.click()
    page.cards["gaps"].click()
    page.not_helped.click()
    page.to_print.click()
    past.turned_out.what_wrong.click()                               # the same print: where it was
    assert "Step 2 of 3" in shown(page)
    page.to_print.click()
    past.delete.click()
    past.yes.click()
    run_until(lambda: not past.one.isVisible())
    go(window, places.HELP)
    assert "Step 2 of 3" in shown(page) and not page.about_row.isVisible()


def test_during_a_print_it_changes_nothing(ready):  # noqa: F811
    window, _ = ready
    panel = begin(ready)
    at(panel, P.PRINTING)
    go(window, places.HELP)
    page = window.help_print
    before = window.worker.link.last_command_at
    all_the_way(page, "nothing")
    page.back.click()
    page.none.click()
    assert panel.running and not window.worker.link.gate.stopped and window.worker.link.last_command_at >= before
    assert window.stop.isEnabled() and window.stop.isVisible()
    window.stop.click()
    run_until(lambda: not panel.running, 40)


# ---- how it looks -------------------------------------------------------------------------
@pytest.mark.parametrize("width", [1, 660, 1000])
def test_nothing_is_cut_off(window, page, width):
    window.resize(width, 700)
    page.open("a print")
    page._take(past_prints_listed("a_very_long_name_of_a_file_" * 6 + ".gcode"))

    def look():
        for _ in range(4):
            QApplication.processEvents()
        assert window._scroll.horizontalScrollBar().maximum() == 0
        for each in page.findChildren(QLabel):
            if each.isVisible():
                assert each.height() >= each.heightForWidth(each.width()), each.text()
        for each in page.findChildren(QPushButton):
            if each.isVisible():
                assert each.width() >= each.minimumSizeHint().width(), each.text()
    look()
    page.more.click()
    look()
    for problem in went_wrong.PROBLEMS:
        page._open_problem(problem.key)
        for number in range(len(problem.steps)):
            page._show(H.STEP, number)
            look()
        for state in (H.STILL, H.ALL, H.PUT_BACK, H.HELPED, H.NONE):
            page._show(state)
            look()


def past_prints_listed(name):
    from types import SimpleNamespace
    return SimpleNamespace(prints=[SimpleNamespace(key="a print", file=name)])


def test_a_new_step_starts_at_its_top_and_the_keyboard_stays_off_buttons(window, page):
    window.resize(760, 500)
    for button in window.findChildren(QAbstractButton):         # as on a Mac
        button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
    window.activateWindow()
    page.more.click()
    QApplication.processEvents()
    bar = window._scroll.verticalScrollBar()
    bar.setValue(bar.maximum())

    def by_key(button):
        button.setFocus()
        QTest.keyClick(button, Qt.Key.Key_Space)
        QApplication.processEvents()
        run_until(lambda: where(window, window._scroll).contains(where(window, page.heading)))
        assert window.focusWidget() is page.heading
    by_key(page.cards["supports"])
    by_key(page.not_helped)
    by_key(page.next)
    by_key(page.all)
    by_key(page.step_cards[0])
    by_key(page.helped)
    by_key(page.back)
    assert not window.worker.link.gate.stopped
