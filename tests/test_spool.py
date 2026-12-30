"""The Filament page and the Print page say how much is left, on the pretend printer."""
import json
import threading
from types import SimpleNamespace

import pytest
from app_helpers import choose_pla, go, run_until, where
from PySide6.QtCore import Qt
from PySide6.QtGui import QFontMetrics
from PySide6.QtTest import QTest
from test_filament import ended, feed, hot
from test_print_page import at_print, ready  # noqa: F401  (fixtures)
from test_printing_panel import begin as print_it
from test_printing_panel import ended as the_end

from vector3 import filament_left, places, print_words, printjob
from vector3.panels import past
from vector3.panels import spool as S


@pytest.fixture
def card(connected):
    """On the Filament page, with PLA chosen, and the amount read."""
    choose_pla(connected)
    go(connected, places.FILAMENT)
    run_until(lambda: connected.spool.new.isEnabled() and connected.spool.isVisible())
    return connected.spool


@pytest.fixture
def real(monkeypatch):
    """Only the counting and the words take the pretend printer for a real one."""
    from vector3 import record
    from vector3.panels import filament, printing
    for module in (record, filament, printing):
        monkeypatch.setattr(module, "ports", SimpleNamespace(is_real=lambda _: True))


def has(window, plastic, grams):
    done = []
    assert window.past.recorder.do(lambda: filament_left.correct(plastic, grams), done.append)
    run_until(lambda: done)
    assert done == [True]
    run_until(lambda: window.past.recorder.spools[plastic].grams == grams)


def left(plastic="PLA"):
    return filament_left.read(plastic)


def enter(card, text):
    assert card.line.isVisible() and card.line.hasFocus()
    (QTest.keyClicks if text.isascii() else lambda line, text: line.setText(text))(card.line, text)
    card.save.click()


def test_not_known_until_it_is_said(card):
    assert card.heading.text() == "PLA: not known" and "0" not in card.heading.text()
    run_until(lambda: card.window().places.buttons[places.FILAMENT].status == "PLA")
    card.new.click()
    assert not card.line.text() and not card.save.isEnabled()          # never filled in by itself
    card.usual.click()
    assert card.line.text() == "100" and left().grams is None
    card.save.click()
    run_until(lambda: card.heading.text() == "About 100 g of PLA left")
    assert "33.5 m" in card.words.text() and "estimate" in card.words.text()
    assert left()[:3:2] == (100, 100)
    run_until(lambda: card.window().places.buttons[places.FILAMENT].status == "PLA, about 100 g")


def test_correct_it_with_return_and_a_comma(card):
    has(card.window(), "PLA", 80)
    card.correct.click()
    assert "Weigh the spool" in card.words.text() and not card.usual.isVisible()
    QTest.keyClicks(card.line, "62,5 g")
    QTest.keyClick(card.line, Qt.Key.Key_Return)
    run_until(lambda: left().grams == 62.5 and card.new.isVisible())


@pytest.mark.parametrize("text", ["0", "-5", "5001", "lots", "1e3", "nan", "1.2.3", "٣٠", "²"])
def test_what_makes_no_sense_is_not_kept(card, text):
    card.new.click()
    enter(card, text)
    assert card.wrong.isVisible() and card.wrong.text() == S.MAKES_NO_SENSE
    assert card.line.text() == text and left().grams is None
    card.line.clear()
    assert not card.wrong.isVisible()


@pytest.mark.parametrize("text, grams", [("1", 1), ("5000", 5000), (" 62 g ", 62), ("62.5", 62.5), ("250 grams", 250)])
def test_what_does(text, grams):
    assert S.number(text) == grams


def test_not_known_again(card):
    has(card.window(), "PLA", 80)
    card.correct.click()
    card.unknown.click()
    run_until(lambda: card.heading.text() == "PLA: not known")
    card.correct.click()
    assert not card.unknown.isVisible()                 # that is how it is already


def test_the_size_of_the_last_one_is_offered(card):
    card.new.click()
    assert not card.last.isVisible()
    enter(card, "250")
    run_until(lambda: left().size == 250 and card.new.isVisible())
    card.new.click()
    assert card.last.text() == "250 g"
    card.last.click()
    assert card.line.text() == "250"


