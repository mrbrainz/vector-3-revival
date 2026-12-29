"""The app's own start and end, for files that have none.

The three box files are one small box, sliced by PrusaSlicer 2.9.8 with the settings in
printer/: with our start and end, with both boxes empty, and with PrusaSlicer's standard ones.
"""
import re
from pathlib import Path

import pytest

from test_bed_height import files  # noqa: F401  (temporary copies of everything saved)
from test_printjob import (BODY, Running, boss, carried_out, in_every_phase, is_off,  # noqa: F401
                           job_from, port)
from vector3 import bed_height
from vector3 import own_start as O
from vector3 import printjob as P
from vector3.fake_printer import BED_BOTTOM
from vector3.early_raise import raise_early
from vector3.file_height import use_current
from vector3.filecheck import check_lines
from vector3.gate import Limits, clean

FILES = Path(__file__).parent / "fixtures"
OURS, EMPTY, OTHER = ((FILES / f"box_{name}.gcode").read_text()
                      for name in ("our_start", "empty_boxes", "other_start"))
HEIGHT = 133.36
FIRST, LAST = "G1 X59.282 Y59.282\n", "G1 E2.70382 F1800\n"
OUR_END = O.END.partition("\n")[2]


def add(text, height=HEIGHT):
    lines = text.splitlines(keepends=True)
    new, own = O.add_own(lines, height)
    assert own.added or new is lines                    # untouched, whatever the reason
    assert not (own.added and own.refusal)
    return new, own


def commands(lines):
    return [command for command in map(clean, lines) if command]


def sent(lines):
    """As printjob.load() goes on with them."""
    lines, height = use_current(lines, HEIGHT, Limits().usual_z_bottom)
    assert not height.left_alone, height.text
    lines, early = raise_early(lines)
    assert early
    return lines


def refused(text, *words):
    _, own = add(text)
    assert own.refusal and all(word in own.refusal for word in words), own.refusal
    assert own.in_file(7) == 7
    return own.refusal


def change(text, *swaps):
    for old, new in swaps:
        assert old in text, old
        text = text.replace(old, new)
    return text


# ---- added -------------------------------------------------------------------------
def test_the_same_commands_as_with_our_start_in_the_slicer():
    new, own = add(EMPTY)
    assert own.added
    ours = OURS.replace("G92 Z133.36", f"G92 Z{HEIGHT}")
    assert commands(sent(new)) == commands(sent(ours.splitlines(keepends=True)))
    assert len(commands(new)) > 500


def test_the_text_is_the_same_as_in_the_slicer_profile():
    """So that they cannot drift apart."""
    settings = dict(line.split(" = ", 1) for line in bed_height._finished_profile(HEIGHT).splitlines()
                    if " = " in line)
    for key, text in (("start_gcode", O.START), ("end_gcode", O.END)):
        text = text.format(bed="[first_layer_bed_temperature]", nozzle="[first_layer_temperature]",
                           height=HEIGHT)
        assert commands(settings[key].split("\\n")) == commands(text.splitlines())


def test_the_check_accepts_it_and_knows_the_start_line():
    new, _ = add(EMPTY, 134.1)
    result = check_lines(new, "PLA")
    assert result.ok and not result.warnings
    ours = check_lines(OURS.replace("G92 Z133.36", "G92 Z134.1").splitlines(keepends=True), "PLA")
    assert (result.summary.size, result.summary.nozzle_temps) == \
        (ours.summary.size, ours.summary.nozzle_temps)
    extra = result.part.PER_LINE - 1
    assert result.part.lines[extra] == 1                # not drawn as the part


def test_the_height_the_app_goes_by():
    for height, text in ((133.4, "G92 Z133.40"), (134.1, "G92 Z134.10")):
        assert text in commands(add(EMPTY, height)[0])


def test_the_files_own_temperatures():
    new, own = add(change(EMPTY, ("S190", "S205"), ("S50", "S55")))
    assert own.added
    heating = [command for command in commands(new) if re.match("M1[049][049]", command)]
    assert heating == ["M140 S55", "M104 S205", "M190 S55", "M109 S205", "M104 S0", "M140 S0"]


@pytest.mark.parametrize("swap, part, limit", [(("S190", "S240"), "nozzle", "210"),
                                               (("S50", "S80"), "bed", "60")])
