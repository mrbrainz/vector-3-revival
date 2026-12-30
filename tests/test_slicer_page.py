"""The page that sets up PrusaSlicer. Every folder is a temporary one, and PrusaSlicer is never run."""
import os
import shutil
import stat
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from app_helpers import go, run_until, where
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton

from vector3 import app, bed_height, chosen, places, ports, proof
from vector3 import slicer_presets as presets
from vector3.panels import slicer as S
from vector3.ports import Device

USUAL = 134.1
PRINTER = Device("/dev/cu.usbmodem1", "A1", 1, 2, "Test printer")


@pytest.fixture(autouse=True)
def is_open(monkeypatch):
    """The PrusaSlicer of whoever runs the tests may well be open."""
    now = [False]
    monkeypatch.setattr(presets, "is_open", lambda: now[0])
    return now


@pytest.fixture
def folder():
    folder = S.slicer_folder()
    assert folder.parent == chosen.SETTINGS and "vector3-test-settings-" in str(folder)
    (folder / "printer").mkdir(parents=True)
    (folder / "PrusaSlicer.ini").write_text("version = 2.9.8\n")
    (folder / "printer" / "Mine.ini").write_text("mine")
    return folder


@pytest.fixture
def measured(window, folder):
    ports.remember(PRINTER)
    bed_height.save(133.56, USUAL)
    window.worker.limits.z_bottom = 133.56
    return window


def shown(window, page=None):
    """The page, once it has looked."""
    go(window, places.PRINTER)
    return waited(window.slicer, page)


def waited(panel, page=None):
    run_until(lambda: panel._doing is None and panel.found.page != S.LOOKING
              and (page is None or panel.found.page == page))
    return panel


def files(folder):
    return {str(each.relative_to(folder)): each.read_bytes() for each in folder.rglob("*") if each.is_file()}


def old_copy(folder, name="vector3_prusaslicer"):
    (folder / "printer" / f"{name}.ini").write_text("old")


# ---- whose folder ---------------------------------------------------------------------
def test_only_the_app_with_the_persons_own_settings_finds_the_real_one(monkeypatch, tmp_path):
    real = Path.home() / "Library" / "Application Support" / "PrusaSlicer"
    assert S.slicer_folder() != real and S.slicer_folder().is_relative_to(chosen.SETTINGS)
    monkeypatch.setattr(S.Path, "home", lambda: tmp_path)
    support = tmp_path / "Library" / "Application Support"
    for settings, wanted in ((support / "Vector 3", support / "PrusaSlicer"),
                             (tmp_path / "trial", tmp_path / "trial" / "PrusaSlicer")):
        monkeypatch.setattr(chosen, "SETTINGS", settings)
        assert S.slicer_folder() == wanted


def test_a_trial_never_finds_it(tmp_path):
    said = subprocess.run([sys.executable, "-c", "from vector3.panels.slicer import slicer_folder; print(slicer_folder())"],
                          env={"VECTOR3_SETTINGS": str(tmp_path), "HOME": str(Path.home()), "QT_QPA_PLATFORM": "offscreen"},
                          cwd=Path(__file__).parents[1], capture_output=True, text=True, check=True).stdout
    assert said.strip() == str(tmp_path / "PrusaSlicer")


# ---- before anything can be done ------------------------------------------------------------
def test_without_a_paper_test_it_sends_there(window, folder):
    panel = shown(window, S.PAPER)
    before = files(folder)
    assert panel.main.text() == "Go to the paper test" and not panel.other.isVisible()
    panel.main.click()
    assert window.place == places.BED and files(folder) == before


def test_without_prusaslicer_it_says_so_and_can_look_again(measured, folder):
    (folder / "PrusaSlicer.ini").unlink()
    panel = shown(measured, S.PROBLEM)
    assert panel.heading.text() == "PrusaSlicer was not found"
    assert panel.words.text() == presets.NOT_FOUND and panel.main.text() == "Look again"
    (folder / "PrusaSlicer.ini").write_text("version = 2.9.8\n")
    panel.main.click()
    waited(panel, presets.MISSING)


