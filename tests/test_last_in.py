"""Which plastic was last in the nozzle (B96): the app asks about ABS also after it was closed, and
the Stop test leaves no plastic chosen."""
import errno
import os
import threading
import time
from types import SimpleNamespace

import pytest
from app_helpers import carry_on, carry_on_shown, choose_pla, go, printer, run_until, where
from PySide6.QtWidgets import QApplication, QLabel, QScrollArea
from test_bed_height import PRINTER
from test_filament_abs import a_moment, choose, hot, sent
from test_own_settings import SECOND
from test_printjob import BODY, END, START
from test_setup import (begin, cold_stop, fast, hot_stop, practise, press, stop_test, to_heat,  # noqa: F401
                        wait_page)

from vector3 import filament_left, last_in, places, ports
from vector3 import link as L
from vector3.last_in import LastIn
from vector3.panels import filament

REAL, PRETEND = PRINTER.port, "/dev/ttys999"        # only names here: nothing opens them


# ---- what is kept ------------------------------------------------------------------------------
def after_closing(kept):
    kept.finish()
    return LastIn()


def test_abs_is_still_known_after_closing():
    ports.remember(PRINTER)
    kept = LastIn()
    assert kept.read(REAL) == ""
    kept.going_in("ABS", REAL)
    assert kept.read(REAL) == "ABS"
    assert after_closing(kept).read(REAL) == "ABS"


@pytest.mark.parametrize("looked", [True, False])
def test_pla_never_goes_over_abs_by_itself(looked):
    ports.remember(PRINTER)
    kept = LastIn()
    kept.going_in("ABS", REAL)
    kept.going_in("PLA", REAL)
    assert kept.read(REAL) == "ABS"
    kept = after_closing(kept)
    if looked:
        kept.read(REAL)
    kept.going_in("PLA", REAL)
    kept.finish()
    assert kept.read(REAL) == "ABS" and LastIn().read(REAL) == "ABS"


def test_only_the_person_says_that_it_is_out():
    ports.remember(PRINTER)
    kept = LastIn()
    for _ in range(20):                                 # and in this order, however quickly
        kept.going_in("ABS", REAL)
        kept.came_clean("PLA", REAL)
        kept.going_in("PLA", REAL)
    assert after_closing(kept).read(REAL) == "PLA"
    kept.going_in("ABS", REAL)
    assert after_closing(kept).read(REAL) == "ABS"


def test_the_answer_for_a_new_printer_is_kept():
    ports.remember(PRINTER)
    kept = LastIn()
    kept.came_clean("PLA", REAL)
    assert after_closing(kept).read(REAL) == "PLA"
    assert LastIn().read(PRETEND) == ""                 # an answer about one is not about the other


@pytest.mark.parametrize("folder", [False, True])
def test_abs_that_cannot_be_saved_leaves_no_older_pla(monkeypatch, folder):
    """Else the next time the app would be sure of what is no longer so."""
    ports.remember(PRINTER)
    kept = LastIn()
    kept.going_in("PLA", REAL)
    kept = after_closing(kept)
    assert kept.read(REAL) == "PLA"

    def full(*_):
        raise OSError(errno.ENOSPC, "No space left on device")
    if folder:                                          # nothing can be made or taken away in it
        last_in.FOLDER.chmod(0o500)
    else:
        monkeypatch.setattr(os, "fsync", full)
    try:
        kept.going_in("ABS", REAL)
        assert kept.read(REAL) == "ABS"
        assert after_closing(kept).read(REAL) == ""
    finally:
        last_in.FOLDER.chmod(0o700)


def test_each_printer_has_its_own_and_practice_too():
    ports.remember(PRINTER)
    kept = LastIn()
    kept.going_in("ABS", REAL)
    assert kept.read(PRETEND) == ""
    kept.going_in("PLA", PRETEND)
    assert kept.read(None) == kept.read(REAL) == "ABS"          # no port yet: the chosen printer
    ports.remember(SECOND)
    assert kept.read(None) == kept.read(SECOND.port) == ""
    kept.going_in("PLA", SECOND.port)
    kept = after_closing(kept)
    assert (kept.read(PRETEND), kept.read(SECOND.port)) == ("PLA", "PLA")
    ports.remember(PRINTER)
    assert kept.read(REAL) == "ABS"