def test_too_hot_is_still_refused_and_points_to_the_file(swap, part, limit):
    text = change(EMPTY, swap)
    new, own = add(text)
    first = check_lines(new, "PLA").refusals[0]
    assert f"the {part} limit is {limit} C" in first.message
    assert swap[1] in text.splitlines()[own.in_file(first.line) - 1]


def test_off_the_bed_and_too_tall_are_still_refused():
    for swap, words in ((("G1 X59.282 Y59.282", "G1 X159 Y59.282"), "off the bed"),
                        (("G1 Z.9 F3000", "G1 Z135 F3000"), "too tall")):
        new, own = add(change(EMPTY, swap))
        assert own.added and words in check_lines(new, "PLA").text()


def test_every_line_knows_where_it_came_from():
    new, own = add(EMPTY)
    lines = EMPTY.splitlines(keepends=True)
    assert len(own.origin) == len(new)
    same = [(at, own.in_file(at)) for at in range(1, len(new) + 1) if own.in_file(at)]
    assert sum(new[at - 1] == lines[there - 1] for at, there in same) == len(lines) - 3
    assert own.in_file(len(new)) is None is own.in_file(None)


def test_counting_filament_line_by_line_is_kept():
    text = change(EMPTY, ("M82 ; use absolute distances for extrusion\n", "M83\n"))
    text = re.sub(r"(X\S+ Y\S+) E\S+", r"\1 E.05", text)
    new, own = add(text)
    sending = commands(new)
    assert own.added and sending.index("M82") < sending.index("G1 Y80 E5.3 F600") < sending.index("M83")
    assert check_lines(new, "PLA").ok


def test_an_end_that_only_turns_things_off_or_lifts_is_no_end():
    for tail in ("", "M104 S0\nM140 S0\nM107\n", "G1 Z1.6 F3000\n", "M106 S0\nM105\n; bye",
                 "M106 S132.6\n"):
        new, own = add(EMPTY + tail)
        assert own.added and commands(new)[-9:] == commands(O.END.splitlines())


@pytest.mark.parametrize("step", ["G1 X66.8 Y74.4 F3000", "G1 X66.8", "G0 Y74.4 F3000",
                                  "G1 X67 Y74.6\nG1 X66.8 Y74.4"])
def test_the_little_step_after_an_outside_wall_is_no_end(step):
    """PrusaSlicer writes it by itself when a print ends on an outside wall."""
    text = change(EMPTY, (LAST, f"{step}\n{LAST}"))
    new, own = add(text)
    assert own.added and commands(new)[-9:] == commands(O.END.splitlines())
    assert set(step.split("\n")) <= set(commands(new))
    body, _, _ = OURS.partition("; Vector 3 end")
    refused(change(body, (LAST, f"{step}\n{LAST}")), "has its own start but no end.")


@pytest.mark.parametrize("park", [
    "G1 X5 Y130 F3000", "G1 X60", "G0 Y80 F3000", "G1 X66 Y74\nG1 X65 Y74\nG1 X64 Y74",
    "G91\nG1 X-.5 Y-.5", "G1 X66.8 Y74.4 Z20"])
def test_parking_the_head_is_an_end(park):
    refused(change(EMPTY, (LAST, f"{LAST}{park}\n")), "has its own end but no start.")


def test_a_little_step_is_not_measured_after_moves_by_so_much():
    text = change(EMPTY, (LAST, f"G1 X66.8 Y74.4\n{LAST}"), ("G1 Z.9 F3000\n", "G91\nG90\nG1 Z.9 F3000\n"))
    refused(text, "has its own end but no start.")


def test_a_file_without_line_types():
    bare = "\n".join(commands(EMPTY.splitlines()))
    new, own = add(bare)
    assert own.added and not any("TYPE" in line for line in new)
    assert commands(new) == commands(add(EMPTY)[0])


# ---- not added -----------------------------------------------------------------------
@pytest.mark.parametrize("text", [
    OURS, OURS.replace("G92 Z133.36", "G92 Z131"), OURS.replace("G92 Z133.36", "G92 Z60"),
    OURS.replace("G92 Z133.36", f"G92 Z{bed_height.UNFILLED}"),
    (FILES / "cube_first_print.gcode").read_text(), "", "G28\nM84\n", "; nothing\n"],
    ids=["ours", "ours with an old height", "ours with an odd height", "the empty template",
         "the first cube", "no text", "no print", "no command"])
def test_left_to_the_check(text):
    _, own = add(text)
    assert own == O.OwnStart()