def test_an_open_prusaslicer_has_to_be_closed_first(measured, folder, is_open):
    is_open[0] = True
    panel, before = shown(measured, presets.MISSING), files(folder)
    assert presets.CLOSE_IT in panel.list.text() and panel.main.text() == "I have closed it"
    panel.main.click()                              # it has not been
    waited(panel)
    assert panel.main.text() == "I have closed it" and not panel.asking
    is_open[0] = False
    panel.main.click()
    run_until(lambda: panel.main.text() == "Set up PrusaSlicer" and panel.main.isEnabled())
    panel.main.click()
    is_open[0] = True                               # opened while the question was there
    panel.main.click()
    run_until(lambda: panel.said.isVisible())
    waited(panel)
    assert files(folder) == before and panel.said.text() == S.WAS_OPEN
    assert panel.list.text().count("Close PrusaSlicer") == 1


# ---- asking, then doing ------------------------------------------------------------------------
def test_it_shows_what_it_writes_and_asks_first(measured, folder):
    panel, before = shown(measured, presets.MISSING), files(folder)
    panel.main.click()
    assert panel.asking and panel.heading.text() == "Is this all right?" and "133.56 mm" in panel.words.text()
    assert all(words in panel.words.text() for words in S.EACH.values()) and "adds" in panel.words.text()
    assert panel.list.text() == S.LEFT_ALONE and not panel.old_row.isVisible()
    panel.other.click()
    assert not panel.asking and files(folder) == before             # "Not now"
    panel.main.click()
    go(measured, places.HELP)
    shown(measured)
    assert not panel.asking and files(folder) == before             # an old question is not left open
    panel.main.click()
    panel.main.click()
    waited(panel, presets.UP_TO_DATE)
    now = files(folder)
    assert {name: now.pop(name) for name in before} == before and len(now) == 3
    assert "has the settings now" in panel.said.text() and '"Vector 3"' in panel.words.text()
    assert S.FOR_PLA in panel.words.text() and "ABS" in "".join(each.text() for each in measured.guide.findChildren(S.QLabel))
    assert not panel.main.isVisible() and not panel.show_backup.isVisible()
    assert proof.PROFILE in proof.marks(practice=False)


def test_a_double_click_or_the_keyboard_never_says_yes_unseen(measured, folder):
    panel, before = shown(measured, presets.MISSING), files(folder)
    for _ in range(3):
        QApplication.processEvents()
    spot = panel.main.mapTo(measured, panel.main.rect().center())
    panel.main.setFocus()
    QTest.keyClick(panel.main, Qt.Key.Key_Space)
    run_until(lambda: panel.asking and panel.other.isVisible())
    for _ in range(3):
        QApplication.processEvents()
    assert measured.childAt(spot) is not panel.main
    assert measured.focusWidget() is not panel.main
    QTest.mouseClick(measured.childAt(spot), Qt.MouseButton.LeftButton)
    QTest.keyClick(measured.focusWidget(), Qt.Key.Key_Space)
    QTest.keyClick(measured.focusWidget(), Qt.Key.Key_Return)
    assert not panel._writing and files(folder) == before


def test_the_question_is_in_sight_in_the_smallest_window(measured, folder):
    old_copy(folder)
    measured.resize(1, 1)
    panel = shown(measured, presets.MISSING)
    panel.main.click()
    area = where(measured, measured._scroll)
    run_until(lambda: area.contains(where(measured, panel.heading)) and area.contains(where(measured, panel.main)))