def test_without_a_printer_nothing_is_kept():
    kept = LastIn()
    kept.going_in("ABS", REAL)
    kept.came_clean("PLA", REAL)
    assert after_closing(kept).read(REAL) == "" and not last_in.FOLDER.exists()


@pytest.mark.parametrize("data", [b"", b"plas", bytes(300), b"\xff\xfe", b'plastic = "wood"', b"plastic = 7",
                                  b'plastic = ["ABS"]', b'other = "ABS"'])
def test_a_damaged_file_is_not_known(data):
    ports.remember(PRINTER)
    kept = LastIn()
    kept.going_in("ABS", REAL)
    kept.finish()
    file, = last_in.FOLDER.iterdir()
    file.write_bytes(data)
    kept = LastIn()
    assert kept.read(REAL) == ""
    kept.going_in("ABS", REAL)
    assert after_closing(kept).read(REAL) == "ABS"


def test_a_full_disk_is_told_once_and_it_is_known_until_the_app_closes(monkeypatch):
    ports.remember(PRINTER)
    said = []
    kept = LastIn(on_trouble=said.append)

    def full(*_):
        raise OSError(errno.ENOSPC, "No space left on device")
    with monkeypatch.context() as patched:
        patched.setattr(os, "fsync", full)
        for _ in range(3):
            kept.going_in("ABS", REAL)
            kept.finish()
        assert said == ["The app could not save that ABS is in the printer. If you close the app, choose ABS "
                        "first the next time."]
        assert kept.read(REAL) == "ABS" and LastIn().read(REAL) == ""
    kept.going_in("ABS", REAL)                          # there is room again
    assert after_closing(kept).read(REAL) == "ABS"


def test_a_stuck_disk_holds_nothing_up(monkeypatch):
    ports.remember(PRINTER)
    go_on, kept = threading.Event(), LastIn()
    monkeypatch.setattr(os, "fsync", lambda _: go_on.wait(20))
    began = time.monotonic()
    kept.going_in("ABS", REAL)
    assert kept.read(REAL) == "ABS"
    kept.came_clean("PLA", REAL)
    assert kept.read(REAL) == "PLA" and time.monotonic() - began < 0.5
    go_on.set()
    assert after_closing(kept).read(REAL) == "PLA"


def slowly(monkeypatch, let_go):
    """The disk takes until let_go."""
    real = last_in.write
    monkeypatch.setattr(last_in, "write", lambda *args: let_go.wait(20) and real(*args))


def test_only_abs_waits_for_the_disk_and_not_for_long(monkeypatch):
    ports.remember(PRINTER)
    let_go, kept = threading.Event(), LastIn()
    slowly(monkeypatch, let_go)

    def took(*args):
        began = time.monotonic()
        kept.going_in(*args)
        return time.monotonic() - began
    try:
        assert took("PLA", REAL, 5) < 0.2 and took("ABS", REAL) < 0.2
        assert 0.3 <= took("ABS", REAL, 0.3) < 1            # stuck: it goes on
        threading.Timer(0.2, let_go.set).start()
        assert took("ABS", REAL, 5) < 2 and LastIn().read(REAL) == "ABS"
        assert took("ABS", REAL, 5) < 0.05                  # it is there already
    finally:
        let_go.set()