def test_leaving_without_an_answer_changes_nothing(card):
    window = card.window()
    has(window, "PLA", 80)
    card.new.click()
    QTest.keyClicks(card.line, "100")
    go(window, places.HELP)
    go(window, places.FILAMENT)
    assert card.heading.text() == "About 80 g of PLA left" and left().grams == 80
    card.new.click()
    assert not card.line.text()


def test_each_plastic_has_its_own(card):
    window = card.window()
    has(window, "PLA", 80)
    card.new.click()
    QTest.keyClicks(card.line, "50")
    window.material.buttons["ABS"].click()
    run_until(lambda: card.heading.text() == "ABS: not known")
    assert not card.line.isVisible() and left().grams == 80
    card.new.click()
    enter(card, "50")
    run_until(lambda: card.heading.text() == "About 50 g of ABS left")
    assert "20.0 m" in card.words.text() and left().grams == 80


def test_a_full_disk_says_so_and_keeps_what_was_typed(card, monkeypatch):
    monkeypatch.setattr(filament_left, "new_spool", lambda *_: False)
    card.new.click()
    enter(card, "100")
    run_until(card.wrong.isVisible)
    assert card.wrong.text() == S.NOT_SAVED and card.line.text() == "100" and card.save.isEnabled()


@pytest.mark.parametrize("then", ["back", "the other plastic", "there and back", "saved again"])
@pytest.mark.parametrize("fails", [True, False])
@pytest.mark.parametrize("before", [80, None])
def test_a_save_that_fails_after_they_went_on_is_told(card, monkeypatch, then, fails, before):
    """Moe: the old amount went on as if it were right, and nobody was told."""
    window = card.window()
    if before:
        has(window, "PLA", before)
    let_go, count, real_one = threading.Event(), [], filament_left.os.fsync

    def slow(handle):
        count.append(1)
        if len(count) == 1:
            let_go.wait(20)
            if fails:
                raise OSError(28, "No space left on device")
        real_one(handle)
    monkeypatch.setattr(filament_left.os, "fsync", slow)
    card.correct.click()
    enter(card, "30")
    run_until(lambda: count)
    if then in ("back", "saved again"):
        card.back.click()
    else:
        window.material.buttons["ABS"].click()
        run_until(lambda: "ABS" in card.heading.text())
        if then == "there and back":
            card._show_material("PLA")
    if then == "saved again":
        card.correct.click()
        enter(card, "40")
    let_go.set()
    done = []
    window.past.recorder.do(lambda: None, done.append)
    run_until(lambda: done)
    again = then == "saved again"
    assert left().grams == (40 if again else before if fails else 30)
    assert window.not_kept.isVisible() == (fails and not again)        # the second one put it right
    if window.not_kept.isVisible():
        assert window.not_kept.label.text() == S.NOT_KEPT.format("PLA", S.OLD_ONE if before else S.NONE)
        has(window, "ABS", 50)
        card._keep("ABS", lambda: filament_left.correct("ABS", 60))     # says nothing about the PLA
        run_until(lambda: not card._busy)
        assert window.not_kept.isVisible()
        card._keep("PLA", lambda: filament_left.correct("PLA", 60))
        run_until(lambda: not card._busy)
        assert not window.not_kept.isVisible()


def test_no_news_about_the_disk_hides_other_news(card):
    """Moe: a full disk causes all of these at once."""
    window, which = card.window(), "The app could not save that ABS is in the printer."
    has(window, "PLA", 80)
    window.worker.not_saved.emit(which)
    run_until(window.not_saved.isVisible)

    def fails_after_back(plastic):
        card._keep(plastic, lambda: False)
        card._go(S.SHOWS)
        run_until(lambda: plastic in window.not_kept.label.text())
    fails_after_back("PLA")
    fails_after_back("ABS")
    pla, abs_ = S.NOT_KEPT.format("PLA", S.OLD_ONE), S.NOT_KEPT.format("ABS", S.NONE)
    assert window.not_kept.label.text() == f"{pla}\n{abs_}"
    has_saved(card, "PLA", 70)
    assert window.not_kept.isVisible() and window.not_kept.label.text() == abs_
    window.not_kept.button.click()
    assert not window.not_kept.isVisible()
    fails_after_back("PLA")                             # what was read does not come back
    assert window.not_kept.label.text() == pla
    has_saved(card, "PLA", 60)
    assert not window.not_kept.isVisible()
    assert window.not_saved.isVisible() and window.not_saved.label.text() == which


def has_saved(card, plastic, grams):
    card._keep(plastic, lambda: filament_left.correct(plastic, grams))
    run_until(lambda: not card._busy)


