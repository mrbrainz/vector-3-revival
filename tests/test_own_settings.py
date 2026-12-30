"""Each printer has its own measured height, and the project holds nobody's."""
import hashlib
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from app_helpers import prove, run_until
from test_bed_height import PRINTER, files  # noqa: F401  (a printer has been chosen)
from test_connection import choose, heading, look, plugged_in, usb  # noqa: F401
from test_paper_test import person, connected_person  # noqa: F401
from test_printjob import BODY, END, START, Running, boss, job_from, port  # noqa: F401

from vector3 import app, bed_height, chosen, fake_printer, ports
from vector3 import printjob as P
from vector3.gate import Gate, Limits, Refused

ROOT = Path(__file__).resolve().parents[1]
USUAL = 134.1
SECOND = ports.Device("/dev/cu.usbserial-TEST2", "TEST2", 0x0403, 0x6001, "FT232R USB UART")
# Exactly the file in the first owner's settings folder on 2026-12-17.
OWNERS = b"""# Measured with the paper test in the Vector 3 app. Used instead of z_bottom in limits.toml.
# paper_test is what the test found; z_bottom includes any fine-tuning.
z_bottom = 133.36
paper_test = 133.56
measured = 2026-12-16
"""
NEW_START = START.replace("G92 Z130\n", "G92 Z133.56 ; bed height\n").replace(
    "G1 X2 Y2 F3000", "G1 Z130 F150 ; first bed move\nG1 X2 Y2 F3000")
FILE = NEW_START + BODY + END


@pytest.fixture
def old_height():
    chosen.SETTINGS.mkdir(parents=True, exist_ok=True)
    bed_height.OLD_HEIGHT.write_bytes(OWNERS)


def heights():
    return {file.name: file.read_bytes() for file in bed_height.HEIGHTS.glob("*")}


def unmeasured():
    return (not bed_height.is_measured() and bed_height.saved(USUAL) is None
            and Limits().z_bottom == USUAL and bed_height.why_not_print(Limits()))


def starts(text):
    """A profile's settings without their comments, also inside the start and end code."""
    kept = {}
    for line in text.splitlines():
        if line.strip() and not line.startswith("#"):
            key, value = line.split(" = ", 1)
            kept[key] = [part for each in value.split("\\n")
                         if (part := each.partition(";")[0].strip())]
    return kept


# ---- the height from before printers were told apart ------------------------------
def test_it_goes_to_the_first_printer_chosen_and_never_to_a_second(old_height):
    assert Limits().z_bottom == 133.36 and not bed_height.is_measured()      # still nobody's
    assert bed_height.why_not_print(Limits()) == bed_height.CHOOSE_FIRST
    ports.remember(PRINTER)
    assert heights() == {f"{PRINTER.key}.toml": OWNERS}         # not a letter changed
    assert not bed_height.OLD_HEIGHT.exists()
    assert Limits().z_bottom == 133.36 and bed_height.raised(USUAL) == 0.2
    assert bed_height.why_not_print(Limits()) == ""
    ports.remember(SECOND)
    assert unmeasured() == bed_height.MEASURE_FIRST
    bed_height.OLD_HEIGHT.write_bytes(OWNERS)                   # back from a backup, say
    bed_height.adopt_old()
    assert unmeasured() and not bed_height.OLD_HEIGHT.exists()
    assert bed_height.NOT_USED.read_bytes() == OWNERS
    ports.remember(PRINTER)                                     # and back to the first
    assert Limits().z_bottom == 133.36 and heights() == {f"{PRINTER.key}.toml": OWNERS}


@pytest.mark.parametrize("then", ["opened again", "another one chosen"])
def test_dying_before_it_was_moved_loses_and_mixes_up_nothing(old_height, monkeypatch, then):
    real = os.replace

    def dies(source, to):
        if source == bed_height.OLD_HEIGHT:
            raise KeyboardInterrupt
        real(source, to)
    with monkeypatch.context() as patch:
        patch.setattr(os, "replace", dies)
        with pytest.raises(KeyboardInterrupt):
            ports.remember(PRINTER)
    assert bed_height.OLD_HEIGHT.read_bytes() == OWNERS and unmeasured()
    if then == "opened again":
        bed_height.adopt_old()
        assert Limits().z_bottom == 133.36
    else:
        ports.remember(SECOND)
        assert unmeasured()
    assert heights() == {f"{PRINTER.key}.toml": OWNERS}


def test_dying_before_the_choice_was_written_leaves_it_waiting(old_height, monkeypatch):
    def full(*_):
        raise OSError("No space left on device")
    with monkeypatch.context() as patch:
        patch.setattr(chosen, "write", full)
        with pytest.raises(OSError):
            ports.remember(PRINTER)
    assert bed_height.OLD_HEIGHT.read_bytes() == OWNERS and not heights()


