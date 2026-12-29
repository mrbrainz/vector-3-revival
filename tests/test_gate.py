"""The safety gate on its own, then against the pretend printer."""
import random

import pytest

from vector3.fake_printer import FakePrinter
from vector3.gate import LIMITS_FILE, Gate, Limits, Refused, clean


@pytest.fixture
def gate():
    g = Gate()
    g.choose_material("PLA")
    return g


def run(gate, *commands):
    for command in commands:
        gate.sending(command)


def refused(gate, command, because=None):
    before = gate.state
    with pytest.raises(Refused, match=because):
        gate.sending(command)
    assert gate.state == before


# ---- heat ------------------------------------------------------------------
def test_agreed_limits():
    limits = Limits()
    pla, abs_ = limits.materials["PLA"], limits.materials["ABS"]
    assert (pla.nozzle, pla.bed, pla.unlocked) == (210, 60, True)
    assert (abs_.nozzle, abs_.bed, abs_.unlocked) == (230, 80, True)


@pytest.mark.parametrize("good, bad", [("M104 S210", "M104 S211"), ("M109 S190", "M109 S210.1"),
                                       ("M140 S60", "M140 S61"), ("M190 S50", "M190 S600")])
def test_heat_limits(gate, good, bad):
    run(gate, good)
    refused(gate, bad, "too hot for PLA")


def test_no_heat_without_a_material_but_off_always_works():
    gate = Gate()
    refused(gate, "M104 S50", "Choose a material")
    run(gate, "M104 S0", "M140 S0")


def locked(tmp_path):
    """The limits with a plastic that is locked. None is now, but the lock must still work."""
    text = LIMITS_FILE.read_text()
    path = tmp_path / "locked.toml"
    path.write_text(text.replace("unlocked = true     #", "unlocked = false    #"))
    assert path.read_text() != text
    return Limits(path)


def test_a_locked_plastic_is_refused(tmp_path):
    gate = Gate(locked(tmp_path))
    gate.choose_material("PLA")
    with pytest.raises(Refused, match="locked"):
        gate.choose_material("ABS")
    assert gate.material.name == "PLA"


def test_pla_cannot_be_chosen_while_it_is_set_hotter_than_pla_may_be():
    gate = Gate()
    gate.choose_material("ABS")
    run(gate, "M104 S230")
    with pytest.raises(Refused, match="Turn the heat down"):
        gate.choose_material("PLA")


def test_a_typo_in_the_settings_is_caught(tmp_path):
    (tmp_path / "limits.toml").write_text(LIMITS_FILE.read_text().replace("= 210", "= 2100"))
    with pytest.raises(ValueError):
        Limits(tmp_path / "limits.toml")


# ---- commands --------------------------------------------------------------
@pytest.mark.parametrize("command", [
    "M500", "M502", "M92 Z100", "M303 S200", "M999", "G20", "G2 X1", "T0", "", "hello",
    "m104 S200", "M104", "M104 S", "M104 S-5", "M104 S100 S200", "M104S200", "M104 S2e2",
    "M104 S0x99", "M104 S200 M140 S60", "M104 S200\nM500", "M106 S300", "G1 X1E3",
    "G1 F0", "G4 S3600", "M110 N5", "M104 T0 S200", "N1 M104 S200*99"])
def test_refused_commands(gate, command):
    run(gate, "G28", "M104 S200")
    refused(gate, command)


def test_cleaning_lines():
    assert clean("G1  X5 ; note: M104 S999") == "G1 X5"
    assert clean("; only a comment") is None and clean("  \n") is None


# ---- moves -----------------------------------------------------------------
def test_nothing_moves_before_homing_except_the_bed_going_down(gate):
    for command in ("G1 X5", "G1 Y5", "G1 Z-1"):
        refused(gate, command, "Home the printer")
    run(gate, "G1 Z10 F150")
    refused(gate, "G1 Z5", "Home the printer")


