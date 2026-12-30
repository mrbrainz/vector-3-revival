"""The Past prints page, by itself in a window."""
import datetime as dt
from types import SimpleNamespace

import pytest
from app_helpers import run_until
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QScrollArea, QVBoxLayout, QWidget

from vector3 import past_prints, print_words, printjob, record, style
from vector3.panels import past
from vector3.panels.turned_out import TurnedOut

ZONE = dt.timezone(dt.timedelta(hours=1))
CUBE = dict(file="cube.gcode", printer=record.PRACTICE, taken=3120, bed_height=133.36, nozzle=190,
            bed=50, ended="finished", filament_mm=1520.5)


@pytest.fixture(autouse=True)
def app_just_opened():
    past_prints._aside.clear()       # counted for as long as the app is open


def add(day=1, **other):
    start = dt.datetime(2026, 12, day, 14, 5, tzinfo=ZONE)
    key = past_prints.add(**{**CUBE, "start": start, **other})
    assert key
    return key


def stored(key):
    return next(one for one in past_prints.read().prints if one.key == key)


@pytest.fixture
def opened():
    """opened() shows the page as it is once the list has been read."""
    QApplication.instance() or QApplication([])
    made = []

    def show(wide=560):
        holder = QWidget()
        style.restyle(holder)
        page = past.PastPanel(SimpleNamespace())
        column = QVBoxLayout(holder)
        column.addWidget(page)
        column.addStretch(1)
        holder.resize(wide, 700)
        holder.show()
        made.append((holder, page))
        run_until(lambda: page._listed is not None)
        return page
    yield show
    for holder, page in made:
        holder.hide()
        page.recorder.finish(5)


def settled(page):
    """Everything asked for so far has been done and shown."""
    done, lists = [], []
    page.recorder.listed.connect(lists.append)
    page.recorder.do(lambda: True, lambda _: (done.append(True), lists.clear()))
    run_until(lambda: done and lists)               # the list comes after it
    QApplication.processEvents()


def test_nothing_yet(opened):
    page = opened()
    assert page.none.isVisible() and page.none.text() == "No prints yet"
    assert page.words.text() == past.KEPT and page.standing == "None yet"
    assert not page.rows and not page.pages.isVisible() and not page.one.isVisible()


def test_the_list_newest_first(opened):
    add(1), add(3, file="lid.gcode", ended="failed", printer="A real one")
    past_prints.answer(add(2, file="box.gcode"), past_prints.NOT_RIGHT)
    page = opened()
    assert page.standing == "3 prints" and not page.words.isVisible()
    assert [row.name.text() for row in page.rows] == ["lid.gcode", "box.gcode", "cube.gcode"]
    assert page.rows[0].words.text() == "3 December 2026, 14:05 · Failed"
    assert page.rows[1].words.text() == "2 December 2026, 14:05 · Practice · Finished · Not right"


def test_one_print(opened):
    key = add()
    page = opened()
    assert page.standing == "1 print"
    page.rows[0].open.click()
    assert page.one.isVisible() and not page.all.isVisible()
    assert page.name.text() == "cube.gcode"
    assert page.how.text() == ("1 December 2026, 14:05. Practice. Finished. Took 52 min, with "
                               "warming up.")
    assert page.settings.text().splitlines() == ["Nozzle 190 °C, bed 50 °C, bed height 133.36 mm",
                                                 "About 5 g of filament (1.5 m)"]
    order = [page.name, page.how, page.turned_out, page.settings, page.delete]
    tops = [each.mapTo(page, each.rect().topLeft()).y() for each in order]
    assert tops == sorted(tops)
    page.turned_out.buttons[past_prints.GOOD].click()
    assert page.turned_out.question.text() == "How did it turn out? You said: Good."
    page.back.click()
    run_until(lambda: "Good" in page.rows[0].words.text())
    assert stored(key).turned_out == past_prints.GOOD
    page.rows[0].open.click()
    page.turned_out.buttons[past_prints.NO_ANSWER].click()          # it can be taken back
    settled(page)
    assert stored(key).turned_out == past_prints.NO_ANSWER


@pytest.mark.parametrize("ended, reason, says", [
    ("failed", "The nozzle is too hot.", "The nozzle is too hot."),
    ("stopped", "Stopped by you.", "You pressed STOP."),
    ("failed", "The crash guard stopped running.",
     "The app's crash guard had stopped, so the app stopped the print."),
    ("failed", "", ""), ("finished", "Odd.", ""), ("cancelled", "", ""), (past_prints.CLOSED, "Closing.", "")])