# ---- in the window -------------------------------------------------------------------------------
@pytest.fixture
def app(tmp_path):
    """Opens the app, as often as the test calls it. The one before is closed first."""
    from vector3.fake_printer import FakePort
    from vector3.ports import Found
    from vector3.window import MainWindow
    from vector3.worker import PrinterWorker
    QApplication.instance() or QApplication([])
    opened = []

    def close():
        window = opened.pop()
        window.safe_to_close = True
        window.close()
        window.worker.finish()

    def start():
        if opened:
            close()
        worker = PrinterWorker(poll=0.05, guard_args=["--quiet"], log_dir=tmp_path, start_timeout=3, quiet=0.1)
        window = MainWindow(worker, make_port=lambda: FakePort(speed=50), look=Found, close_wait=6)
        opened.append(window)
        window.show()
        window.connection.button.click()
        run_until(lambda: worker.link.state == L.READY and window.temperatures.bed.value.text() == "21 °C")
        go(window, places.FILAMENT)
        run_until(lambda: window.material.buttons["PLA"].isEnabled() and not window.connection._doing)
        return window
    yield start
    if opened:
        close()


def push_once(window):
    """Until the pretend printer has carried it out."""
    panel = hot(window, loading=True)
    panel.feed.click()
    run_until(lambda: panel.step == panel.ASK)


def pushes(window):
    return sum(line.startswith("G1 E5") for line in sent(window))


def test_abs_is_on_the_disk_before_the_first_push(app, monkeypatch):
    """Also if the app is killed just then (Shemp)."""
    before = LastIn()
    before.going_in("PLA", PRETEND)
    before.finish()
    window, on_disk, real = app(), [], L.PrinterLink.ask
    assert window.worker.last_plastic == "PLA"

    def ask(link, command, *args, **more):
        if command.startswith("G1 E5"):
            on_disk.append(LastIn().read(window.worker.supervisor.port))
        return real(link, command, *args, **more)
    monkeypatch.setattr(L.PrinterLink, "ask", ask)
    write = last_in.write
    monkeypatch.setattr(last_in, "write", lambda *args: (time.sleep(0.2), write(*args)))
    choose(window, "ABS")
    push_once(window)
    assert on_disk == ["ABS"]


@pytest.mark.parametrize("end", ["nothing", "leave", "stop"])
def test_a_stuck_disk_holds_up_the_push_for_a_moment_and_stop_not_at_all(app, monkeypatch, end):
    window, let_go = app(), threading.Event()
    choose(window, "ABS")
    panel = hot(window, loading=True)
    slowly(monkeypatch, let_go)
    if end != "nothing":
        monkeypatch.setattr(filament, "DISK_SECONDS", 3)
    before = pushes(window)
    try:
        panel.feed.click()
        run_until(lambda: window.worker.last_plastic == "ABS")          # now it waits
        if end == "nothing":
            run_until(lambda: panel.step == panel.ASK)
            assert pushes(window) == before + 1
            return
        began = time.monotonic()
        (window.stop if end == "stop" else panel.leave).click()
        if end == "stop":
            run_until(lambda: printer(window).nozzle.target == 0)
            assert time.monotonic() - began < 1.5
        run_until(lambda: panel.step not in panel.HOT and printer(window).nozzle.target == 0)
        a_moment(3)
        assert pushes(window) == before
    finally:
        let_go.set()


def material(window):
    chosen = window.worker.link.gate.material
    return chosen.name if chosen else ""


def seen(panel, words):
    (label,) = [each for each in panel.findChildren(QLabel) if each.text() == words]
    assert label.isVisible()
    return label


@pytest.mark.parametrize("answer", ["stay", "clean"])
def test_abs_was_loaded_and_the_app_is_opened_again(app, answer):
    window = app()
    choose(window, "ABS")
    push_once(window)
    window.filament.good.click()
    run_until(lambda: window.filament.step == window.filament.ENDED)

    window = app()
    panel = window.material
    assert material(window) == "" and not any(each.isChecked() for each in panel.buttons.values())
    warning, label = panel.abs_was_last, seen(panel, "If you are not sure, look at the label on the spool.")
    assert warning.isVisible() and warning.property("role") == "strong" and not panel.was_it_last.isVisible()
    assert warning.text() == "ABS was in the printer last. Choose ABS first, even if you want to load PLA."
    assert warning.geometry().bottom() < label.geometry().top()
    panel.buttons["PLA"].click()
    assert panel.question.isVisible() and panel.stay.text() == "No: choose ABS"
    assert "If it is not out yet, choose ABS: unload the ABS" in panel.is_it_out.text()
    a_moment(0.3)
    assert material(window) == "" and not panel.buttons["PLA"].isChecked()
    getattr(panel, answer).click()
    name = "ABS" if answer == "stay" else "PLA"
    run_until(lambda: material(window) == name)

    window = app()
    panel = window.material
    shown, other = (panel.abs_was_last, panel.was_it_last)[::1 if name == "ABS" else -1]
    assert shown.isVisible() and other.isHidden() and shown.text().startswith(f"{name} was in the printer last.")
    window.material.buttons["PLA"].click()
    assert window.material.question.isVisible() == (answer == "stay")


