"""The current bed height is put in as a file is read, checked and sent."""
import re

import pytest
from app_helpers import run_until
from test_bed_height import CUBE, files  # noqa: F401  (temporary copies of everything saved)
from test_printing_panel import ready  # noqa: F401
from test_printjob import (BODY, END, START, Running, boss, carried_out, job_from,  # noqa: F401
                           port)

from vector3 import bed_height
from vector3 import printjob as P
from vector3.file_height import use_current
from vector3.gate import Gate, Refused

USUAL = 134.1
# As the profile writes it, sliced at 133.56.
NEW_START = START.replace("G92 Z130\n", "G92 Z133.56 ; bed height\n").replace(
    "G1 X2 Y2 F3000", "G1 Z130 F150 ; first bed move\nG1 X2 Y2 F3000")
FILE = NEW_START + BODY + END


def measure(height, *gates):
    bed_height.save(height, USUAL)
    for gate in gates:
        gate.limits.z_bottom = height


def change(text, saved=133.36):
    lines = text.splitlines(keepends=True)
    return lines, *use_current(lines, saved, USUAL)


# ---- what is replaced, and what is left alone --------------------------------
@pytest.mark.parametrize("saved", [133.36, 133.76])
def test_only_that_line_changes(saved):
    before, after, height = change(FILE, saved)
    changed = [(a, b) for a, b in zip(before, after, strict=True) if a != b]
    assert len(changed) == 1 and changed[0][0] == "G92 Z133.56 ; bed height\n"
    assert changed[0][1].startswith(f"G92 Z{saved:.2f} ;")
    assert before == FILE.splitlines(keepends=True)
    assert height.replaced and not height.left_alone
    assert f"sliced at 133.56 mm; the app will use {saved:.2f} mm" in height.text


@pytest.mark.parametrize("path", [CUBE, CUBE.parents[2] / "printer" / "cube_20mm.gcode"])
def test_files_made_with_the_profile(path):
    before, after, height = change(path.read_text(), 133.41)
    assert height.replaced and sum(a != b for a, b in zip(before, after)) == 1


def test_the_profile_as_it_is_now():
    start = next(line for line in bed_height._finished_profile(134.1).splitlines()
                 if line.startswith("start_gcode")).split(" = ", 1)[1]
    start = start.replace("\\n", "\n").replace("[first_layer_bed_temperature]", "50").replace(
        "[first_layer_temperature]", "190")
    assert change(start + "\n" + BODY)[2].replaced


def test_same_height_and_no_measurement_change_nothing():
    before, after, height = change(FILE, 133.56)
    assert after is before and not height.replaced and not height.left_alone
    assert "already has the current height" in height.text
    before, after, height = change(FILE, None)
    assert after is before and height.used is None and "No bed height has been measured" in height.text


