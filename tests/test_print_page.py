"""The Print page: one page at a time, nothing hidden, and only the newest check counts."""
import threading

import pytest
from app_helpers import carry_on, go, heat, printer, run_until, where
from PySide6.QtCore import QMimeData, QPoint, QRect, QSize, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QFontMetrics
from PySide6.QtWidgets import QApplication
from test_cooling import cool_down, says as cooling_says
from test_printing_panel import at, begin, choose, ended, ready  # noqa: F401  (a fixture)
from test_printjob import BODY, END, START, job_from

from vector3 import cooling, places, print_words, proof
from vector3 import link as L
from vector3 import printjob as P
from vector3.chooser import clear_spot
from vector3.filecheck import FileCheck, Finding
from vector3.gate import Limits
from vector3.panels import printing as page
from vector3.worker import Reading

GOOD, BAD = START + BODY + END, START.replace("S190", "S250") + BODY + END
WARM_BED = "Warming up the bed to 50 °C. Then the nozzle heats up, and printing starts."
WARM_NOZZLE = "Warming up the nozzle to 190 °C. Then printing starts."


@pytest.fixture
def at_print(ready):  # noqa: F811
    window, path = ready
    go(window, places.PRINT)
    return window, path


def showing(panel):
    """The one page that shows."""
    pages = {page.READY: panel.ready, page.CHECK: panel.before, page.PRINT: panel.during,
             "ended": panel.ended}
    found = [name for name, widget in pages.items() if widget.isVisibleTo(panel)]
    assert len(found) == 1, found
    return panel._page() if found == ["ended"] else found[0]


# ---- one page at a time ----------------------------------------------------------
def test_from_a_file_to_the_part_can_come_off(at_print):
    window, _ = at_print
    panel = window.printing
    run_until(lambda: panel.heading.text() == "Ready to print")
    assert showing(panel) == page.READY
    begin(at_print)
    assert showing(panel) == page.PRINT
    at(panel, P.PRINTING)
    run_until(lambda: "left" in panel.left.text())
    assert not panel.phase.isVisible() and panel.left.isVisible() and panel.left.property("role") == "number"
    assert ended(panel).kind == P.FINISHED
    cooling_says(window, "Not yet")
    assert showing(panel) == page.COOL_DOWN
    run_until(lambda: window.places.buttons[places.PRINT].status == "Cooling down")
    cool_down(window)
    cooling_says(window, cooling.CAN_COME_OFF)
    assert showing(panel) == page.FINISHED and panel.cool.property("role") == "heading"
    assert panel.ended.text() == "The print is finished" and panel.ended.isVisible()
    panel.another.click()
    assert showing(panel) == page.READY and panel._path is None


@pytest.mark.parametrize("how, kind", [("cancel", P.CANCELLED), ("stop", P.STOPPED), ("cable", P.FAILED)])
def test_other_endings_say_so_and_never_finished(at_print, how, kind):
    window, _ = at_print
    panel = begin(at_print)
    at(panel, P.PRINTING)
    if how == "cancel":
        panel.cancel.click(), panel.yes.click()
        assert panel.phase.isVisible() and not panel.left.isVisible()
    elif how == "stop":
        window.stop.click()
    else:
        window.connection.port.unplug()
    assert ended(panel).kind == kind
    assert showing(panel) == page.COOL_DOWN
    assert "finished" not in panel.ended.text() and panel.ended.property("role") == "heading"
    if how == "cable":
        assert "may still be on" in panel.ended_detail.text() and panel.ended_detail.isVisibleTo(panel)
        window.connection.port.plug_in()
        run_until(lambda: panel._ending.heaters_off)


def test_with_no_part_the_last_page_says_how_it_ended(at_print):
    panel = begin(at_print)
    at(panel, P.WARMING["bed"])
    panel.cancel.click(), panel.yes.click()
    assert ended(panel).kind == P.CANCELLED
    assert showing(panel) == page.FINISHED and "cancelled" in panel.ended.text()
    assert not panel.cool.isVisible()