def test_a_new_height_or_a_better_template_is_an_update(measured, folder, monkeypatch, tmp_path):
    presets.write(folder, bed_height.PROFILE.read_text())
    panel = shown(measured, presets.UP_TO_DATE)
    bed_height.nudge(0.1, USUAL)
    measured.worker.busy_changed.emit("")           # it is noticed on the page itself
    waited(panel, presets.OUT_OF_DATE)
    panel.main.click()
    assert "updates" in panel.words.text() and "133.46 mm" in panel.words.text()
    assert S.EACH[presets.PRINTER] in panel.words.text() and "Filament" not in panel.words.text()     # only what changes
    assert panel.list.text() == S.LEFT_ALONE                                # nobody's own changes
    panel.main.click()
    waited(panel, presets.UP_TO_DATE)
    assert b"G92 Z133.46" in (folder / "printer" / "Vector 3.ini").read_bytes()
    better = tmp_path / "template.ini"
    better.write_text(bed_height.TEMPLATE.read_text().replace("brim_width = 5", "brim_width = 7"))
    monkeypatch.setattr(bed_height, "TEMPLATE", better)
    bed_height.refresh_profile(USUAL)               # as when the app opens
    go(measured, places.HELP)
    shown(measured, presets.OUT_OF_DATE)
    panel.main.click()
    panel.main.click()
    waited(panel, presets.UP_TO_DATE)
    assert b"brim_width = 7" in (folder / "print" / "Vector 3.ini").read_bytes()


def test_a_profile_with_another_height_is_made_again_first(measured, folder):
    text = bed_height.PROFILE.read_text()
    bed_height.PROFILE.write_text(text.replace("G92 Z133.56", "G92 Z130.00"))
    panel = shown(measured, presets.MISSING)
    panel.main.click()
    assert "133.56 mm" in panel.words.text()


@pytest.mark.parametrize("move", [True, False])
def test_old_copies_are_named_and_moved_only_with_a_yes(measured, folder, move):
    old_copy(folder)
    panel = shown(measured, presets.MISSING)
    assert "vector3_prusaslicer" in panel.list.text()
    panel.main.click()
    assert panel.old_row.isVisible() and "vector3_prusaslicer" in panel.move_words.text()
    assert not panel.move_old.isChecked() and "not carried over" in panel.if_moved.text()
    panel.move_old.setChecked(move)
    panel.main.click()
    waited(panel, presets.UP_TO_DATE)
    assert (folder / "printer" / "vector3_prusaslicer.ini").exists() != move
    assert len(list((folder / presets.BACKUPS).rglob("*.ini"))) == move
    assert panel.show_backup.isVisible() == move and ("backup" not in panel.said.text())
    if not move:                                    # it can still be done, by itself
        assert panel.main.text() == "Move the old copies"
        panel.main.click()
        assert "vector3_prusaslicer" in panel.words.text() and not panel.old_row.isVisible()
        panel.main.click()
        run_until(lambda: panel.show_backup.isVisible())
        assert not (folder / "printer" / "vector3_prusaslicer.ini").exists()


def test_settings_the_person_changed_go_to_the_backup(measured, folder, monkeypatch):
    presets.write(folder, bed_height.PROFILE.read_text())
    (folder / "print" / "Vector 3.ini").write_text("their own")
    panel = shown(measured, presets.CHANGED)
    panel.main.click()
    assert panel.list.text().startswith('Your own changes in these settings are replaced: Print settings "Vector 3".')
    assert "Filament" not in panel.words.text()
    panel.main.click()
    waited(panel, presets.UP_TO_DATE)
    (kept,) = (folder / presets.BACKUPS).rglob("*.ini")
    assert kept.read_text() == "their own"
    pointed = []
    monkeypatch.setattr(S, "show_in_finder", pointed.append)
    panel.show_backup.click()
    assert pointed == [kept.parents[1]] and panel.backup_row.isVisible()


# ---- when something goes wrong ---------------------------------------------------------------------
def test_when_only_the_first_half_could_be_done_both_are_told(measured, folder, monkeypatch):
    old_copy(folder)

    def cannot(*_):
        raise presets.SlicerProblem("The disk is full.")
    monkeypatch.setattr(presets, "move_old", cannot)
    panel = shown(measured, presets.MISSING)
    panel.main.click()
    panel.move_old.setChecked(True)
    panel.main.click()
    waited(panel, presets.UP_TO_DATE)
    assert panel.said.text().splitlines() == [S.WRITTEN, S.NOT_MOVED.format(why="")]
    assert panel.main.text() == "Move the old copies"