def test_leaving_the_question_chooses_nothing(app):
    window = app()
    window.worker.plastic_goes_in("ABS")
    window.material.buttons["PLA"].click()
    go(window, places.HELP)
    go(window, places.FILAMENT)
    assert window.material.choice.isVisible() and material(window) == "" and window.worker.last_plastic == "ABS"


@pytest.mark.parametrize("ending", ["stop", "cable", "leave"])
def test_a_push_that_was_broken_off_counts(app, ending):
    window = app()
    choose(window, "ABS")
    panel = hot(window, loading=True)
    window.connection.port.speed = 1
    panel.feed.click()
    run_until(lambda: any(each.startswith("G1 E5") for each in printer(window).executed)
              or window.worker.last_plastic == "ABS")
    {"stop": window.stop.click, "cable": window.connection.port.unplug, "leave": panel.leave.click}[ending]()
    window.connection.port.speed = 50
    if ending == "cable":
        a_moment(0.3)
        window.connection.port.plug_in()
        run_until(lambda: not window.danger.isVisible(), 30)
    assert app().worker.last_plastic == "ABS"


def test_the_owners_try_to_225_counts_as_nothing(app, monkeypatch):
    """B90-try-225-steps.md, each button, on a printer that knows nothing yet."""
    for each in ("PLA", "ABS"):
        filament_left.new_spool(each, 100)
    monkeypatch.setattr(filament, "ports", SimpleNamespace(is_real=lambda _: True))
    used = []
    window = app()
    window.filament.used.connect(lambda *what: used.append(what))
    panel = window.filament
    choose(window, "PLA")                               # 1
    hot(window, loading=False)                          # 2: the PLA comes out
    panel.feed.click()
    run_until(lambda: panel.step == panel.ASK and panel.settled)
    panel.good.click()
    run_until(lambda: panel.step == panel.ENDED)
    panel.back.click()
    with window.connection.port.lock:                   # 3
        printer(window).nozzle.temp = 40
    run_until(lambda: panel._nozzle is not None and panel._nozzle < 50)
    before = len(printer(window).executed)
    choose(window, "ABS")                               # 4
    hot(window, loading=False)                          # 5 to 7
    panel.leave.click()                                 # 8
    run_until(lambda: panel.step == panel.ENDED)
    panel.back.click()
    window.material.buttons["PLA"].click()              # 10
    assert window.material.question.isVisible() and window.material.stay.text() == "No: stay on ABS"
    window.material.clean.click()
    run_until(lambda: material(window) == "PLA")
    assert not any(each.startswith("G1") for each in sent(window, before))
    window = app()
    assert not used and [filament_left.read(each).grams for each in ("PLA", "ABS")] == [100, 100]
    # Nothing says that ABS was last, as no filament went in.
    assert window.worker.last_plastic == "PLA"
    assert window.material.was_it_last.isVisible() and window.material.abs_was_last.isHidden()
    window.material.buttons["PLA"].click()
    assert not window.material.question.isVisible()


def test_unloading_abs_changes_nothing(app):
    window = app()
    choose(window, "ABS")
    panel = hot(window, loading=False)
    panel.feed.click()
    run_until(lambda: panel.step == panel.ASK)
    assert window.worker.last_plastic == ""