def test_how_it_ended_stays_until_the_person_goes_on(at_print):
    """Nothing that happens by itself may take it away."""
    window, _ = at_print
    panel = begin(at_print)
    at(panel, P.PRINTING)
    window.stop.click()
    ended(panel)
    carry_on(window)
    window.worker.material_changed.emit("ABS")
    window.worker.claimed.emit("")
    panel._stamp = (*panel._stamp[:-1], "another height")
    window.worker.busy_changed.emit("")
    assert panel._ending is not None and showing(panel) == page.COOL_DOWN
    run_until(panel.again.isEnabled)
    panel.again.click()
    run_until(lambda: panel._job is not None)
    assert showing(panel) == page.CHECK and not panel.clear_bed.isChecked()


# ---- the first seconds after a print ----------------------------------------------
@pytest.fixture
def just_ended(at_print, monkeypatch):
    """A print has just ended, with no reading since. The clock stands still, and readings
    come only from read(bed, nozzle)."""
    window, _ = at_print
    panel, now = begin(at_print), [0.0]
    ended(panel)
    window.worker.reading.disconnect(panel._show_reading)
    now[0] = panel._now()
    monkeypatch.setattr(type(panel), "clock", staticmethod(lambda: now[0]))
    panel._cooling.begin()
    panel._ended_at = now[0]
    panel._show_cooling()

    def later(seconds):
        now[0] += seconds
        panel._show_cooling()

    def read(bed, nozzle):
        now[0] += 1
        panel._show_reading(Reading(nozzle, bed, 0, 0, homed=True))
    return window, panel, later, read


def looks(panel):
    return (panel.cool.text(), panel.cool_detail.text()) == (
        "Checking how hot it is", "Treat the nozzle and the bed as hot. Keep the hood down.")


def test_a_good_print_never_ends_with_cannot_tell(at_print):
    window, _ = at_print
    panel, said = window.printing, []
    panel.progressed.connect(lambda: said.append(panel.cool.text()))
    begin(at_print)
    ended(panel)
    run_until(lambda: (said.append(panel.cool.text()), "Not yet" in panel.cool.text())[1])
    assert "Checking how hot it is" in said and cooling.CANNOT_TELL not in said


def test_the_first_reading_ends_the_first_look(just_ended):
    window, panel, later, read = just_ended
    assert looks(panel) and showing(panel) == page.COOL_DOWN and panel.standing == "Cooling down"
    bed, nozzle = panel._cooling.bed.degrees, panel._cooling.nozzle.degrees
    read(bed, None)                             # only one of the two
    assert looks(panel)
    read(bed, nozzle)
    assert "Not yet" in panel.cool.text()
    later(30)                                   # and it does not come back
    assert panel.cool.text() == cooling.CANNOT_TELL


def test_the_first_look_lasts_ten_seconds_at_most(just_ended):
    _, panel, later, _ = just_ended
    later(8.5)
    assert looks(panel)
    later(1)                                    # it is looked at once a second
    assert panel.cool.text() == cooling.CANNOT_TELL and "no new" in panel.cool_detail.text()


def test_one_odd_reading_ends_the_first_look_at_once(just_ended):
    _, panel, _, read = just_ended
    read(0, panel._cooling.nozzle.degrees)
    assert panel.cool.text() == cooling.CANNOT_TELL and "does not look right" in panel.cool_detail.text()


@pytest.mark.parametrize("wrong", ["hood", "cable", "danger"])
def test_anything_wrong_ends_the_first_look_for_good(just_ended, monkeypatch, wrong):
    window, panel, later, _ = just_ended
    with monkeypatch.context() as trouble:
        if wrong == "danger":
            trouble.setattr(window.worker.supervisor, "danger", True)
        else:
            trouble.setattr(window.worker.link, "state",
                            {"hood": L.NOT_ANSWERING, "cable": L.DISCONNECTED}[wrong])
        later(1)
        assert panel.cool.text() == cooling.CANNOT_TELL and "as hot" in panel.cool_detail.text()
    later(1)                                    # over again, and still within the ten seconds
    assert panel.cool.text() == cooling.CANNOT_TELL


