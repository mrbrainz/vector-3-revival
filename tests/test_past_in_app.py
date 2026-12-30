"""Past prints in the whole app: each print is kept, asked about, and never disturbed by it."""
import datetime as dt
import threading
import time

import pytest
from app_helpers import go, printer, run_until, where
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from test_print_page import in_reach
from test_printing_panel import at, begin, ended, ready  # noqa: F401  (a fixture)
from test_printjob import END, LONG, START

from vector3 import past_prints, places, unfinished
from vector3 import printjob as P
from vector3.panels.past import PastPanel


def only():
    (one,), unreadable = past_prints.read()
    assert not unreadable
    return one


def read_again(window):
    """Until the pages have been told of a list that was read after this moment."""
    listed, recorder = [], window.past.recorder
    asked = threading.Event()
    recorder.do(asked.set)
    run_until(asked.is_set)
    recorder.listed.connect(listed.append)
    recorder.read()
    run_until(lambda: listed)
    recorder.listed.disconnect(listed.append)


@pytest.fixture
def done(ready):  # noqa: F811
    """A print that has just finished. (window, the Print page)"""
    window, _ = ready
    go(window, places.PRINT)
    panel = begin(ready)
    assert not panel.turned_out.isVisible()
    assert ended(panel).kind == P.FINISHED
    run_until(lambda: panel._kept)
    return window, panel


def test_asked_after_a_print_and_found_in_past_prints(done):
    window, panel = done
    assert panel.turned_out.isVisible() and not panel.kept_row.isVisible()
    tops = [where(window, each).top() for each in (panel.ended, panel.cool, panel.turned_out, panel.another)]
    assert tops == sorted(tops)                         # the heat comes first
    panel.turned_out.buttons[past_prints.NOT_RIGHT].click()
    assert panel.kept.isVisible() and panel.kept.text() == "Kept in Past prints."
    QTest.keyClicks(panel.turned_out.line, "Corners lifted")
    panel.see_past.click()
    assert window.place == places.PAST and window.past.name.text() == "part.gcode"
    run_until(lambda: window.past.turned_out.line.text() == "Corners lifted")
    assert (only().turned_out, only().note) == (past_prints.NOT_RIGHT, "Corners lifted")
    run_until(lambda: window.places.buttons[places.PAST].status == "1 print")


def test_skip_and_print_another(done):
    window, panel = done
    QTest.keyClicks(panel.turned_out.line, "Typed, not saved")
    panel.turned_out.buttons[past_prints.NO_ANSWER].click()
    assert not panel.turned_out.isVisible() and panel.kept.isVisible()
    run_until(lambda: only().note == "Typed, not saved")
    assert only().turned_out == past_prints.NO_ANSWER


def test_a_note_is_kept_when_another_file_is_wanted(done):
    window, panel = done
    QTest.keyClicks(panel.turned_out.line, "Good one")
    run_until(panel.another.isEnabled)
    panel.another.click()
    assert not panel.turned_out.isVisible() and not panel.kept_row.isVisible()
    run_until(lambda: only().note == "Good one")


def test_a_note_is_kept_when_the_app_closes(done):
    window, panel = done
    QTest.keyClicks(panel.turned_out.line, "Last words")
    window.close()
    run_until(lambda: not window.isVisible(), 20)
    assert only().note == "Last words"


def test_an_answer_on_a_full_disk_is_asked_again(done, monkeypatch):
    window, panel = done
    asked = panel.turned_out
    with monkeypatch.context() as full:
        full.setattr(past_prints, "answer", lambda *_: False)
        full.setattr(past_prints, "note", lambda *_: False)
        for _ in range(2):
            QTest.keyClicks(asked.line, "Nice")
            asked.buttons[past_prints.GOOD].click()
            run_until(lambda: asked.said.isVisible() and not asked._on_the_way)
            assert asked.isVisible() and not panel.kept_row.isVisible() and not asked.turned_out
            read_again(window)
            assert asked.said.isVisible() and "could not be saved" in asked.said.text()
        asked.buttons[past_prints.NO_ANSWER].click()    # Skip: but the note is still not saved
        run_until(lambda: asked.isVisible() and asked.said.isVisible() and not asked._on_the_way)
        assert asked.line.text() == "NiceNice"
    asked.buttons[past_prints.GOOD].click()
    asked.save()
    run_until(lambda: panel.kept_row.isVisible() and not asked._on_the_way and not asked.said.isVisible())
    assert (only().turned_out, only().note) == (past_prints.GOOD, "NiceNice")