def test_a_question_that_is_out_of_date_is_asked_again(measured, folder):
    """Their own settings, saved under our name while the question shows, are never replaced unasked (Moe)."""
    presets.write(folder, bed_height.PROFILE.read_text())
    bed_height.nudge(0.1, USUAL)
    panel = shown(measured, presets.OUT_OF_DATE)
    panel.main.click()
    (folder / "print" / "Vector 3.ini").write_text("their own")
    before = files(folder)
    panel.main.click()
    run_until(lambda: panel._doing is None and panel.said.text())
    assert panel.found.page == presets.OUT_OF_DATE      # the bed height is newer than theirs
    assert files(folder) == before and panel.said.text() == S.ASK_AGAIN
    assert panel.asking and "Your own changes" in panel.list.text() and "Print settings" in panel.list.text()
    panel.main.click()
    waited(panel, presets.UP_TO_DATE)
    (kept,) = (folder / presets.BACKUPS).rglob("*.ini")
    assert kept.read_text() == "their own" and S.ASK_AGAIN not in panel.said.text()


def test_another_height_during_the_question_is_asked_again(measured, folder):
    panel, before = shown(measured, presets.MISSING), files(folder)
    panel.main.click()
    bed_height.nudge(0.1, USUAL)                    # and the page has not heard of it
    panel.main.click()
    run_until(lambda: panel.said.text() == S.ASK_AGAIN and panel._doing is None)
    assert files(folder) == before and panel.asking and "133.46 mm" in panel.words.text()


@pytest.mark.parametrize("then", ["another printer", "a measured one", "another height"])
def test_what_was_done_is_not_said_of_something_else(measured, folder, then):
    old_copy(folder)
    panel = shown(measured, presets.MISSING)
    panel.main.click()
    panel.move_old.setChecked(True)
    panel.main.click()
    waited(panel, presets.UP_TO_DATE)
    assert S.WRITTEN in panel.said.text() and panel.show_backup.isVisible()
    if then == "another height":
        bed_height.nudge(0.1, USUAL)
    else:
        ports.remember(Device("/dev/cu.usbmodem2", "B2", 1, 2, "Another"))
        if then == "a measured one":
            bed_height.save(133.0, USUAL)
    measured.worker.busy_changed.emit("")
    waited(panel, S.PAPER if then == "another printer" else presets.OUT_OF_DATE)
    assert not panel.said.isVisible() and not panel.show_backup.isVisible()


@pytest.mark.parametrize("undo_fails", [False, True])
def test_a_disk_that_refuses_at_any_step_is_told_as_it_is(measured, folder, monkeypatch, undo_fails):
    """The page says what the folder holds, whichever step fails."""
    old_copy(folder)
    presets.write(folder, bed_height.PROFILE.read_text())
    for name in ("print", "printer"):
        (folder / name / "Vector 3.ini").write_text("their own")
    monkeypatch.setattr(S, "note_written", lambda _: None)  # it goes elsewhere, and has its own test
    before, step, real = files(folder), 0, (presets.os.replace, presets.os.rename)
    while True:
        step += 1
        assert step < 40
        count = [0]

        def refuse(call):
            def do(*args, **more):
                count[0] += 1
                if count[0] == step or undo_fails and count[0] > step:
                    raise OSError(28, "No space left on device")
                return call(*args, **more)
            return do
        go(measured, places.HELP)
        panel = shown(measured)
        assert panel.found.page == presets.OUT_OF_DATE      # theirs, and without a bed height
        panel.main.click()
        panel.move_old.setChecked(True)
        with monkeypatch.context() as patch:
            patch.setattr(presets.os, "replace", refuse(real[0]))
            patch.setattr(presets.os, "rename", refuse(real[1]))
            panel.main.click()
            waited(panel)
        said, now = panel.said.text(), files(folder)
        held = set(now.values())
        assert set(before.values()) <= held                             # nothing of theirs is lost
        backups = [each for each in now if each.startswith(presets.BACKUPS)]
        if count[0] < step:                                             # every step has had its turn
            assert panel.found.page == presets.UP_TO_DATE and said.startswith(S.WRITTEN) and not panel.found.old
            break
        assert "No space left" in said
        assert (S.WRITTEN in said) == (panel.found.page == presets.UP_TO_DATE)
        assert "Everything is as it was" not in said or {name: now[name] for name in before} == before
        assert panel.show_backup.isVisible() == bool(backups)
        for each in list(now):                                          # as before, for the next step
            (folder / each).unlink()
        for name, content in before.items():
            (folder / name).write_bytes(content)
        presets.shutil.rmtree(folder / presets.BACKUPS, ignore_errors=True)
    assert step > 4