# ---- nothing hidden ---------------------------------------------------------------
@pytest.mark.parametrize("wrong, why", [
    ("cable", "Connect the printer"), ("hood", "Connect the printer"), ("stopped", "Carry on"),
    ("danger", "heaters may still be on"), ("sensor", "nozzle temperature"), ("job", "The test job"),
    ("proof", "Stop test"), ("warm", "under 100"), ("material", "Choose the plastic")])
def test_what_stops_a_print_is_said_before_a_file_is_chosen(connected, monkeypatch, wrong, why):
    go(connected, places.PRINT)
    panel, port = connected.printing, connected.connection.port
    run_until(lambda: panel.heading.text() == "Ready to print")
    assert not panel.first.isVisible()
    if wrong == "cable":
        port.unplug()
    elif wrong == "hood":
        printer(connected).hood_up()
    elif wrong == "stopped":
        connected.stop.click()
    elif wrong == "danger":
        heat(connected, "M104 S190")
        port.unplug()
    elif wrong == "sensor":
        printer(connected).nozzle.unplugged = True
    elif wrong == "job":
        connected.worker.claim("The test job")
    elif wrong == "proof":
        monkeypatch.setattr(proof, "why_not_print", lambda port, limits: "Do the Stop test first.")
    elif wrong == "warm":
        monkeypatch.setattr(page, "too_warm", lambda nozzle: "Wait until it is under 100 °C.")
    else:
        connected.worker.link.gate.material = None
    if wrong in ("proof", "warm", "material"):
        panel._refresh()
    # The danger page covers it, but the page behind it has to be right as well.
    run_until(lambda: panel.first.isVisibleTo(panel) and why in panel.first.text())
    assert panel.isVisible() == (wrong != "danger")
    assert panel.heading.text() == "Not ready to print yet"
    run_until(lambda: connected.places.buttons[places.PRINT].status == "Not ready")
    if wrong == "danger":
        port.plug_in()
        run_until(lambda: not connected.danger.isVisible())


def test_refusals_are_on_the_page_and_line_numbers_in_the_details(at_print):
    window, path = at_print
    path.write_text(BAD)
    choose(window, path)
    panel = window.printing
    assert panel.verdict.text() == "Do not print this file"
    assert panel.details.isHidden() and panel.findings.isVisible()
    for refusal in panel._job.check.refusals:
        assert refusal.message in panel.findings.text().replace("\u200b", "")
    assert "Line " not in panel.findings.text()
    panel.more.click()
    assert panel.details.isVisible() and "Line 2 (M104 S250)" in panel.details.text()
    assert "File: part.gcode" in panel.details.text()
    panel.more.click()
    assert panel.details.isHidden() and panel.findings.isVisible()


def test_every_finding_is_always_listed():
    check = FileCheck(refusals=(Finding("One.", 3, "G1"), Finding("Two.")), hidden_refusals=4,
                      warnings=(Finding("Three.", 9, "G2"), Finding("Three.", 10, "G2")))
    words = print_words.problems(check)
    assert all(each in words for each in ("One.", "Two.", "and 4 more", "Three.", "first problem"))
    assert words.count("Three.") == 1               # said once; both lines are in the details
    assert "Line 9" in print_words.details("a", check) and "Line 10" in print_words.details("a", check)


def test_the_box_names_the_warning_only_if_it_is_the_only_one(tmp_path):
    # Nothing to warn about but the brim: the right height, the slow bed move first, all on the glass.
    clean = GOOD.replace("Z130", f"Z{Limits().z_bottom:g}").replace(
        "G1 X2 Y2 F3000\nG1 Z0.3 F150\n", "G1 Z0.3 F150\nG1 X2 Y6 F3000\n")

    def words(notes):
        return print_words.anyway(job_from(tmp_path, notes + clean).check.warnings)
    assert words("") == "Print it, even if there is no brim"
    assert words(";TYPE:External perimeter\n; brim_width = 0\n") == "Print without a brim"
    one = Finding("This file has no brim around the part.")
    assert print_words.anyway((one, Finding("The bed height is out of date."))) == print_words.READ_THEM
    assert print_words.anyway((Finding("The bed height is out of date."),)) == print_words.READ_THEM