def test_only_an_answer_on_a_full_disk_still_says_why_later(done, monkeypatch):
    window, panel = done
    asked = panel.turned_out
    with monkeypatch.context() as full:
        full.setattr(past_prints, "answer", lambda *_: False)
        asked.buttons[past_prints.GOOD].click()
        run_until(lambda: asked.isVisible() and asked.said.isVisible() and not asked._on_the_way)
        for _ in range(2):
            read_again(window)
            assert asked.said.isVisible() and "could not be saved" in asked.said.text()
    asked.buttons[past_prints.GOOD].click()
    run_until(lambda: panel.kept_row.isVisible() and not asked._on_the_way)
    assert not asked.said.isVisible() and only().turned_out == past_prints.GOOD


@pytest.mark.parametrize("how", ["back on Print", "Print never told", "typing on Print"])
def test_an_older_note_is_never_written_over_a_newer_one(done, monkeypatch, how):
    window, panel = done
    asked, past = panel.turned_out, window.past
    with monkeypatch.context() as full:
        full.setattr(past_prints, "note", lambda *_: False)
        QTest.keyClicks(asked.line, "old words")
        asked.keep.click()
        run_until(lambda: asked.said.isVisible() and not asked._on_the_way)
    if how != "back on Print":              # its box keeps the old words, whatever happens
        monkeypatch.setattr(panel, "_follow", lambda listed: None)
        monkeypatch.setattr(panel, "_past_listed", lambda *_: None, raising=False)
        monkeypatch.setattr(asked, "ask", lambda *_, **__: None)
    go(window, places.PAST)
    if how != "back on Print":              # leaving Print tried again, now with room
        run_until(lambda: only().note == "old words")
        assert past_prints.note(only().key, "")
        window.past.recorder._notes[only().key] = ""
    past.open(only().key)
    run_until(lambda: not past.turned_out._on_the_way)
    past.turned_out.line.clear()
    QTest.keyClicks(past.turned_out.line, "newer words")
    past.turned_out.keep.click()
    run_until(lambda: only().note == "newer words")
    go(window, places.PRINT)
    if how == "back on Print":
        run_until(lambda: asked.line.text() == "newer words")
        assert not asked.said.isVisible()
    elif how == "typing on Print":
        asked.line.end(False)
        QTest.keyClicks(asked.line, " and more")
    go(window, places.PAST)
    recorder = past.recorder
    ready = threading.Event()
    recorder.do(ready.set)
    run_until(ready.is_set)
    assert only().note == ("newer words / old words and more" if how == "typing on Print" else "newer words")


def test_the_print_page_follows_past_prints(done):
    window, panel = done
    panel.turned_out.buttons[past_prints.GOOD].click()
    QTest.keyClicks(panel.turned_out.line, "Nice")
    panel.see_past.click()
    past = window.past
    run_until(lambda: past.turned_out.line.text() == "Nice")
    past.turned_out.buttons[past_prints.NOT_RIGHT].click()
    past.turned_out.line.clear()
    QTest.keyClicks(past.turned_out.line, "Lifted after all")
    go(window, places.PRINT)
    run_until(lambda: panel.turned_out.line.text() == "Lifted after all")
    assert panel.turned_out.turned_out == past_prints.NOT_RIGHT and panel.kept_row.isVisible()
    panel.see_past.click()
    past.delete.click(), past.yes.click()
    run_until(lambda: past.none.isVisible())
    go(window, places.PRINT)
    assert panel.ended.isVisible() and not panel.kept_row.isVisible() and not panel.turned_out.isVisible()