def test_why_it_ended(ended, reason, says, opened):
    key = add(ended=ended, reason=reason)
    page = opened()
    assert "why" not in page.rows[0].words.text()
    page.open(key)
    assert page.why.text().replace("\u200b", "") == says and page.why.isVisible() == bool(says)
    if says:
        tops = [each.mapTo(page, each.rect().topLeft()).y() for each in (page.how, page.why, page.turned_out)]
        assert tops == sorted(tops)


def test_a_print_going_on_has_no_reason(opened):
    key = add(ended="failed", reason="Too hot.")
    page = opened()
    page.recorder.now = page._now = key
    page.open(key)
    assert not page.why.isVisible()


@pytest.mark.parametrize("mm, words", [(200, "Under 1 g of filament (0.2 m)"),
                                       (49, "Under 1 g of filament"), (0, "Under 1 g of filament")])
def test_a_little_filament(mm, words):
    assert past.filament(mm) == words


def test_the_same_grams_as_on_the_print_page():
    summary = printjob.load("tests/fixtures/cube_first_print.gcode", "PLA").check.summary
    grams = past.filament(summary.filament_mm).split(" g of")[0]
    assert f"{grams} g of filament." in print_words.facts(summary)


def test_a_note_shows_in_the_list(opened):
    long = "Corners lifted on the left, and " * 20
    past_prints.note(add(1), "\n Corners lifted\nsecond line")
    past_prints.note(add(2), long)
    add(3)
    page = opened()
    none, much, short = page.rows
    assert short.note.text() == "Corners lifted" and not none.note.isVisible()
    assert much.note.shown().startswith("Corners") and much.note.shown().endswith("…")
    assert short.open.accessibleName() == "Open cube.gcode, 1 December"


def test_the_question_about_deleting_comes_into_sight(opened):
    key = add()
    page = opened()
    holder = page.window()
    around = QScrollArea()
    around.setWidgetResizable(True)
    around.setWidget(page)
    around.resize(420, 180)
    around.show()
    page.open(key)
    QApplication.processEvents()
    page.delete.click()
    run_until(lambda: around.verticalScrollBar().value() > 0)
    view = around.viewport()
    for each in (page.sure, page.no):
        top = each.mapTo(view, each.rect().topLeft()).y()
        assert 0 <= top and top + each.height() <= view.height()
    around.activateWindow()
    run_until(page.no.hasFocus)
    QTest.keyClick(page.no, Qt.Key.Key_Return)
    assert page.question.isHidden() and stored(key)
    holder.layout().addWidget(around.takeWidget())


def test_what_is_not_known_says_so(opened):
    add(taken=None, bed_height=None, nozzle=None, bed=None, filament_mm=None)
    page = opened()
    page.rows[0].open.click()
    assert page.how.text().endswith("Finished. Time taken: not known.")
    assert page.settings.text().splitlines() == [
        "Nozzle not known, bed not known, bed height not known", "Filament used: not known"]


def test_a_print_going_on_and_one_cut_off(opened):
    start = dt.datetime(2026, 12, 5, 9, 0, tzinfo=ZONE)
    about = {name: CUBE[name] for name in ("file", "printer", "bed_height", "nozzle", "bed")}
    now, old = (past_prints.begin(**about, start=start - dt.timedelta(days=days)) for days in (0, 1))
    page = opened()
    page.recorder.now = now
    page.recorder.read()
    settled(page)
    assert past.NOW in page.rows[0].words.text() and "Ending not known" in page.rows[1].words.text()
    page.open(now)
    assert past.NOW in page.how.text() and not page.delete.isVisible()
    assert not page.turned_out.isVisible()
    page.recorder.now = ""                                          # it ends while it is open
    past_prints.add(**about, start=start, taken=60, ended=printjob.CANCELLED, filament_mm=None)
    page.recorder.read()
    settled(page)
    assert "Cancelled" in page.how.text() and page.delete.isVisible()
    assert page.turned_out.isVisible()
    page.open(old)
    assert page.how.text().endswith(past.CUT_OFF) and page.delete.isVisible()


# ---- the note -------------------------------------------------------------------
@pytest.mark.parametrize("how", ["button", "return", "back", "hide", "another"])
def test_a_note_is_never_lost(opened, how):
    key, other = add(1), add(2)
    page = opened()
    page.open(key)
    QTest.keyClicks(page.turned_out.line, "Corners lifted")
    assert page.turned_out.keep.isEnabled()
    if how == "button":
        page.turned_out.keep.click()
    elif how == "return":
        QTest.keyClick(page.turned_out.line, Qt.Key.Key_Return)
    elif how == "back":
        page.back.click()
    elif how == "hide":
        page.hide()
    else:
        page.open(other)
        assert page.turned_out.line.text() == ""
    settled(page)
    assert stored(key).note == "Corners lifted" and stored(other).note == ""
    assert stored(key).turned_out == past_prints.NO_ANSWER          # a note alone is fine