G92 = "G92 Z133.56 ; bed height\n"
ODD = {
    "missing": (G92, "", "no line that sets"),
    "repeated": (G92, G92 * 2, "2 times"),
    "again later": ("G92 E0\n", "G92 E0\nG92 Z133.56\n", "2 times"),
    "zero later": ("G92 E0\n", "G92 E0\nG92 Z0\n", "unusual"),
    "zero": (G92, "G92 Z0\n", "unusual"),
    "no axis": (G92, "G92\n", "unusual"),
    "no axis later": ("G92 E0\n", "G92\n", "unusual"),
    "other axis after": (G92, "G92 Z133.56 E0\n", "unusual"),
    "other axis before": (G92, "G92 X0 Z133.56\n", "unusual"),
    "another axis": ("G92 E0\n", "G92 X5\n", "unusual"),
    "lower case": (G92, "g92 z133.56\n", "not a command the app knows"),
    "no space": (G92, "G92Z133.56\n", "not a command the app knows"),
    "two spaces": (G92, "G92  Z133.56\n", "unusual"),
    "space before": (G92, " G92 Z133.56\n", "unusual"),
    "split": (G92, "G92 Z 133.56\n", "unusual"),
    "sign": (G92, "G92 Z+133.56\n", "unusual"),
    "negative": (G92, "G92 Z-133.56\n", "unusual"),
    "brackets": (G92, "G92 (bed) Z133.56\n", "unusual"),
    "in a comment": (G92, "; G92 Z133.56\n", "no line that sets"),
    "other digits": (G92, "G92 Z١٣٣\n", "unusual"),
    "far off": (G92, "G92 Z137\n", "too far from what the app expects"),
    "printer's own count": (G92, "G92 Z120\n", "too far from what the app expects"),
    "under the cap": (G92, "G92 Z130\n", "start moves"),
    "before homing": ("G28\n" + G92, G92 + "G28\n", "not set straight after"),
    "not straight after": ("G28\n", "G28\nG1 X5 F3000\n", "not set straight after"),
    "homed twice": ("G28\n", "G28\nG28\n", "more than once"),
    "homed again later": ("G92 E0\n", "G92 E0\nG28 Z\n", "more than once"),
    "never homed": ("G28\n", "", "never sends"),
    "only X and Y homed": ("G28\n", "G28 X Y\n", "never sends"),
    "homed to a number": ("G28\n", "G28 Z5\n", "unusual way"),
    "relative": ("G90\n", "G91\n", "relative"),
    "relative first move": ("G1 Z130 F150", "G91\nG1 Z-133.26 F150\nG90", "depends on the old height"),
    "home offset": (G92, G92 + "M206 Z1\n", "not a command the app knows"),
    "probe offset": (G92, G92 + "M851 Z1\n", "not a command the app knows"),
    "babystep": (G92, G92 + "M290 Z1\n", "not a command the app knows"),
}


@pytest.mark.parametrize("old, new, why", ODD.values(), ids=ODD)
def test_odd_files_are_left_alone(old, new, why):
    assert old in FILE
    before, after, height = change(FILE.replace(old, new, 1))
    assert after is before and height.left_alone and not height.replaced
    assert why in height.text and "133.36" in height.text and "used as it is" in height.text


def test_a_current_height_under_the_cap_is_not_put_in():
    before, after, height = change(FILE, 129.8)
    assert after is before and height.left_alone


# ---- the check judges the lines that are sent -------------------------------
def test_one_set_of_lines_is_checked_and_prepared(files, tmp_path, monkeypatch):  # noqa: F811
    measure(133.36)
    seen = []
    for name in ("check_lines", "_steps", "_unsendable"):
        real = getattr(P, name)
        monkeypatch.setattr(P, name, lambda lines, *rest, real=real: (seen.append(lines), real(lines, *rest))[1])
    job = job_from(tmp_path, FILE)
    assert job.check.ok and len(seen) == 3 and seen[0] is seen[1] is seen[2]
    assert not any("bed height" in str(w) for w in job.check.warnings)
    assert [s.command for s in job.steps if s.command.startswith("G92 Z")] == ["G92 Z133.36"]


def test_a_left_alone_file_is_still_judged(files, tmp_path):  # noqa: F811
    measure(133.36)
    odd = job_from(tmp_path, FILE.replace(G92, "G92  Z133.56\n"))
    assert odd.height.left_alone and any("out of date" in str(w) for w in odd.check.warnings)
    crash = job_from(tmp_path, FILE.replace(G92, "G92  Z133.76\n"))
    assert not crash.check.ok and not crash.steps and "into the nozzle" in crash.check.text()


@pytest.mark.parametrize("bad, words", [
    ("G1 Z-0.1 F150", "into the nozzle"), ("G1 X141", "off the bed"), ("M104 S250", "too hot")])
def test_limits_still_hold_with_the_new_height(files, tmp_path, bad, words):  # noqa: F811
    measure(133.36)
    job = job_from(tmp_path, FILE.replace(END, bad + "\n" + END))
    assert job.height.replaced and words in job.check.text() and not job.steps


def test_too_tall_is_judged_by_the_new_height(files, tmp_path):  # noqa: F811
    measure(133.36)
    tall = FILE.replace(END, "G1 Z131 F150\nG1 X9 E8\n" + END)
    assert "too tall" in job_from(tmp_path, tall).check.text()