def test_prusaslicers_standard_start():
    text = refused(OTHER, "made for another printer, and would print in the air above the bed.",
                   "choose your Vector 3 printer and slice again",
                   "They are under Printer Settings, Custom G-code.")
    assert text == O.OTHER_START.format(O.IN_THE_AIR) + O.IN_PRUSASLICER


@pytest.mark.parametrize("start", [
    "G29", "M201 X500 Y500", "M104 S190 T0", "G91", "G20", "G92 X0 Y0", "G92", "G28 X Y", "M420 S1",
    "G92 Z0", "G1 Z15 F5000", "G1 E20 F200", "T0"])
def test_another_start_that_may_not_be_safe(start):
    text = change(EMPTY, (FIRST, f"{start}\n{FIRST}"))
    assert "in the air" not in refused(text, "another printer, and may not start safely on this one.")


@pytest.mark.parametrize("odd", ["G28", "G28 X Y", "G92 Z0.6", "G92 X0"])
def test_finding_the_bed_again_in_the_middle(odd):
    refused(change(EMPTY, ("G1 Z.9 F3000\n", f"{odd}\nG1 Z.9 F3000\n")), "may not start safely")


SET = "G92 Z133.36"


@pytest.mark.parametrize("line, instead", [
    ("G28", f"{SET}\nG28"), (SET, "G92"), (SET, "G92 Z"), (SET, "G92 X0 Y0"), (SET, f"{SET}\nG28"),
    (SET, f"{SET}\nG28 Z"), (SET, f"{SET}\nG28 X Y Z"),
    ("G1 Y80 E5.3 F600", "G1 Y80 E5.3 F600\nG28\nG1 Z0.3 F150")],
    ids=["before homing", "bare", "no number", "not Z", "homed again", "Z again", "all again",
         "after the start line"])
def test_finding_the_bed_throws_the_height_away(line, instead):
    text, times = re.subn(rf"^{line}\b.*$", instead, OURS, count=1, flags=re.M)
    if line == "G28":
        text = text.replace(f"\n{SET} ", "\n; ")
    assert times
    refused(text, "in the air above the bed")


def test_a_height_set_again_after_finding_the_bed_again():
    for again in (f"G28\n{SET}\n", f"G28 X Y\n{SET}\n", "G28 X\n"):
        _, own = add(re.sub(rf"^{SET}\b.*\n", f"{SET}\n{again}", OURS, count=1, flags=re.M))
        assert own == O.OwnStart()
    _, own = add(OURS + "G28\n")                        # nothing is printed after it
    assert own == O.OwnStart()


def test_a_height_set_only_after_the_print_has_begun():
    refused(change(OTHER, ("G1 Z.9 F3000\n", "G92 Z0.6\nG1 Z.9 F3000\n")), "in the air above the bed")


def test_only_one_box_empty():
    refused(EMPTY + OUR_END, "has its own end but no start.", "Empty both", "Custom G-code.")
    refused(EMPTY + "G28 X0\nM84\n", "has its own end but no start.")
    assert OURS.count(OUR_END) == 0                     # its lines have remarks in the profile
    body, _, _ = OURS.partition("; Vector 3 end")
    refused(body, "has its own start but no end.", "Empty both")


def test_only_prusaslicer_has_that_menu():
    assert "Printer Settings" not in refused(change(OTHER, ("PrusaSlicer", "Cura")), "another printer")


@pytest.mark.parametrize("line, words", [
    ("M190 S50 ; set bed temperature.*\n", ("how warm the bed", "50 °C for PLA")),
    ("M1(04|09) S190 ; set temperature.*\n", ("how hot the nozzle", "190 °C for PLA"))])
@pytest.mark.parametrize("instead", ["", "zero"])
def test_no_temperature(line, words, instead):
    zero = "M190 S0\n" if "bed" in line else "M104 S0\n"
    text, times = re.subn(line, zero if instead else "", EMPTY)
    assert times
    refused(text, *words)


def test_two_temperatures():
    refused(change(EMPTY, ("M104 S190", "M104 S150")), "two nozzle temperatures", "Set one in your slicer")
    refused(EMPTY.replace("M190 S50", "M140 S40\nM190 S50"), "two bed temperatures")


# ---- the whole way: read, checked and printed ------------------------------------------
SMALL = "M190 S50\nM104 S190\nG21\nG90\nM82\nM109 S190\nG92 E0\nG1 Z0.3 F3000\n" + BODY