def test_typing_is_not_disturbed_by_a_new_list(opened):
    key = add()
    page = opened()
    page.open(key)
    QTest.keyClicks(page.turned_out.line, "Half a no")
    page.turned_out.buttons[past_prints.GOOD].click()
    settled(page)
    assert page.turned_out.line.text() == "Half a no" and page.turned_out.unsaved
    page.turned_out.save()
    page.turned_out.ask(key, past_prints.GOOD, "")                  # a list from just before it
    assert page.turned_out.line.text() == "Half a no"
    settled(page)
    assert stored(key).note == "Half a no"


def test_a_note_that_could_not_be_saved_stays_to_try_again(opened, monkeypatch):
    key = add()
    page = opened()
    page.open(key)
    with monkeypatch.context() as full:
        full.setattr(past_prints, "note", lambda *_: False)
        full.setattr(past_prints, "answer", lambda *_: False)
        QTest.keyClicks(page.turned_out.line, "Good one")
        page.turned_out.save()
        page.turned_out.buttons[past_prints.GOOD].click()
        settled(page)
        assert "could not be saved" in page.turned_out.said.text()
        assert page.turned_out.unsaved and page.turned_out.turned_out == past_prints.NO_ANSWER
    page.turned_out.save()
    settled(page)
    assert stored(key).note == "Good one" and not page.turned_out.said.isVisible()


def test_a_note_that_could_not_be_saved_is_kept_when_another_print_opens(opened, monkeypatch):
    key, other = add(1), add(2, file="door.gcode")
    page = opened()
    page.open(key)
    with monkeypatch.context() as full:
        full.setattr(past_prints, "note", lambda *_: False)
        QTest.keyClicks(page.turned_out.line, "Good one")
        page.open(other)
        settled(page)
        assert page.turned_out.line.text() == "" and not page.turned_out.said.isVisible()
        page.open("")
        assert page.words.text() == "Your note about cube.gcode could not be saved. Open it to try again."
        page.open(key)
        assert page.turned_out.line.text() == "Good one" and page.turned_out.said.isVisible()
    page.turned_out.save()
    settled(page)
    assert stored(key).note == "Good one" and stored(other).note == ""
    page.open("")
    assert not page.words.isVisible()


def test_a_long_note_shows_its_beginning(opened):
    key = add()
    past_prints.note(key, "Start " + "of a long note " * 30)
    page = opened(420)
    page.open(key)
    assert page.turned_out.line.cursorPosition() == 0


def test_a_long_note_just_typed_shows_its_beginning_later(opened):
    key = add()
    page = opened(420)
    page.open(key)
    QTest.keyClicks(page.turned_out.line, "Start " + "of a long note " * 10)
    page.turned_out.save()
    settled(page)
    page.open("")
    page.open(key)
    assert page.turned_out.line.cursorPosition() == 0


# ---- deleting, damage, many -------------------------------------------------------
def test_deleting_asks_first(opened):
    key, other = add(1), add(2)
    page = opened()
    page.open(key)
    QTest.keyClicks(page.turned_out.line, "Not needed")
    page.delete.click()
    assert page.sure.isVisible() and not page.delete.isVisible()
    page.no.click()
    assert page.delete.isVisible() and stored(key)
    page.delete.click(), page.yes.click()
    run_until(lambda: page.all.isVisible() and len(page.rows) == 1)
    assert [one.key for one in past_prints.read().prints] == [other]
    assert not page.trouble.isVisible() and not page.turned_out.said.isVisible()


def test_a_print_that_cannot_be_deleted(opened, monkeypatch):
    key = add()
    page = opened()
    page.open(key)
    monkeypatch.setattr(past_prints, "delete", lambda key: False)
    page.delete.click(), page.yes.click()
    settled(page)
    assert page.trouble.text() == past.NOT_DELETED and page.one.isVisible() and page.delete.isVisible()
    page.turned_out.buttons[past_prints.GOOD].click()               # and it still works
    settled(page)
    assert stored(key).turned_out == past_prints.GOOD


def test_damage_is_told(opened):
    add(1)
    (past_prints.FOLDER / f"{add(2)}.json").write_text("{")
    page = opened()
    assert page.words.text() == ("1 print could not be read. It was put aside, and the others are "
                                 "not affected.")
    assert len(page.rows) == 1


def test_damage_found_while_saving_is_told(opened):
    key = add()
    add(2)
    page = opened()
    page.open(key)
    (past_prints.FOLDER / f"{key}.json").write_text("{")
    page.turned_out.buttons[past_prints.GOOD].click()
    settled(page)
    assert "could not be read" in page.words.text() and page.words.isVisible()
    page.recorder.read()
    settled(page)
    assert "1 print could not be read" in page.words.text()         # still, and once