# ---- printing it ------------------------------------------------------------
@pytest.mark.parametrize("current", [133.26, 133.86])
def test_an_old_file_prints_at_the_current_height(files, tmp_path, port, boss, current):  # noqa: F811
    measure(current, boss.gate)
    job = job_from(tmp_path, FILE)
    part = tmp_path / "part.gcode"
    before = part.read_bytes()
    low = []
    run = port.printer._run

    def watch(line):
        low.append(port.printer.actual["Z"])
        return run(line)
    port.printer._run = watch
    assert Running(boss, job).wait().kind == P.FINISHED
    heights = [c for c in carried_out(port.printer) if c.startswith("G92 Z")]
    assert heights == [f"G92 Z{current:.2f}"]
    log = boss.link.log_path.read_text()
    assert set(re.findall(r"G92 Z[\d.]+", log)) == {f"G92 Z{current:.2f}"}
    assert part.read_bytes() == before == FILE.encode()
    # The pretend bed is 134.1 from the nozzle at the bottom, so a smaller height is higher.
    assert min(low) == pytest.approx(0.3 + 134.1 - current, abs=0.02)
    assert port.printer.bed_crash_mm == 0


@pytest.mark.parametrize("how", ["both", "only the gate", "only the file", "damaged", "gone"])
def test_never_starts_if_the_height_changed_since_the_check(files, tmp_path, port, boss, how):  # noqa: F811
    measure(133.36, boss.gate)
    job = job_from(tmp_path, FILE)
    if how in ("both", "only the file"):
        measure(133.26)
    if how in ("both", "only the gate"):
        boss.gate.limits.z_bottom = 133.26
    if how == "damaged":
        bed_height.height_file().write_text("rubbish")
    if how == "gone":
        bed_height.height_file().unlink()
    before = len(port.printer.executed)
    with pytest.raises(Refused, match="bed height"):
        P.PrintRun(boss, job, True).run()
    assert not {line for line in port.printer.executed[before:] if "M105" not in line}


def test_a_saved_height_the_app_is_not_using_is_refused(files, tmp_path):  # noqa: F811
    measure(133.36)
    limits = Gate().limits
    measure(133.26)                     # by another copy of the app, say
    (tmp_path / "part.gcode").write_text(FILE)
    job = P.load(tmp_path / "part.gcode", "PLA", limits)
    assert not job.steps and "open it again" in job.check.text()


# ---- on screen --------------------------------------------------------------
def test_the_screen_shows_the_height_and_checks_again_if_it_changes(files, ready):  # noqa: F811
    window, path = ready
    path.write_text(FILE)
    panel, gate = window.printing, window.worker.link.gate
    measure(133.36, gate)
    panel.load(str(path))
    run_until(lambda: panel._job is not None and not panel._doing)
    assert "sliced at 133.56 mm; the app will use 133.36 mm" in panel.height.text()
    assert panel.height.isVisibleTo(panel)
    panel.accept.setChecked(True), panel.clear_bed.setChecked(True)
    measure(133.26, gate)                       # between opening and printing
    panel._start()
    assert not panel.running and "bed height has changed" in panel.why_not.text()
    run_until(lambda: panel._job is not None and not panel._doing)
    assert "the app will use 133.26 mm" in panel.height.text()
    assert not panel.accept.isChecked() and not panel.clear_bed.isChecked()
    panel.accept.setChecked(True), panel.clear_bed.setChecked(True)
    panel._start()
    run_until(lambda: panel._ending is not None, 40)
    assert panel._ending.kind == P.FINISHED
    printer = window.connection.port.printer
    assert [c for c in carried_out(printer) if c.startswith("G92 Z")] == ["G92 Z133.26"]


def test_the_screen_says_why_a_file_is_left_alone(files, ready):  # noqa: F811
    window, path = ready
    path.write_text(FILE.replace(G92, G92 * 2))
    measure(133.36, window.worker.link.gate)
    window.printing.load(str(path))
    run_until(lambda: window.printing._job is not None)
    assert "did not put the current bed height" in window.printing.height.text()
    assert "out of date" in window.printing.findings.text()