@pytest.fixture
def limits(files):  # noqa: F811
    made = Limits()
    bed_height.save(HEIGHT, made.usual_z_bottom)
    bed_height.use(made)
    return made


def load(tmp_path, text, limits=None):
    path = tmp_path / "box.gcode"
    path.write_text(text)
    return P.load(path, "PLA", limits)


def test_the_app_prepares_the_same_print(tmp_path, limits):
    """Every command and every wait, in order, with the moves up and the late nozzle."""
    ours, empty = (load(tmp_path, text, limits) for text in (OURS, EMPTY))
    assert empty.check.ok and not empty.check.warnings and len(empty.steps) > 500
    assert [step[1:] for step in empty.steps] == [step[1:] for step in ours.steps]
    assert empty.height.text == f"{O.ADDED} Bed height: 133.36 mm." and not empty.height.left_alone
    assert O.ADDED not in ours.height.text


def test_an_old_height_in_our_own_start_is_still_brought_up_to_date(tmp_path, limits):
    old, now = (load(tmp_path, change(OURS, ("G92 Z133.36", f"G92 Z{height}")), limits)
                for height in (133.9, HEIGHT))
    assert old.check.ok and old.height.replaced
    assert [step.command for step in old.steps] == [step.command for step in now.steps]


def test_without_a_measured_height_it_says_what_is_used(tmp_path):
    job = load(tmp_path, EMPTY)
    assert job.check.ok and f"G92 Z{Limits().z_bottom:.2f}" in [step.command for step in job.steps]
    assert O.ADDED in job.height.text and "needs the paper test first" in job.height.text
    assert "uses a typical one" in job.height.text
    assert "height in the file" not in job.height.text              # it has none


@pytest.mark.parametrize("measured", (True, False), ids=("real", "practice"))
def test_only_our_own_refusal_is_shown(tmp_path, request, measured):
    limits = request.getfixturevalue("limits") if measured else None
    for text, words in ((OTHER, "in the air above the bed"), (EMPTY + OUR_END, "own end but no start"),
                        (change(OTHER, ("S190", "S250")), "in the air above the bed")):
        job = load(tmp_path, text, limits)
        assert not job.check.ok and not job.steps and not job.height.text
        assert not job.check.warnings and not job.check.hidden_refusals
        only, = job.check.refusals
        assert words in only.message and only.line is None


def test_findings_point_to_the_line_in_the_persons_own_file(tmp_path, limits):
    for swap, words in (((FIRST, "G1 X159 Y59.282\n"), "off the bed"), (("S190", "S240"), "210 C")):
        text = change(EMPTY, swap)
        found = load(tmp_path, text, limits).check.refusals[0]
        assert words in found.message
        assert swap[1].strip() in text.splitlines()[found.line - 1]
    text = change(EMPTY, ("G1 Z.9 F3000\n", "G1 Z.9 F3000\nM0\n"))
    found = load(tmp_path, text, limits).check.refusals[0]
    assert text.splitlines()[found.line - 1] == "M0" == found.command


def test_a_print_with_the_apps_start_and_end(tmp_path, port, boss):
    job = job_from(tmp_path, SMALL)
    assert O.ADDED in job.height.text
    assert Running(boss, job).wait().kind == P.FINISHED
    printer = port.printer
    assert is_off(port) and not printer.motors_on and printer.actual["Z"] == BED_BOTTOM
    assert printer.frame_hits == 0 and printer.bed_crash_mm == 0
    ran = carried_out(printer)
    sending = [step.command for step in job.steps if step.command]
    assert ran[len(P.PRELUDE):len(P.PRELUDE) + len(sending)] == sending
    assert ran.count("G28") == 1 and ran.index("G28") < ran.index("G1 Y80 E5.3 F600")


@in_every_phase
def test_stop(tmp_path, port, boss, place):
    running = Running(boss, job_from(tmp_path, SMALL))
    place(port, running)
    assert boss.stop().heaters_off
    assert running.wait().kind == P.STOPPED and is_off(port)


@in_every_phase
def test_cancel(tmp_path, port, boss, place):
    port.printer.bed.temp, port.printer.nozzle.temp = 35, 120
    running = Running(boss, job_from(tmp_path, SMALL))
    place(port, running)
    running.run.cancel()
    ending = running.wait()
    assert ending.kind == P.CANCELLED and ending.heaters_off and is_off(port)
    assert port.printer.actual["Z"] == BED_BOTTOM and port.printer.bed_crash_mm == 0