def test_an_empty_list_with_damage_never_says_no_prints_yet(opened):
    (past_prints.FOLDER / f"{add()}.json").write_text("{")
    page = opened()
    assert page.words.text() == "1 print could not be read. It was put aside."
    assert page.standing == ""


def test_many_prints_come_fifty_at_a_time(opened):
    for hour in range(120):
        past_prints.add(**CUBE, start=dt.datetime(2026, 1, 1, tzinfo=ZONE) + dt.timedelta(hours=hour))
    page = opened()
    every = [one.key for one in past_prints.read().prints]
    assert page.standing == "120 prints" and page.pages.isVisible()
    for first, words in ((0, "1 to 50 of 120"), (50, "51 to 100 of 120"), (100, "101 to 120 of 120")):
        assert [row.key for row in page.rows] == every[first:first + 50] and page.which.text() == words
        assert all(row.isVisible() for row in page.rows) and len(page.findChildren(past.Row)) == 50
        assert page.newer.isEnabled() == bool(first) and page.older.isEnabled() == (first < 100)
        page.older.click()
    page.rows[3].open.click()           # a row that was used before opens what it shows now
    assert page._open == every[103]
    page.back.click()
    assert page.which.text() == "101 to 120 of 120"         # back where they were
    for key in every[100:]:
        past_prints.delete(key)
    page.recorder.read()
    settled(page)
    assert page.which.text() == "51 to 100 of 100" and not page.older.isEnabled()
    rows = page.rows
    page.recorder.read()
    settled(page)
    assert page.rows is rows                                        # nothing new: nothing jumps


def test_a_long_name_fits_a_narrow_page(opened):
    add(file="a_very_long_name_without_any_spaces_" * 6 + ".gcode")
    page = opened(wide=340)
    page.rows[0].open.click()
    QApplication.processEvents()
    assert page.window().width() == 340


def test_the_printer_is_named_only_if_there_are_two(opened):
    key = add(1, printer="One")
    page = opened()
    page.open(key)
    assert "Printer:" not in page.settings.text()
    add(2, printer="Two")
    page.recorder.read()
    settled(page)
    assert "Printer: One" in page.settings.text()


def test_a_print_that_closing_the_app_ended(opened):
    key = add(1, ended=past_prints.CLOSED)
    page = opened()
    assert "Ended by closing the app" in page.rows[0].words.text()
    page.open(key)
    assert "You closed the app during this print, so it ended. Took" in page.how.text()
    assert "Failed" not in page.how.text()


def test_an_ending_from_a_newer_version_is_not_blamed_on_the_app(opened):
    key = add(1)
    file = past_prints.FOLDER / f"{key}.json"
    file.write_text(file.read_text().replace('"finished"', '"paused for good"'))
    page = opened()
    assert "Ending not known" in page.rows[0].words.text() and not page.words.isVisible()
    page.open(key)
    assert "does not know how this one ended. Took 52 min" in page.how.text()
    assert "stopped working" not in page.how.text()


def test_two_notes_that_both_could_not_be_saved_are_both_kept(opened, monkeypatch):
    page, key = opened(), add()
    one, two = TurnedOut(page.recorder), TurnedOut(page.recorder)
    for box, words in ((one, "from here"), (two, "from there")):
        box.ask(key)
        QTest.keyClicks(box.line, words)
    with monkeypatch.context() as full:
        full.setattr(past_prints, "note", lambda *_: False)
        one.save(), two.save()
        run_until(lambda: not one._on_the_way and not two._on_the_way)
    assert page.recorder.unsaved[key].text == two.line.text() == "from here / from there"
    two.save()
    run_until(lambda: not two._on_the_way)
    assert stored(key).note == "from here / from there" and not page.recorder.unsaved


def test_a_refused_note_never_hides_a_newer_one(opened, monkeypatch):
    """The second box never knew of the first note. Then its own is shown in the first."""
    page, key = opened(), add()
    one, two = TurnedOut(page.recorder), TurnedOut(page.recorder)
    one.ask(key), two.ask(key)
    QTest.keyClicks(one.line, "first")
    one.save()
    run_until(lambda: not one._on_the_way)
    QTest.keyClicks(two.line, "second")
    with monkeypatch.context() as full:
        full.setattr(past_prints, "note", lambda *_: False)
        two.save()
        run_until(lambda: not two._on_the_way)
    one.ask(key, note="first")
    assert one.line.text() == "second"
    one.save()
    run_until(lambda: not one._on_the_way)
    assert stored(key).note == "first / second" == one.line.text()


def test_notes_together():
    assert record.together("a", "", "b") == "a / b" and record.together("a / b", "b") == "a / b"
    assert record.together("lifted", "not lifted") == "lifted / not lifted"