# ---- only the newest check counts ----------------------------------------------------
@pytest.fixture
def held(monkeypatch):
    """Each check reads the file at once, then waits for its turn to answer."""
    real, turns = P.load, []

    def load(*what):
        job, turn = real(*what), threading.Event()
        turns.append(turn)
        turn.wait(10)
        return job
    monkeypatch.setattr(P, "load", load)
    yield turns
    for turn in turns:
        turn.set()


def test_an_older_ok_is_never_shown(at_print, held):
    window, path = at_print
    panel, seen = window.printing, []
    panel.progressed.connect(lambda: seen.append((panel._job, panel.verdict.text())))
    panel.load(str(path))
    run_until(lambda: len(held) == 1)           # the first check has read the good file
    panel.load(str(path))                       # a second is queued behind it
    held[0].set()
    run_until(lambda: len(held) == 2)           # and has read the good file too
    path.write_text(BAD)
    panel.load(str(path))                       # the newest
    held[1].set()
    run_until(lambda: len(held) == 3)
    for _ in range(20):
        QApplication.processEvents()
    assert panel._job is None and panel.verdict.text() == page.CHECKING
    assert panel.why_not.text() == "Checking the file..."
    held[2].set()
    run_until(lambda: panel._job is not None)
    assert not panel._job.check.ok and panel.verdict.text() == "Do not print this file"
    assert not any(job and job.check.ok or "good" in words or "Read this" in words for job, words in seen)


@pytest.mark.parametrize("first", [0, 1])
def test_answers_in_either_order(at_print, first):
    window, path = at_print
    choose(window, path)
    panel, good = window.printing, window.printing._job

    class Answer:
        def __init__(self, job):
            self.job = job
        cancelled = staticmethod(lambda: False)
        exception = staticmethod(lambda: None)

        def result(self):
            return self.job
    path.write_text(BAD)
    bad = P.load(str(path), "PLA", window.worker.limits)
    panel._job, panel._check, panel._checking = None, 7, True
    answers = [(Answer(good), (6, "old")), (Answer(bad), (7, "new"))]
    for answer in (answers[first], answers[1 - first]):
        panel._show_check(*answer)
        assert panel._job in (None, bad)
    assert panel._job is bad and panel._stamp == "new"


def test_a_changed_file_says_why_it_is_checked_again(at_print):
    window, path = at_print
    choose(window, path)
    panel = window.printing
    panel.accept.click(), panel.clear_bed.click()
    path.write_text(BAD)
    panel.print.click()
    assert panel._job is None and not panel.running
    run_until(lambda: panel._job is not None)
    assert panel.note.isVisible() and "has changed" in panel.note.text()      # still there to read
    assert panel.verdict.text() == "Do not print this file"


# ---- dragging ----------------------------------------------------------------------
def drag(window, *names, onto=None):
    """Real events. Returns whether the page took them."""
    onto = onto or window.printing.drop_here
    data = QMimeData()
    data.setUrls([name if isinstance(name, QUrl) else QUrl.fromLocalFile(str(name)) for name in names])
    place, copy = onto.rect().center(), Qt.DropAction.CopyAction
    left, none = Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
    enter = QDragEnterEvent(place, copy, data, left, none)
    QApplication.sendEvent(onto, enter)
    if enter.isAccepted():
        QApplication.sendEvent(window, QDropEvent(place, copy, data, left, none))
    return enter.isAccepted()


def test_a_dragged_file_gets_the_same_check(at_print):
    window, path = at_print
    panel = window.printing
    path.write_text(BAD)
    assert drag(window, path)
    run_until(lambda: panel._job is not None)
    assert showing(panel) == page.CHECK and panel.verdict.text() == "Do not print this file"
    dragged = panel._job
    choose(window, path)
    assert panel._job == dragged
    path.write_text(GOOD)
    run_until(panel.choose.isEnabled)
    assert drag(window, path, onto=panel.before)        # on to this page too
    run_until(lambda: panel._job is not None and panel._job.check.ok)