def test_own_changes_everywhere_first_without_the_tick_then_with_it_and_all_can_be_put_back(measured, folder):
    """Larry's trial."""
    old = folder / "printer" / "vector3_prusaslicer.ini"
    ours = folder / "print" / "Vector 3.ini"
    presets.write(folder, bed_height.PROFILE.read_text())
    old.write_text("changed in the old copy")
    ours.write_text("changed in Vector 3")
    panel = shown(measured, presets.CHANGED)
    panel.main.click()
    panel.main.click()                              # the tick is off
    waited(panel, presets.UP_TO_DATE)
    first = panel._done.backups
    assert old.read_text() == "changed in the old copy" and len(first) == 1
    panel.main.click()                              # later, from "PrusaSlicer is ready"
    assert "not carried over" in panel.list.text()
    panel.main.click()
    run_until(lambda: panel._doing is None and not panel.found.old)
    second = panel._done.backups
    assert not old.exists() and len(second) == 1 and second != first
    presets.put_back(folder, second[0])
    presets.put_back(folder, first[0])
    assert old.read_text() == "changed in the old copy" and ours.read_text() == "changed in Vector 3"


# ---- the one yellow button, and getting there ----------------------------------------------------
def yellow(window):
    return [each for each in window.pages[places.PRINTER].findChildren(QPushButton)
            if each.isVisible() and each.property("role") == "main"]


@pytest.mark.parametrize("way", ["setup", "paper test", "message", "by itself"])
def test_whoever_comes_for_it_lands_on_it_and_only_one_button_is_yellow(measured, folder, monkeypatch, tmp_path, way):
    old_copy(folder)
    measured.resize(1, 1)
    panel, area = measured.slicer, lambda: where(measured, measured._scroll)
    if way == "setup":
        go(measured, places.SET_UP)
        measured.setup.go_to.emit("slicer")
    else:
        if way == "paper test":
            measured.paper_test._show()             # it has heard which printer it is
            measured.paper_test._repair()
            assert "Set up PrusaSlicer" in measured.paper_test._note
        elif way == "message":
            better = tmp_path / "template.ini"
            better.write_text(bed_height.TEMPLATE.read_text().replace("brim_width = 5", "brim_width = 7"))
            monkeypatch.setattr(bed_height, "TEMPLATE", better)
            app.refresh_profile(measured)
        go(measured, places.PRINTER)
    waited(panel, presets.MISSING)
    if way == "by itself":
        assert yellow(measured) == [measured.connection.button] and measured._scroll.verticalScrollBar().value() == 0
        return
    run_until(lambda: area().contains(where(measured, panel.heading)) and area().contains(where(measured, panel.main)))
    assert yellow(measured) == [panel.main]
    panel.main.click()
    assert panel.asking and not yellow(measured)            # neither yes nor no
    panel.other.click()
    go(measured, places.HELP)
    shown(measured)
    assert yellow(measured) == [measured.connection.button]


def slowly(monkeypatch, let_go):
    real = presets.look
    monkeypatch.setattr(presets, "look", lambda *a: let_go.wait(30) and real(*a))


def test_who_has_left_is_not_pulled_back_when_the_look_ends(measured, folder, monkeypatch):
    """Moe: come for this card, and go to Print while the disk is slow."""
    let_go = threading.Event()
    slowly(monkeypatch, let_go)
    measured.setup.go_to.emit("slicer")
    assert measured.place == places.PRINTER and measured.slicer._doing is not None
    go(measured, places.PRINT)
    let_go.set()
    run_until(lambda: measured.slicer._doing is None)
    for _ in range(20):
        QApplication.processEvents()
    assert measured.place == places.PRINT