def test_on_screen_from_choosing_to_a_second_printer(old_height, window, plugged_in):  # noqa: F811
    panel, words = window.connection, window.paper_test.text
    plugged_in.there.append(usb("/dev/cu.usbserial-OTHER", "OTHER"))
    look(window)
    window.paper_test._show()
    assert "133.36 mm" in words.text() and "printer you choose" in words.text()
    assert "measured it on" in panel.real_detail.text()
    choose(window, "B7001XYZ")
    run_until(lambda: bed_height.PROFILE.exists() and not window.worker.doing)
    run_until(lambda: "of your printer as 133.36 mm" in words.text())
    assert window.worker.limits.z_bottom == bed_height.in_profile() == 133.36
    assert window.paper_test.higher.isEnabled() and "0.2 mm higher" in window.paper_test.tuned.text()
    window.paper_test._note = "Saved: 133.36 mm"         # must not stay for another printer
    panel.change_button.click()
    choose(window, "OTHER")
    run_until(lambda: "has not been measured yet" in words.text())
    assert window.worker.limits.z_bottom == USUAL and not bed_height.PROFILE.exists()
    assert not window.paper_test.higher.isEnabled() and len(heights()) == 1
    panel.change_button.click()
    choose(window, "B7001XYZ")
    run_until(lambda: "of your printer as 133.36 mm" in words.text())
    panel.real_button.click()
    run_until(lambda: heading(window) == "Connected")
    assert window.worker.limits.z_bottom == 133.36


# ---- the profile --------------------------------------------------------------
def test_the_first_owners_profile_is_the_same_as_before_apart_from_comments(old_height):
    """The fixture is the profile as it was in the project on 2026-12-17, with the bed measured on 2026-12-18. Once the template is
    improved on purpose, change the fixture with it."""
    ports.remember(PRINTER)
    bed_height.refresh_profile(USUAL)
    before = (ROOT / "tests" / "fixtures" / "profile_before_template.ini").read_text()
    made = starts(bed_height.PROFILE.read_text())
    assert made == starts(before) and "G92 Z133.36" in made["start_gcode"] and len(made) >= 38


def test_a_better_template_reaches_people_with_their_height_kept(files, window, tmp_path,  # noqa: F811
                                                                 monkeypatch):
    bed_height.save(133.56, USUAL)
    bed_height.nudge(0.1, USUAL)
    assert not bed_height.refresh_profile(USUAL)            # nothing to do
    better = tmp_path / "template.ini"
    better.write_text(bed_height.TEMPLATE.read_text().replace("brim_width = 5", "brim_width = 7"))
    monkeypatch.setattr(bed_height, "TEMPLATE", better)
    app.refresh_profile(window)
    assert "better settings for PrusaSlicer" in window.notice.label.text()
    assert "Set up PrusaSlicer" in window.notice.label.text()
    assert "brim_width = 7" in files.read_text() and bed_height.in_profile() == 133.46
    assert bed_height.raised(USUAL) == 0.1
    better.write_text("rubbish")
    app.refresh_profile(window)
    assert "could not be made" in window.notice.label.text() and bed_height.in_profile() == 133.46


def test_the_template_cannot_be_printed_from_by_accident(files, tmp_path, port, boss):  # noqa: F811
    """PrusaSlicer 2.9.8 itself will not export with it: "Failed to process the custom G-code
    template". This is for a program that would let it through."""
    text = bed_height.TEMPLATE.read_text()
    assert text.count("G92 Z") == 2 and bed_height.in_profile(bed_height.TEMPLATE) is None
    assert not re.search(r"\d|[A-Z]", bed_height.UNFILLED)
    bed_height.save(133.56, USUAL)                          # even for somebody who has measured
    bed_height.use(boss.gate.limits)
    job = job_from(tmp_path, FILE.replace("G92 Z133.56", f"G92 Z{bed_height.UNFILLED}"))
    assert not job.steps and "empty slicer profile" in job.check.text()
    with pytest.raises(Refused):
        P.PrintRun(boss, job, True).run()
    with pytest.raises(Refused, match="empty slicer profile"):
        Gate().check(f"G92 Z{bed_height.UNFILLED}")


def test_using_the_app_changes_no_project_file(person, monkeypatch):  # noqa: F811
    def project():
        # Only what is kept in the project: not the logs or Python's own leftovers.
        names = subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], cwd=ROOT, text=True,
                               capture_output=True, check=True).stdout.splitlines()
        return {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in names
                if (ROOT / name).is_file()}
    before = project()
    assert "printer/vector3_template_do_not_import.ini" in before
    monkeypatch.setattr(ports, "is_real", lambda port: True)
    monkeypatch.setattr(fake_printer, "BED_BOTTOM", 133.5)
    result = person.run()
    person.press("save")
    assert bed_height.in_profile() == result.height and "Set up PrusaSlicer" in person.panel.text.text()
    bed_height.nudge(0.1, USUAL)
    bed_height.save_practice(133.9, USUAL)
    assert project() == before