@pytest.mark.parametrize("plastic", ["PLA", "ABS"])
def test_a_print_counts_from_its_start(app, plastic, tmp_path):
    window = app()
    choose(window, plastic)
    file = tmp_path / "part.gcode"
    file.write_text((START + BODY + END).replace("S190", "S225" if plastic == "ABS" else "S190"))
    go(window, places.PRINT)
    panel = window.printing
    panel.load(str(file))
    run_until(lambda: panel._job is not None and not panel._doing)
    before = "PLA" if plastic == "PLA" else ""          # what the person said
    assert window.worker.last_plastic == before         # looking at a file is no print
    panel.accept.click()
    panel.clear_bed.click()
    assert panel.print.isEnabled(), panel.why_not.text() + panel.findings.text()
    panel.print.click()
    assert window.worker.last_plastic == plastic
    window.stop.click()
    run_until(lambda: not panel.running, 30)
    assert app().worker.last_plastic == plastic


def test_pla_chosen_for_another_printer_does_not_count_here(app):
    """Such as chosen with nothing connected, or in practice, for the real one with ABS in it."""
    window = app()
    window.worker.plastic_goes_in("ABS")
    window.worker.disconnect_printer()
    run_until(lambda: window.worker.link.state == L.DISCONNECTED and not window.worker.doing)
    choose_pla(window)
    run_until(lambda: material(window) == "PLA")        # no printer is chosen, so nothing is known
    window.connection.button.click()
    run_until(lambda: window.worker.link.state == L.READY)
    assert material(window) == "" and window.material.standing == "Not chosen"
    window.worker.disconnect_printer()
    run_until(lambda: window.worker.link.state == L.DISCONNECTED and not window.worker.doing)
    window.worker.choose_material("ABS")                # this one is no danger, and stays
    window.connection.button.click()
    run_until(lambda: window.worker.link.state == L.READY)
    assert material(window) == "ABS"


# ---- the Stop test gives back the plastic it chose -------------------------------------------------
def nothing_chosen(window):
    run_until(lambda: material(window) == "", 30)
    assert printer(window).nozzle.target == printer(window).bed.target == 0
    run_until(lambda: window.material.standing == "Not chosen"
              and not any(each.isChecked() for each in window.material.buttons.values()))


def end_it(window, way):
    if way == "leave":
        window.setup.leave.click()
    elif way == "stop":
        window.stop.click()
    elif way == "cable":
        window.connection.port.unplug()
        run_until(lambda: window.setup.test is None, 60)
        window.connection.port.plug_in()
    elif way == "restart":
        with window.connection.port.lock:
            printer(window).reset()
    elif way == "disconnect":
        window.worker.disconnect_printer()


@pytest.mark.parametrize("kept", ["", "ABS"])
def test_after_a_whole_stop_test_nothing_is_chosen(fast, kept):  # noqa: F811
    practise(fast)
    if kept:
        fast.worker.plastic_goes_in(kept)
    stop_test(fast)
    assert "has passed" in fast.setup.note.text()
    nothing_chosen(fast)
    assert fast.worker.last_plastic == kept             # the test puts no plastic in
    done = fast.worker.ask("M104 S190")                 # and nothing heats until there is a choice
    run_until(done.done)
    assert "Choose a material" in str(done.exception())


@pytest.mark.parametrize("way", ["leave", "stop", "cable", "restart"])
@pytest.mark.parametrize("page", ["heat", "silent"])
def test_however_it_ends_while_it_is_hot(fast, page, way):  # noqa: F811
    practise(fast)
    to_heat(fast)
    if page == "silent":
        hot_stop(fast)
        press(fast)
        wait_page(fast, "silent")
    else:
        press(fast)
    run_until(lambda: printer(fast).nozzle.target > 0)
    assert material(fast) == "PLA"
    seen = []
    fast.worker.material_changed.connect(lambda name: seen.append((name, fast.worker.link.gate.state.heating)))
    end_it(fast, way)
    run_until(lambda: fast.setup.test is None, 60)
    nothing_chosen(fast)
    assert ("", True) not in seen                       # only once the heat was off