def test_bed_never_goes_into_the_nozzle(gate):
    run(gate, "G28", "G92 Z134.1", "G1 Z0.3 F150", "G1 Z0")
    refused(gate, "G1 Z-0.1", "into the nozzle")
    run(gate, "G91")
    refused(gate, "G1 Z-0.05", "into the nozzle")


def test_unmeasured_height_keeps_the_bed_far_away(gate):
    gate.distrust()             # a port is opened...
    gate.unknown = ""           # ...and it is a Vector 3
    run(gate, "G28", "G1 X5 F3000", "G1 Z5.9 F150")     # 20 mm, by the guess
    refused(gate, "G1 Z5.8", "paper test first")
    run(gate, "G92 Z100", "G91")
    refused(gate, "G1 Z-0.1", "paper test first")       # nor by counting differently
    with gate.close_up(15):
        run(gate, "G1 Z-5")
        refused(gate, "G1 Z-0.1", "paper test first")   # only as far as it was let
    refused(gate, "G1 Z-0.1", "paper test first")
    run(gate, "G1 X5", "G1 Z3")                         # sideways and down are fine
    with gate.close_up(-9):
        refused(gate, "G1 Z-18.1", "into the nozzle")
    gate.limits.measured = True
    run(gate, "G1 Z-17.9")


def test_a_too_small_unmeasured_gap_in_the_settings_is_caught(tmp_path):
    text = LIMITS_FILE.read_text()
    assert "z_unmeasured = 20.0" in text
    (tmp_path / "limits.toml").write_text(text.replace("z_unmeasured = 20.0", "z_unmeasured = 2.0"))
    with pytest.raises(ValueError, match="z_unmeasured"):
        Limits(tmp_path / "limits.toml")


def test_without_the_height_correction_the_true_gap_still_counts(gate):
    run(gate, "G28", "G1 Z-14 F150")
    refused(gate, "G1 Z-14.2", "into the nozzle")


def test_renumbering_cannot_fool_it(gate):
    run(gate, "G28", "G92 Z20", "G1 Z-100 F150")        # true gap 14.1
    refused(gate, "G1 Z-115", "into the nozzle")


def test_sideways_move_that_would_raise_the_bed(gate):
    """Found by the random test: the firmware caps Z at 130 on every move."""
    run(gate, "G28", "G92 Z134.1", "G1 X5 F3000", "G1 Z5", "G92 Z200")
    refused(gate, "G1 X9", "into the nozzle")


def test_edges_of_the_bed(gate):
    run(gate, "G28", "G1 X140 Y140 F3000")
    for command in ("G1 X141", "G1 Y141", "G1 X-1"):
        refused(gate, command, "off the bed")


def test_motors_off_forgets_the_position(gate):
    run(gate, "G28", "G1 X5", "M84")
    refused(gate, "G1 X6", "Home the printer")


def test_feeding(gate):
    refused(gate, "G1 E5 F100", "before feeding")
    run(gate, "M104 S190", "G1 E5 F100", "M104 S0", "G1 E3")    # pulling back is fine
    run(gate, "M104 S190")
    refused(gate, "G1 E500", "too much")


# ---- height -----------------------------------------------------------------
def at_height(gate, *commands):
    run(gate, "G28", "G92 Z134.1", "M104 S190", "G1 Z0.3 F150", "G1 X10 E1 F900", *commands)


def test_printing_above_the_reachable_height(gate):
    at_height(gate, "G1 Z130", "G1 X20 E2", "G1 Z130.2", "G1 X10", "G1 E1.5", "G1 E2")
    refused(gate, "G1 X20 E3", "too tall")          # the height was asked for earlier
    refused(gate, "G1 Y20 Z130.4 E3", "too tall")   # and in the same move
    run(gate, "G92 E0", "G1 Z20")
    refused(gate, "G1 X20 Z131 E1", "too tall")
    run(gate, "G1 X20 E1")                          # fine again lower down


def test_reachable_height_without_the_correction_is_the_bottom_switch(gate):
    run(gate, "G28", "M104 S190", "G1 Z120", "G1 X5 E1", "G1 Z120.5")
    refused(gate, "G1 X9 E2", "too tall")
    run(gate, "G28 Z", "G1 X9 E2")