# ---- no printing without a height ---------------------------------------------
def refused(boss, job, port, words):  # noqa: F811
    before = len(port.printer.executed)
    with pytest.raises(Refused, match=words):
        P.PrintRun(boss, job, True).run()
    assert not set(port.printer.executed[before:]) - {"M105"}


def test_a_real_printer_is_refused_until_it_has_been_measured(files, tmp_path, port, boss,  # noqa: F811
                                                              monkeypatch):
    job = job_from(tmp_path, FILE)
    assert job.steps and job.saved is None
    bed_height.use(boss.gate.limits)
    monkeypatch.setattr(ports, "is_real", lambda port: True)
    prove(PRINTER.key)
    refused(boss, job, port, "has not been measured on this printer")
    bed_height.save(133.56, USUAL)
    bed_height.use(boss.gate.limits)
    job = job_from(tmp_path, FILE)
    # A second printer is chosen: not the first one's height, not even if the number is the same.
    ports.remember(SECOND)
    refused(boss, job, port, "Another printer has been chosen")
    bed_height.save(133.56, USUAL)
    refused(boss, job, port, "Another printer has been chosen")
    chosen.PRINTER_FILE.unlink()
    refused(boss, job, port, "Choose your printer first")
    ports.remember(PRINTER)
    assert Running(boss, job).wait().kind == P.FINISHED


def test_practice_needs_no_height(files, tmp_path, boss):  # noqa: F811
    job = job_from(tmp_path, FILE)
    assert "pretend printer" in job.height.text
    assert Running(boss, job).wait().kind == P.FINISHED


def test_the_screen_says_why_a_real_printer_will_not_print(files, connected, tmp_path, monkeypatch):  # noqa: F811
    panel = connected.printing
    (tmp_path / "part.gcode").write_text(FILE)
    panel.load(str(tmp_path / "part.gcode"))
    run_until(lambda: panel._job is not None and not panel._doing)
    panel.accept.setChecked(True), panel.clear_bed.setChecked(True)
    assert panel.print.isEnabled()                          # practice
    bed_height.use(connected.worker.limits)
    monkeypatch.setattr(ports, "is_real", lambda port: True)
    panel._refresh()
    assert not panel.print.isEnabled() and "Stop test first" in panel.why_not.text()
    prove(PRINTER.key)
    panel._refresh()
    assert not panel.print.isEnabled() and "paper test first" in panel.why_not.text()


def test_a_height_is_never_saved_for_another_printer(files):  # noqa: F811
    from types import SimpleNamespace

    from vector3.paper_test import Result, nudge, save
    gate = Gate()
    ports.remember(SECOND)
    for work in (lambda p: save(p, Result((133.5,) * 4, 133.5, USUAL), False), lambda p: nudge(p, 0.1)):
        with pytest.raises(Refused, match="Another printer has been chosen"):
            work(SimpleNamespace(gate=gate))
    assert not heights()
    chosen.PRINTER_FILE.unlink()
    with pytest.raises(bed_height.HeightProblem, match="Choose your printer first"):
        bed_height.save(133.5, USUAL)


def test_every_printer_has_its_own_file_name():
    made = [ports.Device(*each) for each in (
        ("/dev/cu.usbserial-1", "a/b", 1, 2), ("/dev/cu.usbserial-1", "a.b", 1, 2),
        ("/dev/cu.usbserial-1", "A.B", 1, 2), ("/dev/cu.usbserial-1", "a.b", 1, 3),
        ("/dev/cu.usbserial-1", "", 1, 2), ("/dev/cu.usbserial-2", "", 1, 2),
        ("/dev/cu.usbserial-1", "../../x" * 30, 1, 2), ("/dev/cu.usbserial-1", "\U0001f5a8", 1, 2))]
    names = [each.key.lower() for each in made]
    assert len(set(names)) == len(names)
    assert all(re.fullmatch(r"[a-z0-9-]{8,49}", name) for name in names)
    assert ports.Device("/dev/cu.other", "a/b", 1, 2, "x").key == made[0].key     # in another socket


def test_a_development_copy_never_gets_the_persons_own_folder(tmp_path):
    """Run as a script would be, without the tests' own settings folder."""
    shutil.copytree(ROOT / "vector3", tmp_path / "vector3", ignore=shutil.ignore_patterns("__pycache__"))
    env = {name: value for name, value in os.environ.items() if name != "VECTOR3_SETTINGS"}

    def folder():
        return subprocess.run([sys.executable, "-c", "from vector3 import chosen; print(chosen.SETTINGS)"],
                              cwd=tmp_path, env=env, capture_output=True, text=True, check=True).stdout.strip()
    (tmp_path / ".git").mkdir()
    assert folder().endswith("Library/Application Support/Vector 3")
    (tmp_path / ".git").rmdir()
    (tmp_path / ".git").write_text("gitdir: elsewhere")
    assert "Application Support" not in folder()
