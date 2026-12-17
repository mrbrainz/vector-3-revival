"""Where the measured bed height is kept. Only ever on temporary copies."""
import os
import shutil
from pathlib import Path

import pytest

from vector3 import bed_height
from vector3.filecheck import check_file
from vector3.gate import Gate, Limits, Refused

ROOT = Path(__file__).resolve().parents[1]
CUBE = ROOT / "tests" / "fixtures" / "cube_first_print.gcode"


@pytest.fixture
def files(tmp_path, monkeypatch):
    profile = tmp_path / "printer" / "profile.ini"
    profile.parent.mkdir()
    shutil.copy(bed_height.PROFILE, profile)      # conftest.py made it: the usual height
    monkeypatch.setattr(bed_height, "HEIGHT_FILE", tmp_path / "settings" / "measured_height.toml")
    monkeypatch.setattr(bed_height, "PRACTICE", tmp_path / "settings" / "practice")
    monkeypatch.setattr(bed_height, "PROFILE", profile)
    return profile


def test_tests_never_see_the_real_settings():
    assert "vector3-test-settings-" in str(bed_height.HEIGHT_FILE)
    assert Limits().z_bottom == Limits().usual_z_bottom


def test_gate_file_check_and_profile_all_agree(files):
    before = files.read_text()
    bed_height.save(133.95, 134.1)
    assert Limits().z_bottom == Gate().limits.z_bottom == bed_height.in_profile() == 133.95
    # Only the G92 part of the start code changed.
    assert before.count("\n") == files.read_text().count("\n")
    changed = [(a, b) for a, b in zip(before.splitlines(), files.read_text().splitlines()) if a != b]
    assert len(changed) == 1
    old, new = (line.split("\\n") for line in changed[0])
    assert [b.split(" ;")[0] for a, b in zip(old, new) if a != b] == ["G92 Z133.95"]
    assert len(old) == len(new)
    # A file sliced earlier is now pointed out, and a new one is not.
    assert any("out of date" in str(w) for w in check_file(CUBE, "PLA").warnings)
    fresh = files.parent / "new.gcode"
    fresh.write_text(CUBE.read_text().replace("G92 Z134.1", "G92 Z133.95"))
    assert not any("bed height" in str(w) for w in check_file(fresh, "PLA").warnings)


def test_a_lower_limit_for_the_gate_is_used_at_once(files):
    bed_height.save(133.9, 134.1)
    gate = Gate()
    gate.sending("G28")
    gate.check("G1 Z-13.9 F150")
    with pytest.raises(Refused):
        gate.check("G1 Z-14.1 F150")


@pytest.mark.parametrize("height", [135.2, 129.0, 0, -134.1, float("nan"), float("inf"), "134.1", None, True])
def test_unlikely_heights_are_refused(files, height):
    before = files.read_text()
    with pytest.raises(bed_height.HeightProblem):
        bed_height.save(height, 134.1)
    assert files.read_text() == before and not bed_height.HEIGHT_FILE.exists()


@pytest.mark.parametrize("text", ["", "z_bottom = 140", "z_bottom = nan", "rubbish", "z_bottom = '134'"])
def test_a_damaged_height_file_is_never_guessed_around(files, text):
    bed_height.HEIGHT_FILE.parent.mkdir()
    bed_height.HEIGHT_FILE.write_text(text)
    with pytest.raises(bed_height.HeightProblem, match="paper test again"):
        Limits()


@pytest.mark.parametrize("bad", ["", "start_gcode = G28\\nG1 Z5\n",
                                 "start_gcode = G28\\nG92 Z134.1\\nG1\nstart_gcode = G28\\nG92 Z1\\nG1\n"])
def test_nothing_is_saved_if_the_profile_is_not_understood(files, bad):
    files.write_text(bad)
    with pytest.raises(bed_height.HeightProblem):
        bed_height.save(134.0, 134.1)
    assert files.read_text() == bad and not bed_height.HEIGHT_FILE.exists()
    assert bed_height.in_profile() is None


@pytest.mark.parametrize("dies_at", [1, 2])
def test_dying_part_way_leaves_whole_files(files, monkeypatch, dies_at):
    """The first write is the height, the second the profile."""
    bed_height.save(134.0, 134.1)
    old = files.read_text()
    real, calls = os.replace, []

    def dies(*args):
        calls.append(args)
        if len(calls) == dies_at:
            raise KeyboardInterrupt         # as sudden as a test can make it
        real(*args)
    monkeypatch.setattr(os, "replace", dies)
    with pytest.raises(KeyboardInterrupt):
        bed_height.save(133.8, 134.1)
    assert files.read_text() == old         # whole, and noticeably different
    assert Limits().z_bottom == (134.0 if dies_at == 1 else 133.8)
    assert [f.name for f in files.parent.iterdir()] == ["profile.ini"]


def test_practice_changes_nothing_real(files):
    before = files.read_text()
    bed_height.save_practice(133.9, 134.1)
    assert files.read_text() == before and Limits().z_bottom == 134.1
    assert "133.90" in (bed_height.PRACTICE / "measured_height.toml").read_text()
    assert bed_height.in_profile(bed_height.PRACTICE / "profile.ini") == 133.9


def test_saving_again_replaces_the_earlier_height(files):
    for height in (133.9, 134.25, 134.0):
        bed_height.save(height, 134.1)
        assert Limits().z_bottom == bed_height.in_profile() == height


# ---- fine-tuning after a print ---------------------------------------------
def test_higher_is_a_smaller_height_everywhere(files):
    bed_height.save(133.56, 134.1)
    assert bed_height.raised(134.1) == 0
    assert bed_height.nudge(0.1, 134.1) == 133.46
    assert Limits().z_bottom == bed_height.in_profile() == 133.46
    assert bed_height.raised(134.1) == 0.1
    assert bed_height.nudge(-0.1, 134.1) == 133.56 and bed_height.raised(134.1) == 0


def test_fine_tuning_stays_near_the_paper_test(files):
    bed_height.save(133.56, 134.1)
    for _ in range(5):
        bed_height.nudge(0.1, 134.1)
    with pytest.raises(bed_height.HeightProblem, match="paper test again"):
        bed_height.nudge(0.1, 134.1)
    assert Limits().z_bottom == bed_height.in_profile() == 133.06
    for _ in range(6):
        bed_height.nudge(-0.1, 134.1)
    with pytest.raises(bed_height.HeightProblem, match="paper test again"):
        bed_height.nudge(-0.1, 134.1)
    assert Limits().z_bottom == bed_height.in_profile() == 133.66
    bed_height.save(133.9, 134.1)               # a new paper test starts afresh
    assert bed_height.raised(134.1) == 0


def test_a_height_saved_before_fine_tuning_existed(files):
    bed_height.save(133.56, 134.1)
    bed_height.HEIGHT_FILE.write_text("z_bottom = 133.56\nmeasured = 2026-12-16\n")
    bed_height.nudge(0.1, 134.1)
    assert bed_height.raised(134.1) == 0.1
    assert "measured = 2026-12-16" in bed_height.HEIGHT_FILE.read_text()


def test_no_fine_tuning_without_a_paper_test(files):
    assert bed_height.raised(134.1) is None
    with pytest.raises(bed_height.HeightProblem, match="paper test first"):
        bed_height.nudge(0.1, 134.1)
    assert not bed_height.HEIGHT_FILE.exists() and bed_height.in_profile() == 134.1