def test_a_very_long_list_holds_up_neither_the_window_nor_stop(ready, monkeypatch):  # noqa: F811
    """Whatever is pressed, also with a slow disk: the window goes on, and so does Stop."""
    start = dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc)
    for hour in range(2000):
        past_prints.add(file=f"part {hour}.gcode", printer="Pretend printer", taken=60, bed_height=133.3,
                        start=start + dt.timedelta(hours=hour), nozzle=190, bed=50, ended=P.FINISHED,
                        filament_mm=1500)
    real = past_prints.read
    monkeypatch.setattr(past_prints, "read", lambda: (time.sleep(1), real())[1])
    window, path = ready
    path.write_text(START + LONG + END)
    panel = begin(ready)
    at(panel, P.PRINTING)
    past, held = window.past, []

    def press(button):
        began = time.monotonic()
        button.click()
        for _ in range(4):                  # laying out and drawing come after the click
            QApplication.processEvents()
        held.append(time.monotonic() - began)
    press(window.places.buttons[places.PAST])
    run_until(lambda: len(past.rows) == 50 and past.rows[0].isVisible(), 30)
    for _ in range(12):
        press(past.older)
    assert past.which.text().startswith("601 to 650 of ")
    press(past.rows[0].open), press(past.back), press(past.newer)
    assert max(held) < 0.4, held
    assert panel.running and printer(window).nozzle.target > 0
    past.older.click()
    began = time.monotonic()
    window.stop.click()
    run_until(lambda: printer(window).nozzle.target == printer(window).bed.target == 0)
    assert time.monotonic() - began < 1
    assert ended(panel).kind == P.STOPPED


def test_never_asked_beside_the_red_message(done):
    window, panel = done
    window.worker.supervisor.danger = "The heaters may still be on."
    panel._show_cooling()
    assert not panel.turned_out.isVisible() and not panel.kept_row.isVisible()
    window.worker.supervisor.danger = None
    panel._show_cooling()
    assert panel.turned_out.isVisible()


def test_no_question_without_plastic_but_it_is_kept(ready):  # noqa: F811
    window, _ = ready
    go(window, places.PRINT)
    panel = begin(ready)
    at(panel, P.WARMING["bed"])
    panel.cancel.click(), panel.yes.click()
    assert ended(panel).kind == P.CANCELLED
    run_until(lambda: panel._kept)
    assert not panel.turned_out.isVisible() and not panel.kept_row.isVisible()
    assert only().ended == P.CANCELLED


def test_what_could_not_be_kept_says_so(ready, monkeypatch):  # noqa: F811
    monkeypatch.setattr(past_prints, "add", lambda **_: "")
    window, _ = ready
    go(window, places.PRINT)
    panel = begin(ready)
    ended(panel)
    run_until(lambda: panel._kept is not None)
    assert "could not be kept" in panel.kept.text() and panel.kept.isVisible()
    assert not panel.turned_out.isVisible() and not panel.see_past.isVisible()


def test_past_prints_works_during_a_print(ready):  # noqa: F811
    window, _ = ready
    panel = begin(ready)
    at(panel, P.PRINTING)
    go(window, places.PAST)
    assert window.strip.isVisible() and not window.strip.why.isVisible()
    run_until(lambda: window.past.rows and "Printing now" in window.past.rows[0].words.text())
    assert ended(panel).kind == P.FINISHED
    run_until(lambda: "Finished" in window.past.rows[0].words.text())


def test_closing_during_a_print_keeps_how_it_ended(ready):  # noqa: F811
    window, _ = ready
    panel = begin(ready)
    at(panel, P.PRINTING)
    window.close_without_asking()
    run_until(lambda: not window.isVisible(), 20)
    assert only().ended == past_prints.CLOSED
    assert printer(window).nozzle.target == printer(window).bed.target == 0


def test_a_print_that_failed_before_the_app_closed_stays_failed(ready, monkeypatch):  # noqa: F811
    """Also if the person closes the app while the app is still busy with the fault."""
    window, _ = ready
    panel = begin(ready)
    at(panel, P.PRINTING)
    boss, real = window.worker.supervisor, window.worker.supervisor._ask_off
    busy, closing = threading.Event(), threading.Event()

    def slowly():
        busy.set()
        closing.wait(20)
        return real()
    monkeypatch.setattr(boss, "_ask_off", slowly)
    threading.Thread(target=lambda: boss.stop("The nozzle is too hot."), daemon=True).start()
    run_until(busy.is_set)
    window.close_without_asking()
    assert window.worker.closing
    closing.set()
    run_until(lambda: not window.isVisible(), 20)
    assert only().ended == P.FAILED