@pytest.mark.parametrize("way", ["leave", "stop", "cable", "restart", "disconnect"])
def test_however_it_ends_between_the_hot_parts(fast, way):  # noqa: F811
    practise(fast)
    to_heat(fast)
    hot_stop(fast)
    nothing_chosen(fast)                                # the person may go to another page now
    end_it(fast, way)
    run_until(lambda: fast.setup.test is None, 60)
    nothing_chosen(fast)


@pytest.mark.parametrize("name", ["PLA", "ABS"])
def test_what_the_person_chose_before_stays(fast, name):  # noqa: F811
    practise(fast)
    done = fast.worker.choose_material(name)
    run_until(done.done)
    stop_test(fast)
    a_moment(0.5)
    assert material(fast) == name


def test_what_the_person_chose_during_it_stays(fast):  # noqa: F811
    practise(fast)
    to_heat(fast)
    hot_stop(fast)
    done = fast.worker.choose_material("PLA")
    run_until(done.done)
    fast.setup.leave.click()
    carry_on(fast)
    a_moment(0.5)
    assert fast.setup.test is None and material(fast) == "PLA"


def test_what_could_not_be_saved_stays_until_the_person_closes_it(app, monkeypatch):
    def full(*_):
        raise OSError(errno.ENOSPC, "No space left on device")
    window = app()
    window.resize(1, 1)
    monkeypatch.setattr(last_in, "write", full)
    choose(window, "ABS")
    push_once(window)
    run_until(window.not_saved.isVisible)
    words = window.not_saved.label.text()
    assert words.startswith("The app could not save that ABS is in the printer.")
    window.worker.problem.emit("Something else.")
    window.stop.click()                                 # takes every other message away
    run_until(lambda: window.worker.link.gate.stopped and not window.worker.supervisor.danger
              and window.halted.isVisible(), 30)
    go(window, places.BED)
    assert window.not_saved.isVisible() and window.not_saved.label.text() == words
    window._still_on = "Something."
    window._show_danger()                               # only this page, and then as before
    assert not window.not_saved.isVisible()
    window._danger_over()
    assert window.not_saved.isVisible()
    window.not_saved.button.click()
    assert not window.not_saved.isVisible()
    a_moment(0.3)
    assert not window.not_saved.isVisible()


def test_the_warning_about_abs_is_whole_in_the_smallest_window(app):
    window = app()
    choose(window, "ABS")
    push_once(window)
    window = app()
    window.resize(1, 1)
    a_moment(0.2)
    panel = window.material
    for label in (panel.abs_was_last, seen(panel, "If you are not sure, look at the label on the spool.")):
        assert label.height() >= label.heightForWidth(label.width()) and label.width() <= panel.width()
        around = panel.parentWidget()
        while not isinstance(around, QScrollArea):
            around = around.parentWidget()
        spot = label.mapTo(around.viewport(), label.rect().bottomRight())
        assert around.viewport().rect().contains(spot)
    if folder := os.environ.get("PICTURES"):
        window.grab().save(f"{folder}/abs_last_small.png")


# ---- not known: PLA asks (Shemp's four ways) -----------------------------------------------------------
MAYBE = "Could there be ABS in the nozzle?"
NOW_CLEAN = ("Load your PLA with ABS chosen, and push it through until it runs clean. "
             "Then choose PLA.")


def asked(window):
    window.material.buttons["PLA"].click()
    a_moment(0.2)
    panel = window.material
    return panel.asking.text() if panel.question.isVisible() else ""