def test_a_slow_disk_holds_nothing_up(card, monkeypatch):
    let_go, asked, real_one = threading.Event(), [], filament_left.new_spool

    def slow(*what):
        asked.append(what)
        let_go.wait(20)
        return real_one(*what)
    monkeypatch.setattr(filament_left, "new_spool", slow)
    try:
        card.new.click()
        enter(card, "100")
        assert card.why_not.text() == S.SAVING and not card.save.isEnabled()
        QTest.keyClick(card.line, Qt.Key.Key_Return)
        assert card.window().focusWidget() is not card.window().stop
        card.back.click()                               # they can go on meanwhile
        card.correct.click()
        QTest.keyClicks(card.line, "6")
    finally:
        let_go.set()
    run_until(lambda: left().grams == 100)
    for _ in range(20):
        run_until(lambda: True)
    assert card.line.text() == "6" and card.line.isVisible()    # the old answer takes nothing away
    assert asked == [("PLA", 100)]


# ---- loading ------------------------------------------------------------------
def load(window):
    panel = hot(window)
    feed(window)
    assert not window.spool.isVisible()                 # nothing in the way of the hot steps
    panel.good.click()
    ended(window, "Loading finished")


@pytest.mark.parametrize("answer, typed, then", [
    ("same", "", (80, None)), ("a_new", "250", (250, 250)), ("other", "40", (40, None))])
def test_which_spool_after_a_loading(card, real, answer, typed, then):
    window = card.window()
    has(window, "PLA", 80)
    load(window)
    assert card.heading.text() == "Which spool is this?"
    getattr(card, answer).click()
    if typed:
        enter(card, typed)
    run_until(lambda: card.new.isVisible())
    assert left().grams == pytest.approx(then[0], abs=0.02) and left().size == then[1]


def test_no_question_in_practice(card):
    has(card.window(), "PLA", 80)
    load(card.window())
    assert card.isVisible() and card.heading.text() == "About 80 g of PLA left" and left().grams == 80


def test_no_question_after_a_poor_loading(card, real):
    panel = hot(card.window())
    feed(card.window())
    panel.poor.click()
    ended(card.window(), "Loading stopped")
    assert card.isVisible() and card.heading.text() != "Which spool is this?"


def test_nothing_can_be_entered_while_something_has_the_printer(card):
    window = card.window()
    claim = window.worker.claim("The paper test")
    try:
        run_until(lambda: not card.new.isEnabled())
        assert card.why_not.isVisible() and "paper test" in card.why_not.text()
    finally:
        claim.release()
    run_until(card.new.isEnabled)


# ---- when it may be too high ---------------------------------------------------
@pytest.fixture(params=[filament_left.DIED, filament_left.NOT_COUNTED])
def why(request):
    """Before the app is opened."""
    filament_left.FILE.parent.mkdir(parents=True, exist_ok=True)
    filament_left.FILE.write_text(json.dumps({
        "spools": {"PLA": {"grams": 80, "size": 100, "too_high": request.param}}, "going": None, "counted": []}))
    return request.param


def test_too_high_says_why_until_it_is_corrected(why, window):
    status = window.places.buttons[places.FILAMENT]
    go(window, places.FILAMENT)
    run_until(lambda: window.spool.isVisible())
    assert status.status == "Not chosen"                # the list always says which plastic it is
    assert "About 80 g of PLA left" in window.spool.heading.text()
    assert print_words.TOO_HIGH[why] in window.spool.too_high.text() and window.spool.too_high.isVisible()
    window.spool._show_material("PLA")
    assert window.spool.standing("PLA") == "PLA, check spool"
    has(window, "PLA", 70)
    run_until(lambda: window.spool.standing("PLA") == "PLA, about 70 g")
    assert not window.spool.too_high.isVisible()


def test_with_nothing_chosen_and_nothing_known_there_is_no_card(window):
    run_until(lambda: window.past.recorder.spools)
    go(window, places.FILAMENT)
    assert not window.spool.isVisible()


# ---- before a print --------------------------------------------------------------
def words(grams, needs, too_high=""):
    mm = needs / filament_left.grams(1, "PLA")
    return print_words.enough_left(filament_left.Left(grams, 1, 100, "PLA", too_high), mm)