def test_a_stuck_disk_holds_up_neither_the_print_nor_closing(ready, monkeypatch):  # noqa: F811
    let_go = threading.Event()
    for name in ("begin", "add", "read"):
        monkeypatch.setattr(past_prints, name, lambda *a, **k: let_go.wait(60) and None)
    window, _ = ready
    panel = begin(ready)
    try:
        assert ended(panel).kind == P.FINISHED
        window.close()
        run_until(lambda: window.safe_to_close, 20)
        began = time.monotonic()
        run_until(lambda: not window.isVisible(), 5)
        assert time.monotonic() - began < 3
    finally:
        let_go.set()


# ---- the list of places ----------------------------------------------------------------
def test_the_smallest_window_has_room_for_every_place(window, monkeypatch):
    window.resize(1, 1)
    QApplication.processEvents()
    height = window.height()
    window.places.buttons[places.SET_UP].hide()         # as when Set up is done
    window.resize(1, 1)
    QApplication.processEvents()
    assert window.height() == height                    # it never grows when one comes back
    window.places.buttons[places.SET_UP].show()
    window._halt("The printer is stopped.")
    window.notice.say("The heaters are now off, and the printer is disconnected.")
    window.strip.say("Printing, at least 35 min left", "The bed is in use.", "Back to the print", places.PRINT)
    window.practice.show()
    window.resize(1, 1)
    for _ in range(4):
        QApplication.processEvents()
    middle = window.centralWidget().rect()
    seen = [where(window, each) for each in (window.stop, *window.places.buttons.values())]
    assert all(middle.contains(each) for each in seen)
    assert not any(one.intersects(other) for at, one in enumerate(seen) for other in seen[at + 1:])


def test_everything_can_be_reached_after_a_print_in_the_smallest_window(done):
    window, panel = done
    window.resize(1, 1)
    in_reach(window, *panel.turned_out.buttons.values(), panel.turned_out.keep, panel.another)


@pytest.mark.parametrize("cause", ["cable", "restart", "too hot", "STOP", "guard"])
def test_why_it_ended_in_the_words_of_the_print_page(ready, cause):  # noqa: F811
    window, _ = ready
    go(window, places.PRINT)
    panel = begin(ready)
    at(panel, P.PRINTING)
    port = window.connection.port
    if cause == "cable":
        port.unplug()
    elif cause == "STOP":
        window.stop.click()
    elif cause == "guard":
        window.worker.supervisor._guard.kill()
    else:
        with port.lock:
            printer(window).reset() if cause == "restart" else setattr(printer(window).nozzle, "stuck_on", True)
    run_until(lambda: not panel.running and panel._kept, 60)
    if cause == "cable":                    # until then the danger page covers everything
        port.plug_in()
        run_until(lambda: not window.danger.isVisible(), 40)
    said = panel.ended_detail.text().replace("\u200b", "")
    heading, listed = (("The print was stopped", "Stopped") if cause == "STOP" else
                       ("The print has failed", "Failed"))
    assert panel.ended.text() == heading
    window._open_past(panel._kept)
    past = window.past
    run_until(window.halted.isVisible)
    assert window.halted.label.text().startswith(f"{heading}. The Print page says what happened.")
    run_until(lambda: f". {listed}. " in past.how.text())
    run_until(lambda: past.why.isVisible() and past.why.text())
    why = past.why.text().replace("\u200b", "")
    assert why and "\n" not in why
    if cause == "guard":                    # the Print page also says what to do about it
        assert why == "The app's crash guard had stopped, so the app stopped the print."
    assert said.startswith(why) and said[len(why)] in " \n"
    if cause == "too hot":
        with port.lock:
            printer(window).nozzle.stuck_on = False
    again = PastPanel(None)                 # as after closing the app and opening it
    try:
        run_until(lambda: again._listed is not None)
        again.open(only().key)
        assert again.why.text().replace("\u200b", "") == why
    finally:
        again.recorder.finish(5)


def test_how_far_it_got_is_kept_while_it_prints(ready):  # noqa: F811
    window, path = ready
    path.write_text(START + LONG + END)
    panel = begin(ready)
    run_until(lambda: (kept := unfinished.read(True)) and kept.line > 20, 30)
    assert panel.running and unfinished.read(True).ended == unfinished.NOT_KNOWN
    window.stop.click()
    assert ended(panel).kind == P.STOPPED
    run_until(lambda: panel._kept)
    kept = unfinished.read(True)
    assert (kept.ended, kept.bed, kept.line) == (P.STOPPED, P.NOT_LOWERED, panel._ending.line)