def test_what_is_not_one_file_changes_nothing(at_print, tmp_path):
    window, path = at_print
    panel = window.printing
    assert drag(window, path, path) and "one print file" in panel.note.text()
    assert drag(window, tmp_path) and "folder" in panel.note.text() and panel.note.isVisible()
    assert panel._path is None and showing(panel) == page.READY
    assert not drag(window, QUrl("https://example.com/part.gcode"))
    assert not drag(window)
    choose(window, path)
    assert not panel.note.isVisible()
    job = panel._job
    drag(window, tmp_path)
    assert panel._job is job and panel._path == str(path)


@pytest.mark.parametrize("during", ["print", "another job", "another place"])
def test_a_drop_at_another_time_changes_nothing(at_print, tmp_path, during):
    window, path = at_print
    panel, other = window.printing, tmp_path / "other.gcode"
    other.write_text(BAD)
    if during == "print":
        begin(at_print)
        at(panel, P.PRINTING)
    else:
        choose(window, path)
        if during == "another job":
            window.worker.claim("The test job")
            run_until(lambda: not panel.other.isEnabled())
        else:
            go(window, places.BED)
    job, run, before = panel._job, panel._run, showing(panel) if window.place == places.PRINT else ""
    checks = panel._check
    assert not drag(window, other, onto=window.centralWidget())
    panel.drop([str(other)]) if during != "another place" else None     # even if it got this far
    assert (panel._job, panel._run, panel._check, panel._path) == (job, run, checks, str(path))
    assert not before or showing(panel) == before
    if during == "print":
        assert ended(panel).kind == P.FINISHED


# ---- heating -------------------------------------------------------------------------
def step(command="", waits="", target=0.0, feeds=False):
    return P.Step(1, command, waits=waits, target=target, feeds=feeds)


def wait(part, target):
    return step(waits=part, target=target)


FEED = step("G1 E1", feeds=True)


@pytest.mark.parametrize("steps, words", [
    ([wait("bed", 50), wait("nozzle", 190), FEED], [WARM_BED, WARM_NOZZLE]),
    # B46: the bed is waited for twice, and the nozzle is switched on in between.
    ([wait("bed", 50), step("M104 S190"), wait("bed", 50), wait("nozzle", 190), FEED], [WARM_BED, WARM_NOZZLE]),
    ([wait("bed", 40), wait("bed", 60), wait("nozzle", 200), FEED],
     [WARM_BED.replace("50", "60"), WARM_NOZZLE.replace("190", "200")]),
    ([wait("nozzle", 190), wait("bed", 50), FEED],
     ["Warming up the nozzle to 190 °C. Then the bed heats up, and printing starts.",
      "Warming up the bed to 50 °C. Then printing starts."]),
    ([wait("nozzle", 190), FEED, wait("bed", 50)], [WARM_NOZZLE]),
    ([wait("bed", 50), wait("nozzle", 150), wait("bed", 60), FEED],
     ["Warming up the bed to 50 °C. There is more to warm up after that, and then printing starts.",
      "Warming up the nozzle to 150 °C. Then the bed heats up, and printing starts.",
      "Warming up the bed to 60 °C. Then printing starts."])])
def test_printing_never_starts_before_both_are_warm(steps, words):
    heating = print_words.first_heating(steps)
    assert [print_words.warming(heating[at:]) for at in range(len(heating))] == words


def test_the_words_follow_the_real_order(at_print):
    window, _ = at_print
    panel, said = window.printing, []
    panel.progressed.connect(lambda: said.append(panel.detail.text().split(". At least")[0] + ".")
                             if panel.running and "Warming" in panel.phase.text() else None)
    begin(at_print)
    at(panel, P.PRINTING)
    assert list(dict.fromkeys(said)) == [WARM_BED, WARM_NOZZLE]
    assert window.printing._laid
    panel._show_progress(P.Progress(P.WARMING["nozzle"], 0, 60, "nozzle", 195))
    assert "goes on when the nozzle reaches 195 °C" in panel.detail.text()      # even at 0 %