def test_what_changed_since_is_told_without_a_question_if_there_is_none(measured, folder, monkeypatch):
    panel = shown(measured, presets.MISSING)
    panel.main.click()
    presets.write(folder, bed_height.PROFILE.read_text())       # somebody else did it
    panel.main.click()
    waited(panel, presets.UP_TO_DATE)
    assert not panel.asking and panel.said.text() == S.CHANGED_SINCE


def test_prusaslicer_gone_during_the_question_is_said_once(measured, folder):
    panel = shown(measured, presets.MISSING)
    panel.main.click()
    folder.rename(folder.with_name("elsewhere"))
    panel.main.click()
    waited(panel, S.PROBLEM)
    assert panel.words.text() == presets.NOT_FOUND and not panel.said.isVisible()


def test_the_question_has_no_yellow_button_above_it_either(measured, folder):
    """Larry: whoever presses "Set up PrusaSlicer" has come for this card."""
    panel = shown(measured, presets.MISSING)
    assert yellow(measured) == [measured.connection.button]
    panel.main.click()
    assert panel.asking and not yellow(measured)
    panel.other.click()
    assert yellow(measured) == [panel.main]


def test_an_update_leaves_settings_under_a_name_of_ones_own_alone(measured, folder):
    presets.write(folder, bed_height.PROFILE.read_text())
    mine = {}
    for kind, name in presets.NAMES.items():
        file = folder / kind / f"{name} mine.ini"
        file.write_text((folder / kind / f"{name}.ini").read_text() + "mine = 1\n")
        mine[file] = file.read_bytes()
    bed_height.nudge(0.1, USUAL)
    panel = shown(measured, presets.OUT_OF_DATE)
    panel.main.click()
    panel.main.click()
    waited(panel, presets.UP_TO_DATE)
    assert S.OWN_NAME in panel.words.text() and not panel.found.old
    assert {file: file.read_bytes() for file in mine} == mine


def test_a_backup_can_be_put_back_by_hand_as_the_guide_says(measured, folder):
    """Copy the files in printer, print and filament to the folder of the same name."""
    presets.write(folder, bed_height.PROFILE.read_text())
    for kind, name in presets.NAMES.items():
        (folder / kind / f"{name}.ini").write_text(f"their own {kind}")
    before = files(folder)
    panel = shown(measured, presets.OUT_OF_DATE)        # no bed height is in that
    panel.main.click()
    panel.main.click()
    waited(panel, presets.UP_TO_DATE)
    (dated,) = (folder / presets.BACKUPS).iterdir()
    assert {each.name for each in dated.iterdir()} == {"printer", "print", "filament"}
    for file in dated.glob("*/*.ini"):
        shutil.copyfile(file, folder / file.parent.name / file.name)
    assert {name: text for name, text in files(folder).items() if not name.startswith(presets.BACKUPS)} == before


# ---- own changes are no fault (Larry) ---------------------------------------------------------
def change(folder, kind=presets.PRINT, line="brim_width = 8\n"):
    """As PrusaSlicer saves it: without the first line, and with something else in it."""
    file = folder / kind / f"{presets.NAMES[kind]}.ini"
    file.write_text(file.read_text().split("\n", 1)[1] + line)


def set_it_up(window):
    panel = shown(window, presets.MISSING)
    panel.main.click()
    panel.main.click()
    return waited(panel, presets.UP_TO_DATE)


def again(window, page):
    go(window, places.HELP)
    return shown(window, page)


def test_own_changes_are_not_pushed_back(measured, folder):
    set_it_up(measured)
    for kind in presets.NAMES:                          # also in the printer, where the height is
        change(folder, kind)
    before = files(folder)
    measured.slicer.call_for()
    panel = again(measured, presets.CHANGED)
    measured.slicer.call_for()
    assert panel.heading.text() == "You have your own changes in PrusaSlicer"
    assert "You can go on using them" in panel.words.text() and 'Print settings "Vector 3"' in panel.words.text()
    assert panel.main.text() == "Go back to the app's settings" and panel.main.property("role") != "main"
    assert not measured.notice.isVisible() and files(folder) == before