@pytest.mark.parametrize("data", [b"", b"plas", bytes(300), b'plastic = "wood"', "missing", "unreadable", "folder"])
def test_what_cannot_be_read_is_asked_and_only_once(app, data):
    app().worker.plastic_goes_in("ABS")
    window, file = app(), last_in.PRACTICE              # the first one has closed, so it is saved
    assert "ABS" in file.read_text()
    if data == "unreadable":
        file.chmod(0)
    else:
        file.unlink()
        if data == "folder":
            file.mkdir()
        elif data != "missing":
            file.write_bytes(data)
    try:
        window = app()
        assert asked(window) == MAYBE and material(window) == ""
        window.material.clean.click()
        run_until(lambda: material(window) == "PLA")
        window = app()
        # What could not be saved is asked again, and never said to be known.
        assert asked(window) == (MAYBE if data in ("folder", "unreadable") else "")
    finally:
        file.chmod(0o700)


def test_the_question_for_a_new_printer(app):
    window = app()
    window.resize(1, 1)
    panel = window.material
    assert panel.was_it_last.isHidden() and panel.abs_was_last.isHidden()
    assert asked(window) == MAYBE and material(window) == "" and not panel.buttons["PLA"].isChecked()
    assert (panel.stay.text(), panel.clean.text()) == ("Yes, or not sure: choose ABS", "No: choose PLA")
    assert window.focusWidget() is panel.asking
    assert not any(each.property("role") == "main" for each in (panel.stay, panel.clean))
    for each in (panel.asking, panel.is_it_out, panel.stay, panel.clean):
        assert where(window, window._scroll).contains(where(window, each)), each.text()
    if folder := os.environ.get("PICTURES"):
        window.grab().save(f"{folder}/maybe_small.png")

    panel.stay.click()                                  # not sure
    run_until(lambda: material(window) == "ABS" and window.filament.words.text() == NOW_CLEAN)
    a_moment(0.2)
    for each in (window.filament.words, window.filament.load):
        assert where(window, window._scroll).contains(where(window, each)), each.text()
    if folder := os.environ.get("PICTURES"):
        window.grab().save(f"{folder}/not_sure_small.png")
    push_once(window)
    window.filament.good.click()
    run_until(lambda: window.filament.step == window.filament.ENDED)
    window.filament.back.click()
    assert window.worker.last_plastic == "ABS" and window.filament.words.text() != NOW_CLEAN
    assert asked(window) == "Is the ABS out of the nozzle?"
    panel.clean.click()
    run_until(lambda: material(window) == "PLA")
    assert asked(app()) == ""


def test_choosing_pla_again_takes_the_line_away(app):
    window = app()
    asked(window)
    window.material.stay.click()
    run_until(lambda: material(window) == "ABS" and window.filament.words.text() == NOW_CLEAN)
    assert asked(window) == "Is the ABS out of the nozzle?"
    window.material.clean.click()
    run_until(lambda: material(window) == "PLA")
    window.material.buttons["ABS"].click()              # this time by choice
    run_until(lambda: material(window) == "ABS" and window.filament.load.isEnabled())
    assert window.filament.words.text().startswith("The app heats the nozzle")


@pytest.mark.parametrize("known", [True, False])
@pytest.mark.parametrize("answer", ["stay", "clean"])
def test_a_question_in_practice_is_never_answered_for_the_real_printer(app, known, answer):
    ports.remember(PRINTER)
    window = app()
    if known:
        window.worker.plastic_goes_in("ABS")
    window.worker.last_in.going_in("ABS", REAL)
    window.worker.last_in.finish()
    assert asked(window)
    window.worker.disconnect_printer()
    run_until(lambda: window.worker.link.state == L.DISCONNECTED and not window.worker.doing)
    run_until(lambda: not window.material.question.isVisible())
    getattr(window.material, answer).click()            # a click that was already on its way
    a_moment(0.3)
    window.worker.last_in.finish()
    assert material(window) == "" and LastIn().read(REAL) == "ABS"
    assert LastIn().read(PRETEND) == ("ABS" if known else "")