# ---- the other places during a print ----------------------------------------------------
def test_the_strip_and_the_list_show_the_time_left(at_print):
    window, _ = at_print
    panel = window.printing
    begin(at_print)
    at(panel, P.PRINTING)
    assert not window.strip.isVisible()
    for place, words in ((places.BED, "The bed is in use"), (places.FILAMENT, "The nozzle is in use"),
                         (places.SET_UP, "The Stop test"), (places.HELP, "")):
        go(window, place)
        assert window.strip.isVisible() and words in window.strip.why.text()
        assert window.strip.why.isVisible() == bool(words)
    run_until(lambda: "left" in window.strip.doing.text()
              and window.places.buttons[places.PRINT].status == "Under 1 min left")
    assert window.strip.doing.text() == "Printing, less than a minute left"
    window.strip.button.click()
    assert window.place == places.PRINT and not window.strip.isVisible()
    go(window, places.BED)
    ended(panel)
    run_until(lambda: not window.strip.isVisible())


def test_no_time_is_said_once_it_is_being_cancelled(at_print, monkeypatch):
    window, _ = at_print
    panel, go_on = window.printing, threading.Event()
    shut_down = P.PrintRun._shut_down
    monkeypatch.setattr(P.PrintRun, "_shut_down", lambda run: go_on.wait(20) and shut_down(run))
    begin(at_print)
    at(panel, P.PRINTING)
    button = window.places.buttons[places.PRINT]
    run_until(lambda: "left" in button.status)
    panel.cancel.click(), panel.yes.click()
    try:
        go(window, places.BED)
        run_until(lambda: button.status == "Cancelling")
        for _ in range(3):                      # later news from the print must not bring it back
            window.worker.busy_changed.emit(window.worker.doing)
            panel._show_progress(P.Progress(P.PRINTING, 50, 1000))
            QApplication.processEvents()
            window._show_statuses()
            assert panel.running and button.status == "Cancelling"
            assert window.strip.isVisible() and window.strip.doing.text() == "Cancelling the print"
    finally:
        go_on.set()
    assert ended(panel).kind == P.CANCELLED
    run_until(lambda: not window.strip.isVisible() and button.status != "Cancelling")


def test_the_words_change_once_the_time_is_sure(at_print):
    window, _ = at_print
    panel = begin(at_print)
    at(panel, P.PRINTING)
    panel._run, run = object(), panel._run              # no more news from the real print
    window.worker.busy_changed.disconnect(panel._show_doing)
    panel._progressed.disconnect(panel._show_progress)
    try:
        for sure, left, under, status, strip in (
                (False, "At least 35 min left", "The app gets a better idea as the print goes on.",
                 "35+ min left", "Printing, at least 35 min left"),
                (True, "About 40 min left", "This is an estimate.", "40 min left",
                 "Printing, about 40 min left"),
                (True, "About 45 min left", "This is an estimate.", "45 min left",     # slower: it shows
                 "Printing, about 45 min left")):
            seconds = 44 * 60 if "45" in left else 38 * 60
            panel._show_progress(P.Progress(P.PRINTING, 20, seconds, left_is_sure=sure))
            assert (panel.left.text(), panel.detail.text(), panel.standing, panel.going_on) == (
                left, under, status, strip)
        panel._show_progress(P.Progress(P.PRINTING, 20, 38 * 60, "nozzle", 195, left_is_sure=False))
        assert panel.detail.text().endswith("At least 35 min of printing to go.")
    finally:
        panel._run = run
        panel._progressed.connect(panel._show_progress)
    ended(panel)


def test_no_time_is_said_while_it_warms_up(at_print):
    window, _ = at_print
    panel = begin(at_print)
    at(panel, P.WARMING["bed"])
    assert panel.going_on == "Printing, warming up the bed" and panel.standing == "Printing"
    assert not panel.left.isVisible()


def test_every_time_fits_in_the_list(window):
    button, panel = window.places.buttons[places.PRINT], window.printing
    _, line = button.fonts()
    panel._run = object()
    try:
        for sure, last in ((True, "99 h 55 min left"), (False, "99 h 55+ min left")):
            for seconds in (10, 60, 35 * 60, 5000, 12 * 3600 + 55 * 60, 99 * 3600 + 55 * 60):
                panel.left.setText(print_words.time_left(seconds, sure))
                assert QFontMetrics(line).horizontalAdvance(panel.standing) <= button.WIDE - 15, panel.standing
            assert panel.standing == last
    finally:
        panel._run = None
    assert QFontMetrics(line).horizontalAdvance("Cooling down") <= button.WIDE - 15