def test_step_six_stays_done_with_own_changes(measured, folder):
    proof.mark(proof.LEVELLED, practice=False)          # else a measured printer counts as set up
    (proof.MARKS / f"{bed_height.printer_key()}.toml").write_text("levelled = true\n")
    presets.write(folder, bed_height.PROFILE.read_text())
    S.note_written(presets.look(folder, bed_height.PROFILE.read_text()).wanted)
    change(folder)
    assert proof.PROFILE not in proof.marks(practice=False)
    again(measured, presets.CHANGED)                    # it has the settings, so it even gets done with them
    run_until(lambda: proof.PROFILE in proof.marks(practice=False))


@pytest.mark.parametrize("kind", list(presets.NAMES))
@pytest.mark.parametrize("known", [True, False])
def test_a_new_height_asks_for_an_update_also_with_own_changes(measured, folder, kind, known):
    set_it_up(measured)
    change(folder, kind)
    if not known:
        (chosen.SETTINGS / S.WRITTEN_FILE).unlink()
    again(measured, presets.CHANGED)
    bed_height.nudge(0.1, USUAL)
    panel = again(measured, presets.OUT_OF_DATE)
    panel.main.click()
    assert "Your own changes" in panel.list.text() and S.EACH[kind] in panel.list.text()


@pytest.mark.parametrize("known", [True, False])
@pytest.mark.parametrize("how", ["old ones put back", "only the printer put back", "changed by hand"])
def test_another_height_in_prusaslicer_is_never_called_fine(measured, folder, how, known):
    """Moe: it compared what the app had written, not what is there now."""
    panel = set_it_up(measured)
    change(folder)
    change(folder, presets.PRINTER, "retract_speed = 30\n")
    if how == "changed by hand":
        file = folder / "printer" / "Vector 3.ini"
        assert "G92 Z133.56" in file.read_text()
        file.write_text(file.read_text().replace("G92 Z133.56", "G92 Z134.06"))
    else:
        bed_height.nudge(0.1, USUAL)
        again(measured, presets.OUT_OF_DATE)
        panel.main.click()
        panel.main.click()
        waited(panel, presets.UP_TO_DATE)
        for file in panel._done.backups[-1].glob("*/*.ini"):
            if file.parent.name == "printer" or how == "old ones put back":
                shutil.copyfile(file, folder / file.parent.name / file.name)
    if not known:
        (chosen.SETTINGS / S.WRITTEN_FILE).unlink()
    again(measured, presets.OUT_OF_DATE)
    assert not panel.found.is_ours


def test_better_settings_of_the_app_ask_too(measured, folder, monkeypatch):
    set_it_up(measured)
    change(folder)
    better = bed_height.PROFILE.read_text().replace("\nbrim_width = 5", "\nbrim_width = 6")
    assert better != bed_height.PROFILE.read_text()
    monkeypatch.setattr(S.SlicerPanel, "_read_profile", lambda _: better)
    again(measured, presets.OUT_OF_DATE)


def test_one_that_is_gone_is_told_before_own_changes(measured, folder):
    set_it_up(measured)
    change(folder)
    (folder / "printer" / "Vector 3.ini").unlink()
    again(measured, presets.MISSING)


@pytest.mark.parametrize("text", ["{", "[]", '{"print": 5}'])
def test_a_damaged_note_of_what_was_written_does_no_harm(measured, folder, text):
    set_it_up(measured)
    change(folder)
    (chosen.SETTINGS / S.WRITTEN_FILE).write_text(text)
    assert again(measured, None).found.page in (presets.CHANGED, presets.OUT_OF_DATE)


def test_a_full_disk_leaves_no_wrong_note(measured, folder, monkeypatch):
    set_it_up(measured)
    assert S.last_written()

    def full(*_):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(chosen, "write", full)
    S.note_written({"print": "new"})
    assert S.last_written() == {}