@pytest.mark.parametrize("last", ["ABS", ""])
def test_between_the_hot_parts_nothing_heats_for_pla(fast, last):  # noqa: F811
    practise(fast)
    if last:
        fast.worker.plastic_goes_in(last)
    to_heat(fast)
    hot_stop(fast)
    nothing_chosen(fast)
    go(fast, places.FILAMENT)
    a_moment(0.2)
    assert fast.filament.words.text() == 'The Stop test is not over yet. Press "Back to the Stop test" first.'
    assert fast.strip.button.text() == "Back to the Stop test" and fast.strip.button.isVisible()
    if carry_on_shown(fast):                            # else it stays stopped until they are back
        carry_on(fast)
        run_until(lambda: fast.filament.words.text() == "Choose the plastic first.")
    assert fast.setup.test is not None and not fast.filament.load.isEnabled()
    before = len(printer(fast).executed)
    assert asked(fast) == ("Is the ABS out of the nozzle?" if last else MAYBE)
    assert material(fast) == "" and not sent(fast, before)


def test_the_plastic_lent_for_the_next_part_stays_until_it_is_over(fast):  # noqa: F811
    """Asked back while the heat was still on, and lent again before that was done."""
    worker = fast.worker
    practise(fast)

    def lend():
        worker.submit(lambda _: worker.lend_material("PLA"), "Changing material").result(5)
    lend()
    worker.ask("M104 S100").result(5)
    worker.take_back_material()
    assert material(fast) == "PLA"
    lend()
    worker.ask("M104 S0").result(5)
    run_until(lambda: not worker.supervisor._maybe_hot, 30)
    a_moment(0.3)
    assert material(fast) == "PLA"
    worker.take_back_material()
    nothing_chosen(fast)


# ---- what a loading uses comes off the estimate ------------------------------------------------------
@pytest.mark.parametrize("plastic", ["PLA", "ABS"])
@pytest.mark.parametrize("ending", ["good", "stop in a push", "closing"])
def test_a_loading_takes_off_what_was_pushed_in(app, monkeypatch, plastic, ending):
    for each in ("PLA", "ABS"):
        filament_left.new_spool(each, 100)
    monkeypatch.setattr(filament, "ports", SimpleNamespace(is_real=lambda _: True))
    window = app()
    choose(window, plastic)
    panel = hot(window, loading=True)
    for _ in range(3):
        run_until(lambda: panel.feed.isEnabled() and panel.settled)
        panel.feed.click()
        run_until(lambda: panel.step == panel.ASK)
    if ending == "good":
        panel.good.click()
    elif ending == "stop in a push":
        run_until(lambda: panel.feed.isEnabled() and panel.settled)
        window.connection.port.speed = 1
        panel.feed.click()
        run_until(lambda: panel.run.pushed == 20)
        window.stop.click()
        window.connection.port.speed = 50
    if ending == "closing":
        window.close()                                  # as a person does: the heat goes off first
        run_until(lambda: not window.isVisible(), 30)
    else:
        run_until(lambda: panel.step == panel.ENDED, 30)
        run_until(lambda: filament_left.read(plastic).grams < 100)
    app()                                               # closes it, and opens it again
    mm = 20 if ending == "stop in a push" else 15
    assert filament_left.read(plastic).grams == pytest.approx(100 - filament_left.grams(mm, plastic), abs=1e-6)
    assert filament_left.read("ABS" if plastic == "PLA" else "PLA").grams == 100


def test_practice_loading_and_unloading_take_nothing_off(app, monkeypatch):
    filament_left.new_spool("PLA", 100)
    window = app()
    used = []
    window.filament.used.connect(lambda *what: used.append(what))
    choose(window, "PLA")
    push_once(window)
    window.filament.good.click()
    run_until(lambda: window.filament.step == window.filament.ENDED)
    window.filament.back.click()
    monkeypatch.setattr(filament, "ports", SimpleNamespace(is_real=lambda _: True))
    with window.connection.port.lock:
        printer(window).nozzle.temp = 40
    run_until(lambda: window.filament._nozzle is not None and window.filament._nozzle < 50)
    panel = hot(window, loading=False)
    panel.feed.click()
    run_until(lambda: panel.step == panel.ASK)
    panel.leave.click()
    app()
    assert not used and filament_left.read("PLA").grams == 100