def test_printing_too_high_in_relative_steps(gate):
    at_height(gate, "G1 Z129.9", "G91", "G1 Z0.2")
    refused(gate, "G1 X1 E0.1", "too tall")


def test_printing_before_the_bed_is_brought_up(gate):
    run(gate, "G28", "G92 Z134.1", "M104 S190")
    refused(gate, "G1 X9 E1", "too tall")


def test_end_lift_near_the_top_still_passes(gate):
    at_height(gate, "G1 Z129", "G1 X20 E2", "M104 S0", "M140 S0", "G91", "G1 E-2 F1800",
              "G1 Z5 F150", "G90", "G1 X0 Y100 F3000", "G28 X Y", "M84")


def test_too_tall_file_is_refused_by_the_gate_alone(gate):
    tall = GOOD_FILE[:9] + ["G1 Z131 F150", "G1 X50 E9"] + GOOD_FILE[9:]
    assert [(n, text) for n, text, _ in gate.check_lines(tall)] == [(11, "G1 X50 E9")]


def test_heat_off_gets_through_after_a_too_tall_refusal(gate):
    at_height(gate, "M140 S50", "G1 Z131")
    refused(gate, "G1 X20 E3", "too tall")
    gate.stopped = True
    run(gate, "M104 S0", "M140 S0", "M84")
    assert not gate.state.heating


# ---- whole files -----------------------------------------------------------
GOOD_FILE = """; start
M140 S50
M104 S190
G28 ; home: all
G92 Z134.1
M109 S190
G1 X2 Y2 F3000
G1 Z0.3 F150
G1 X100 E8 F600

M104 S0
M140 S0
G91
G1 E-2 F1800
G1 Z5 F150
G90
G28 X Y
M84
""".splitlines()


def test_good_file_passes_and_leaves_the_gate_alone(gate):
    before = gate.state
    assert gate.check_lines(GOOD_FILE) == []
    assert gate.state == before


def test_bad_lines_are_found_with_their_numbers(gate):
    lines = list(GOOD_FILE)
    lines[2] = "M104 S245"
    lines[7] = "G1 Z-3 F150"
    found = gate.check_lines(lines)
    assert [(number, text) for number, text, _ in found][:2] == [(3, "M104 S245"), (8, "G1 Z-3 F150")]


# ---- the gate against the pretend printer ----------------------------------
def random_command(r):
    number = lambda low, high: f"{r.uniform(low, high):.2f}"
    axes = "".join(f" {a}{number(-60, 180)}" for a in "XYZ" if r.random() < 0.5)
    return r.choice([
        f"G1{axes} F3000", f"G1{axes} F3000", f"G1 Z{number(-30, 30)} F350",
        f"G1 Z{number(-1, 1)} F350", f"G92{axes}", "G90", "G91", "G28", "G28 Z", "G28 X",
        "M84", "M114", f"M104 S{r.randint(0, 400)}", f"M140 S{r.randint(0, 200)}"])


@pytest.mark.parametrize("seed", range(40))
def test_nothing_random_gets_past_it_and_does_damage(seed):
    r = random.Random(seed)
    gate, printer = Gate(), FakePrinter()
    gate.choose_material("PLA")
    printer.actual.update(X=r.uniform(0, 130), Y=r.uniform(0, 110), Z=r.uniform(0, 134))
    printer.advance(14)
    sent = stopped = 0
    for _ in range(1500):
        command = random_command(r)
        try:
            gate.sending(command)
        except Refused:
            stopped += 1
            continue
        sent += 1
        printer.feed((command + "\n").encode())
        printer.advance(0.2)
        while printer.busy:
            printer.advance(0.5)
        printer.take_output()
        assert printer.bed_crash_mm < 0.01, command
        assert printer.frame_hits == 0, command
        assert printer.nozzle.target <= 210 and printer.bed.target <= 60
    assert sent > 200 and stopped > 200