def test_the_words_before_a_print():
    assert words(100, 50) == ("", filament_left.ENOUGH)
    assert words(55, 52)[0] == ("There may not be enough filament. This print needs about 52 g, and about "
                                "55 g should be left.")
    assert words(35, 80)[0] == ("There is probably not enough filament. This print needs about 80 g, and about "
                                "35 g should be left. A print that runs out cannot be carried on.")
    assert "nothing should be left" in words(0, 3)[0]
    same = "This print needs about 15 g, and that is about all that should be left."
    assert words(14.9, 14.91)[0] == (f"There is probably not enough filament. {same} A print that runs out cannot be "
                                     "carried on.")
    assert words(14.91, 14.9)[0] == f"There may not be enough filament. {same}"
    for why in (filament_left.DIED, filament_left.NOT_COUNTED):
        assert words(90, 60, why) == ("Look at the spool first. This print needs about 60 g. The app counted about "
                                      "90 g left, but that may be too high.", filament_left.CLOSE)
        assert words(55, 52, why) == words(55, 52) and words(35, 80, why) == words(35, 80)
    assert print_words.enough_left(filament_left.Left(), 100)[0] == print_words.NOT_KNOWN_LEFT


def test_the_print_page_follows_the_amount_and_never_blocks(at_print, real):  # noqa: F811
    window, path = at_print
    panel = window.printing
    panel.load(str(path))
    run_until(lambda: panel._job and panel.filament.isVisible())
    assert panel.filament.text() == print_words.NOT_KNOWN_LEFT and panel.print.text() == "Print"
    object.__setattr__(panel._job.check.summary, "filament_mm", 80 / filament_left.grams(1, "PLA"))
    has(window, "PLA", 35)
    run_until(lambda: panel.print.text() == "Print anyway")
    assert "probably not enough" in panel.filament.text()
    for box in (panel.accept, panel.clear_bed):
        if box.isVisible():
            box.click()
    assert panel.print.isEnabled()
    has(window, "PLA", 82)
    run_until(lambda: "may not be enough" in panel.filament.text())
    assert panel.print.text() == "Print"
    has(window, "PLA", 100)
    run_until(lambda: not panel.filament.isVisible())


def test_practice_warns_about_nothing(at_print):  # noqa: F811
    window, path = at_print
    panel = window.printing
    has(window, "PLA", 1)
    panel.load(str(path))
    run_until(lambda: panel._job)
    assert not panel.filament.isVisible() and panel.print.text() == "Print"


@pytest.mark.parametrize("practice", [True, False])
def test_a_print_takes_off_what_it_used_and_practice_nothing(ready, monkeypatch, practice):  # noqa: F811
    window, _ = ready
    has(window, "PLA", 80)
    monkeypatch.setattr("vector3.record.ports", SimpleNamespace(is_real=lambda _: not practice))
    go(window, places.PRINT)
    panel = print_it(ready)
    assert the_end(panel).kind == printjob.FINISHED
    run_until(lambda: panel._kept)
    needs = filament_left.grams(panel._job.check.summary.filament_mm, "PLA")
    assert needs > 0 and 80 - left().grams == pytest.approx(0 if practice else needs, rel=0.05)


# ---- the rest -----------------------------------------------------------------
def test_nothing_used_is_said_so():
    assert past.filament(0.0, 190, "PLA") == "No filament used"
    assert past.filament(20.0, 190, "PLA") == "Under 1 g of filament"
    assert past.filament(None) == "Filament used: not known"


@pytest.mark.parametrize("grams", [0, 0.4, 88, 888, 5000])
def test_every_amount_fits_in_the_list(card, grams):
    button = card.window().places.buttons[places.FILAMENT]
    card._recorder.spools = {"PLA": filament_left.Left(grams, 1, 100, "PLA")}
    for text in (card.standing("PLA"), card.standing("PLA").replace("PLA", "ABS"), "ABS, check spool"):
        assert QFontMetrics(button.fonts()[1]).horizontalAdvance(text) <= button.WIDE - 15, text


def test_everything_can_be_reached_in_the_smallest_window(card):
    window = card.window()
    has(window, "PLA", 80)
    window.resize(1, 1)
    for step in (S.NEW, S.OTHER, S.CORRECT):
        card._go(step)
        for _ in range(10):
            run_until(lambda: True)
        area = where(window, window._scroll)
        for each in (card.line, card.save, card.back):
            assert area.contains(where(window, each)), step
        assert window._scroll.horizontalScrollBar().maximum() == 0