# ---- names and the smallest window ---------------------------------------------------------
def in_reach(window, *widgets):
    """No sideways scrolling, and each of them can be scrolled to and seen in full."""
    for _ in range(4):
        QApplication.processEvents()
    assert window._scroll.horizontalScrollBar().maximum() == 0
    for widget in widgets:
        window._scroll.ensureWidgetVisible(widget)
        QApplication.processEvents()
        area = where(window, window._scroll)
        assert widget.isVisible() and area.contains(where(window, widget)), widget.text()


@pytest.mark.parametrize("letters", [48, 250])
def test_a_long_name_hides_nothing_in_the_smallest_window(at_print, tmp_path, letters):
    window, _ = at_print
    name = "start_" + "W" * (letters - 15) + "end.gcode"
    path = tmp_path / name
    path.write_text(START.replace("M190 S50", "M190 S45") + BODY + END)
    window.resize(1, 1)
    panel = window.printing
    choose(window, path)
    in_reach(window, panel.print, panel.other, panel.more, panel.accept, panel.clear_bed)
    shown = panel.file.shown()
    assert len(name) == letters and shown.startswith("start_") and shown.endswith("end.gcode") and "…" in shown
    panel.more.click()
    assert name in panel.details.text().replace("\u200b", "")
    in_reach(window, panel.print, panel.more)
    panel.more.click()
    panel.accept.click(), panel.clear_bed.click()
    panel.print.click()
    at(panel, P.PRINTING)
    in_reach(window, panel.cancel)
    assert panel.printed.shown().endswith("end.gcode")
    panel.cancel.click()
    in_reach(window, panel.yes, panel.no)
    panel.yes.click()
    ended(panel)
    in_reach(window, panel.another, panel.again)
    run_until(panel.again.isEnabled)
    panel.again.click()                         # "About the last print, ..." is there as well
    run_until(lambda: panel._job is not None)
    assert panel.cool_detail.isVisible() and "end.gcode" in panel.cool_detail.text().replace("\u200b", "")
    in_reach(window, panel.print)


def test_a_refused_file_with_a_long_line_does_not_widen_the_page(at_print):
    window, path = at_print
    path.write_text(START + BODY + "M" + "9" * 300 + "\n" + END)
    window.resize(1, 1)
    choose(window, path)
    panel = window.printing
    panel.more.click()
    assert not panel._job.check.ok
    in_reach(window, panel.other, panel.more)


# ---- the file chooser ------------------------------------------------------------------------
SCREEN, CHOOSER = QRect(0, 30, 1440, 800), QSize(880, 448)


@pytest.mark.parametrize("window", [
    QRect(400, 60, 582, 450), QRect(400, 60, 582, 760), QRect(60, 60, 582, 760), QRect(850, 60, 582, 760),
    QRect(400, 500, 582, 330), QRect(0, 30, 1440, 800), QRect(200, 300, 1000, 500)],
    ids=["small", "tall", "left", "right", "low", "full", "wide and low"])
@pytest.mark.parametrize("screen", [SCREEN, QRect(0, 25, 1024, 640)], ids=["usual", "small"])
def test_the_chooser_is_never_over_stop(window, screen):
    window = window.intersected(screen)
    bar = QRect(window.left() + 12, window.top() + 40, window.width() - 24, 130)
    stop = QRect(bar.right() - 160, bar.top() + 10, 150, 54)
    spot = QRect(clear_spot(CHOOSER, screen, window, bar, stop), CHOOSER)
    assert not spot.intersects(stop)
    assert screen.contains(spot) or screen.height() < 700


def test_the_window_moves_the_chooser(window, monkeypatch):
    go(window, places.PRINT)
    opened = []
    window.printing.chooser_opened.connect(opened.append)
    window.printing.choose.click()
    [dialog] = opened
    QApplication.processEvents()
    stop = QRect(window.stop.mapToGlobal(QPoint(0, 0)), window.stop.size())
    assert dialog.isVisible() and not dialog.isModal() and not dialog.frameGeometry().intersects(stop)
    dialog.close()
