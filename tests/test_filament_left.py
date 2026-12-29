"""The estimate of the filament left: only what was used comes off, and no fault gets out."""
import errno
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from vector3 import chosen, filecheck
from vector3 import filament_left as F

METRE = 2.9826                  # grams of 1.75 mm PLA in 1 m


def names():
    return sorted(each.name for each in chosen.SETTINGS.iterdir())


def test_with_no_spool_entered_it_is_not_known_and_never_0():
    assert F.read() == F.NOT_KNOWN and F.read().grams is None and F.read().mm is None
    assert F.used(5000)                                 # a print without a spool entered
    assert F.read() == F.NOT_KNOWN
    assert not F.FILE.exists()


def test_a_finished_print_a_part_of_one_and_a_loading_take_off_only_what_was_used():
    assert F.new_spool(100)
    assert F.read().grams == 100 and F.read().size == 100
    for mm, left in (10_000, 100 - 10 * METRE), (3_500, 100 - 13.5 * METRE), \
            (50, 100 - 13.55 * METRE), (0, 100 - 13.55 * METRE):
        assert F.used(mm)
        assert F.read().grams == pytest.approx(left, abs=0.001)
    assert F.read().size == 100


def test_a_whole_spool_is_as_long_as_it_should_be():
    F.new_spool(100)
    assert F.read().mm == pytest.approx(33_528, abs=2)
    F.used(F.read().mm)
    assert F.read().grams == pytest.approx(0, abs=1e-6)


def test_it_weighs_filament_as_the_file_check_does(tmp_path):
    file = tmp_path / "x.gcode"
    file.write_text("M104 S190\nG28\nG92 E0\nG1 X50 Y50 Z0.3 E1000 F1000\n")
    summary = filecheck.check_file(file, "PLA").summary
    F.new_spool(100)
    F.used(summary.filament_mm)
    assert summary.filament_mm and 100 - F.read().grams == pytest.approx(summary.filament_grams)


def test_many_small_loadings_add_up():
    F.new_spool(100)
    for _ in range(200):
        F.used(5)
    assert F.read().grams == pytest.approx(100 - METRE, abs=0.001)


def test_the_person_can_correct_it_up_or_down_and_it_survives_a_restart():
    F.new_spool(100)
    F.used(10_000)
    for grams in 90, 12.5:
        assert F.correct(grams) and F.read().grams == grams
    show = "from vector3 import filament_left as F; print(repr(tuple(F.read())))"
    said = subprocess.run([sys.executable, "-c", show], cwd=Path(__file__).parents[1],
                          capture_output=True, text=True, check=True).stdout
    assert eval(said) == tuple(F.read()) and eval(said)[0] == 12.5 and eval(said)[2] == 100


def test_what_is_left_can_be_entered_without_the_size_of_the_spool():
    assert F.correct(40)
    assert F.read().grams == 40 and F.read().size is None
    assert F.used(1000) and F.read().grams == pytest.approx(40 - METRE, abs=0.001)


def test_a_new_spool_starts_again():
    F.new_spool(100)
    F.used(20_000)
    assert F.new_spool(250) and F.read().grams == 250 and F.read().size == 250


def test_more_used_than_was_left_is_0_and_can_be_corrected():
    F.new_spool(5)
    assert F.used(10_000)
    assert F.read().grams == 0 and F.read().mm == 0
    assert F.correct(8) and F.read().grams == 8


WRONG = [None, "50", -1, float("nan"), float("inf"), True, [], 10 ** 400]


@pytest.mark.parametrize("wrong", WRONG, ids=[str(each)[:8] for each in WRONG])
def test_amounts_that_make_no_sense_change_nothing(wrong):
    for do in F.new_spool, F.used, F.correct:
        assert not do(wrong)
    assert F.read() == F.NOT_KNOWN and not F.FILE.exists()
    F.new_spool(100)
    for do in F.new_spool, F.used, F.correct:
        assert not do(wrong)
    assert F.read().grams == 100


def test_an_empty_spool_or_an_unknown_plastic_is_no_new_spool():
    assert not F.new_spool(0) and not F.new_spool(100, "PETG") and not F.new_spool(100, None)
    assert F.read() == F.NOT_KNOWN


GOOD = {"grams": 50, "size": 100, "plastic": "PLA"}
DAMAGE = [b"", b'{"grams": 50, "si', bytes(300), b"\xff\xfe", b"[]", b"7", b"null", b"{}",
          b"[" * 200_000, *(json.dumps({**GOOD, key: value}).encode() for key, value in [
              ("grams", None), ("grams", -1), ("grams", "50"), ("grams", float("nan")),
              ("grams", 10 ** 400), ("size", "big"), ("plastic", "wood"), ("plastic", [])])]


@pytest.mark.parametrize("data", DAMAGE, ids=[str(each[:40]) for each in DAMAGE])
def test_a_damaged_file_is_put_aside_and_then_it_is_not_known(data):
    F.new_spool(100)
    F.FILE.write_bytes(data)
    assert F.read() == F.NOT_KNOWN
    assert names() == ["filament.json.damaged"]
    assert (chosen.SETTINGS / "filament.json.damaged").read_bytes() == data
    assert F.correct(70) and F.read().grams == 70


@pytest.mark.parametrize("do", [F.new_spool, F.used, F.correct])
def test_nothing_writes_over_a_damaged_file(do):
    F.new_spool(100)
    for number in 1, 2:
        F.FILE.write_bytes(b"broken %d" % number)
        assert do(30)
    assert (chosen.SETTINGS / "filament.json.damaged").read_bytes() == b"broken 1"
    assert (chosen.SETTINGS / "filament.json.2.damaged").read_bytes() == b"broken 2"
    assert F.read().grams == (None if do is F.used else 30)


def test_a_folder_that_cannot_be_written():
    F.new_spool(100)
    chosen.SETTINGS.chmod(0o500)
    try:
        assert not F.used(1000) and not F.correct(5) and not F.new_spool(200)
        assert F.read().grams == 100
        F.FILE.write_bytes(b"broken")
        assert F.read() == F.NOT_KNOWN and not F.correct(5)
        assert F.FILE.read_bytes() == b"broken"
    finally:
        chosen.SETTINGS.chmod(0o700)


def test_a_file_that_may_not_be_read_is_left_as_it_is():
    F.new_spool(100)
    F.FILE.chmod(0)
    assert F.read() == F.NOT_KNOWN
    assert not F.used(1000) and not F.correct(5) and not F.new_spool(200)
    F.FILE.chmod(0o600)
    assert F.read().grams == 100


@pytest.mark.parametrize("failing", ["fsync", "replace"])
def test_a_full_disk_keeps_the_last_amount(monkeypatch, failing):
    F.new_spool(100)

    def full(*_):
        raise OSError(errno.ENOSPC, "No space left on device")
    monkeypatch.setattr(os, failing, full)
    assert not F.used(1000) and not F.correct(5)
    assert F.read().grams == 100 and names() == ["filament.json"]


def test_a_file_where_the_settings_folder_should_be():
    chosen.SETTINGS.write_text("in the way")
    try:
        assert not F.new_spool(100) and F.read() == F.NOT_KNOWN
    finally:
        chosen.SETTINGS.unlink()


def test_two_things_used_at_the_same_moment_both_come_off():
    F.new_spool(100)
    with ThreadPoolExecutor(8) as pool:
        assert all(pool.map(F.used, [100] * 50))
    assert F.read().grams == pytest.approx(100 - 5 * METRE, abs=0.001)