# ---- a locked file ------------------------------------------------------------------------------
@pytest.mark.parametrize("which", ["file", "folder", "old copy", "backups", "PrusaSlicer"])
def test_a_locked_one_is_shown_in_finder(measured, folder, monkeypatch, which):
    set_it_up(measured)
    change(folder)
    old_copy(folder)
    place = {"file": folder / "print" / "Vector 3.ini", "folder": folder / "print",
             "old copy": folder / "printer" / "vector3_prusaslicer.ini", "PrusaSlicer": folder,
             "backups": folder / presets.BACKUPS}[which]
    if which != "PrusaSlicer":                          # that one only matters if a new folder is needed in it
        (folder / presets.BACKUPS).mkdir()
    pointed = []
    monkeypatch.setattr(S, "show_in_finder", pointed.append)
    panel = again(measured, presets.CHANGED)
    os.chflags(place, stat.UF_IMMUTABLE)
    try:
        panel.main.click()
        panel.move_old.setChecked(True)
        panel.main.click()
        run_until(lambda: panel._doing is None and panel.said.text())
        assert f'the {"file" if place.suffix else "folder"} "{place.name}" is locked' in panel.said.text()
        assert ("Nothing was changed" in panel.said.text()) == (which != "old copy")
        assert (S.WRITTEN in panel.said.text()) == (which == "old copy")
        assert not pointed and panel.show_locked.isVisible()
        panel.show_locked.click()
        assert pointed == [place]
    finally:
        os.chflags(place, 0)
    panel.main.click()
    assert not panel.show_locked.isVisible()
    if panel.old_row.isVisible():
        panel.move_old.setChecked(True)
    panel.main.click()
    run_until(lambda: panel._doing is None and panel.found.page == presets.UP_TO_DATE and not panel.found.old)
    assert not panel.show_locked.isVisible()


def test_the_backup_fits_in_the_smallest_window(measured, folder):
    old_copy(folder)
    measured.resize(1, 1)
    panel = shown(measured, presets.MISSING)
    panel.main.click()
    panel.move_old.setChecked(True)
    panel.main.click()
    waited(panel, presets.UP_TO_DATE)
    run_until(panel.show_backup.isVisible)
    for _ in range(10):
        QApplication.processEvents()
    assert measured._scroll.horizontalScrollBar().maximum() == 0


def test_a_fault_in_the_app_is_told_and_can_be_tried_again(measured, folder, monkeypatch):
    def fault(*_):
        raise RuntimeError("odd")
    with monkeypatch.context() as patch:
        patch.setattr(presets, "look", fault)
        panel = shown(measured, S.PROBLEM)
        assert "odd" in panel.words.text()
    panel.main.click()
    waited(panel, presets.MISSING)


def test_a_stuck_disk_never_holds_up_the_window_or_stop(connected, folder, monkeypatch):
    let_go = threading.Event()
    ports.remember(PRINTER)
    bed_height.save(133.56, USUAL)
    real = presets.look
    monkeypatch.setattr(presets, "look", lambda *a: let_go.wait(30) and real(*a))
    try:
        began = time.monotonic()
        go(connected, places.PRINTER)
        assert time.monotonic() - began < 2 and not connected.slicer.main.isEnabled()
        connected.stop.click()
        run_until(lambda: connected.worker.link.gate.stopped)
        assert not let_go.is_set()
    finally:
        let_go.set()
    waited(connected.slicer)


def test_two_quick_presses_write_once(measured, folder, monkeypatch):
    calls, real = [], presets.write
    monkeypatch.setattr(presets, "write", lambda *a: (calls.append(1), time.sleep(0.1), real(*a))[2])
    panel = shown(measured, presets.MISSING)
    panel.main.click()
    panel.main.click()
    assert panel.main.text() == "Working..." and not panel.main.isEnabled()
    panel.main.click()
    go(measured, places.HELP)                       # leaving does not stop it, or lose what it says
    shown(measured, presets.UP_TO_DATE)
    assert calls == [1] and "has the settings now" in panel.said.text()


@pytest.mark.parametrize("width", [1, 1000])
def test_nothing_is_cut_off(measured, folder, width):
    old_copy(folder), old_copy(folder, "vector3_prusaslicer_draft"), old_copy(folder, "Vector Three")
    measured.resize(width, 700)
    panel = shown(measured, presets.MISSING)
    for press in (None, panel.main):
        if press:
            press.click()
        run_until(lambda: all(each.height() >= each.heightForWidth(each.width())
                              for each in panel.findChildren(S.QLabel) if each.isVisible()))
        assert measured._scroll.horizontalScrollBar().maximum() == 0
