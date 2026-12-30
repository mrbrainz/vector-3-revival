"""The estimate of the filament left: only what was used comes off, and no fault gets out."""
import errno
import itertools
import json
import os
import random
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from vector3 import chosen, filecheck
from vector3 import filament_left as F

METRE = 2.9826                  # grams of 1.75 mm PLA in 1 m
NOTHING = F.Left(plastic="PLA")
names_used = itertools.count()


def used(mm, plastic="PLA"):
    """One loading."""
    return F.count(f"loading {next(names_used)}", plastic, mm)


def new_spool(grams):
    return F.new_spool("PLA", grams)


def correct(grams):
    return F.correct("PLA", grams)


def forget_all():
    """What the app knows only while it is open."""
    F._missed.clear()
    F._now.clear()
    F._unmarked = None


@pytest.fixture(autouse=True)
def app_just_opened():
    forget_all()
    yield
    forget_all()        # a test may end in the middle of a print: the next file must not see that


def names():
    return sorted(each.name for each in chosen.SETTINGS.iterdir())


def test_with_no_spool_entered_it_is_not_known_and_never_0():
    assert F.read("PLA") == NOTHING and F.read("PLA").grams is None and F.read("PLA").mm is None
    assert used(5000)                                 # a print without a spool entered
    assert F.read("PLA") == NOTHING
    assert not F.FILE.exists()


def test_a_finished_print_a_part_of_one_and_a_loading_take_off_only_what_was_used():
    assert F.new_spool("PLA", 100)
    assert F.read("PLA").grams == 100 and F.read("PLA").size == 100
    for mm, left in (10_000, 100 - 10 * METRE), (3_500, 100 - 13.5 * METRE), \
            (50, 100 - 13.55 * METRE), (0, 100 - 13.55 * METRE):
        assert used(mm)
        assert F.read("PLA").grams == pytest.approx(left, abs=0.001)
    assert F.read("PLA").size == 100


def test_a_whole_spool_is_as_long_as_it_should_be():
    F.new_spool("PLA", 100)
    assert F.read("PLA").mm == pytest.approx(33_528, abs=2)
    used(F.read("PLA").mm)
    assert F.read("PLA").grams == pytest.approx(0, abs=1e-6)


def test_it_weighs_filament_as_the_file_check_does(tmp_path):
    file = tmp_path / "x.gcode"
    file.write_text("M104 S190\nG28\nG92 E0\nG1 X50 Y50 Z0.3 E1000 F1000\n")
    summary = filecheck.check_file(file, "PLA").summary
    F.new_spool("PLA", 100)
    used(summary.filament_mm)
    assert summary.filament_mm and 100 - F.read("PLA").grams == pytest.approx(summary.filament_grams)


def test_many_small_loadings_add_up():
    F.new_spool("PLA", 100)
    for _ in range(200):
        used(5)
    assert F.read("PLA").grams == pytest.approx(100 - METRE, abs=0.001)


def test_the_person_can_correct_it_up_or_down_and_it_survives_a_restart():
    F.new_spool("PLA", 100)
    used(10_000)
    for grams in 90, 12.5:
        assert F.correct("PLA", grams) and F.read("PLA").grams == grams
    show = "from vector3 import filament_left as F; print(repr(tuple(F.read('PLA'))))"
    said = subprocess.run([sys.executable, "-c", show], cwd=Path(__file__).parents[1],
                          capture_output=True, text=True, check=True).stdout
    assert eval(said) == tuple(F.read("PLA")) and eval(said)[0] == 12.5 and eval(said)[2] == 100


def test_what_is_left_can_be_entered_without_the_size_of_the_spool():
    assert F.correct("PLA", 40)
    assert F.read("PLA").grams == 40 and F.read("PLA").size is None
    assert used(1000) and F.read("PLA").grams == pytest.approx(40 - METRE, abs=0.001)


def test_a_new_spool_starts_again():
    F.new_spool("PLA", 100)
    used(20_000)
    assert F.new_spool("PLA", 250) and F.read("PLA").grams == 250 and F.read("PLA").size == 250


def test_more_used_than_was_left_is_0_and_can_be_corrected():
    F.new_spool("PLA", 5)
    assert used(10_000)
    assert F.read("PLA").grams == 0 and F.read("PLA").mm == 0
    assert F.correct("PLA", 8) and F.read("PLA").grams == 8


WRONG = [None, "50", -1, float("nan"), float("inf"), True, [], 10 ** 400]


@pytest.mark.parametrize("wrong", WRONG, ids=[str(each)[:8] for each in WRONG])
def test_amounts_that_make_no_sense_change_nothing(wrong):
    for do in new_spool, used, correct:
        assert not do(wrong)
    assert F.read("PLA") == NOTHING and not F.FILE.exists()
    F.new_spool("PLA", 100)
    for do in new_spool, used, correct:
        assert not do(wrong)
    assert F.read("PLA").grams == 100


def test_an_empty_spool_or_an_unknown_plastic_is_no_new_spool():
    assert not F.new_spool("PLA", 0) and not F.new_spool("PETG", 100) and not F.new_spool(None, 100)
    assert F.read("PLA") == NOTHING


GOOD = {"grams": 50, "size": 100, "too_high": ""}


def in_a_file(**other):
    return json.dumps({"spools": {"PLA": {**GOOD, **other}}, "going": None, "counted": []}).encode()


DAMAGE = [b"", b'{"grams": 50, "si', bytes(300), b"\xff\xfe", b"[]", b"7", b"null", b"{}",
          b"[" * 200_000, *(in_a_file(**{key: value}) for key, value in [
              ("grams", None), ("grams", -1), ("grams", "50"), ("grams", float("nan")),
              ("grams", 10 ** 400), ("size", "big"), ("too_high", "perhaps"), ("too_high", [])])]


@pytest.mark.parametrize("data", DAMAGE, ids=[str(each[:40]) for each in DAMAGE])
def test_a_damaged_file_is_put_aside_and_then_it_is_not_known(data):
    F.new_spool("PLA", 100)
    F.FILE.write_bytes(data)
    assert F.read("PLA") == NOTHING
    assert names() == ["filament.json.damaged"]
    assert (chosen.SETTINGS / "filament.json.damaged").read_bytes() == data
    assert F.correct("PLA", 70) and F.read("PLA").grams == 70


@pytest.mark.parametrize("do", [new_spool, used, correct])
def test_nothing_writes_over_a_damaged_file(do):
    F.new_spool("PLA", 100)
    for number in 1, 2:
        F.FILE.write_bytes(b"broken %d" % number)
        assert do(30)
    assert (chosen.SETTINGS / "filament.json.damaged").read_bytes() == b"broken 1"
    assert (chosen.SETTINGS / "filament.json.2.damaged").read_bytes() == b"broken 2"
    assert F.read("PLA").grams == (None if do is used else 30)


def test_a_folder_that_cannot_be_written():
    F.new_spool("PLA", 100)
    chosen.SETTINGS.chmod(0o500)
    try:
        assert not used(1000) and not F.correct("PLA", 5) and not F.new_spool("PLA", 200)
        assert F.read("PLA").grams == 100
        F.FILE.write_bytes(b"broken")
        assert F.read("PLA") == NOTHING and not F.correct("PLA", 5)
        assert F.FILE.read_bytes() == b"broken"
    finally:
        chosen.SETTINGS.chmod(0o700)


def test_a_file_that_may_not_be_read_is_left_as_it_is():
    F.new_spool("PLA", 100)
    F.FILE.chmod(0)
    assert F.read("PLA") == NOTHING
    assert not used(1000) and not F.correct("PLA", 5) and not F.new_spool("PLA", 200)
    F.FILE.chmod(0o600)
    assert F.read("PLA").grams == 100


@pytest.mark.parametrize("failing", ["fsync", "replace"])
def test_a_full_disk_keeps_the_last_amount(monkeypatch, failing):
    F.new_spool("PLA", 100)

    def full(*_):
        raise OSError(errno.ENOSPC, "No space left on device")
    monkeypatch.setattr(os, failing, full)
    assert not used(1000) and not F.correct("PLA", 5)
    assert F.read("PLA").grams == 100 and F.read("PLA").too_high == F.NOT_COUNTED
    assert len(names()) == 1                            # nothing half written is left there


def test_a_file_where_the_settings_folder_should_be():
    chosen.SETTINGS.write_text("in the way")
    try:
        assert not F.new_spool("PLA", 100) and F.read("PLA") == NOTHING
    finally:
        chosen.SETTINGS.unlink()


def test_two_things_used_at_the_same_moment_both_come_off():
    F.new_spool("PLA", 100)
    with ThreadPoolExecutor(8) as pool:
        assert all(pool.map(used, [100] * 50))
    assert F.read("PLA").grams == pytest.approx(100 - 5 * METRE, abs=0.001)


# ---- each print once ---------------------------------------------------------------------------
def test_the_same_print_comes_off_once_also_after_a_restart():
    F.new_spool("PLA", 100)
    assert F.begin("cube", "PLA")
    for _ in range(3):
        assert F.count("cube", "PLA", 10_000)
    program = ("from vector3 import filament_left as F; F.look_back(); F.count('cube', 'PLA', 10_000); "
               "print(F.read('PLA').grams, repr(F.read('PLA').too_high))")
    said = subprocess.run([sys.executable, "-c", program], cwd=Path(__file__).parents[1], capture_output=True,
                          text=True, check=True).stdout.split()
    assert float(said[0]) == pytest.approx(100 - 10 * METRE, abs=0.001) and said[1] == "''"


def test_pla_and_abs_each_keep_their_own():
    F.new_spool("PLA", 100)
    F.new_spool("ABS", 250)
    used(10_000, "ABS")
    assert F.read("PLA").grams == 100
    assert F.read("ABS").grams == pytest.approx(250 - 10 * METRE * 1.04 / 1.24, abs=0.001)
    used(1000)
    assert F.read("PLA").grams == pytest.approx(100 - METRE, abs=0.001)
    assert F.forget("ABS") and F.read("ABS") == F.Left(plastic="ABS") and F.read("PLA").grams < 100


@pytest.mark.parametrize("amount, right", [(0.9, False), (1, True), (5000, True), (5001, False)])
def test_what_a_person_can_enter(amount, right):
    assert F.new_spool("PLA", amount) is F.correct("ABS", amount) is right


def test_nothing_can_be_entered_during_a_print():
    F.new_spool("PLA", 100)
    F.begin("cube", "PLA")
    assert not F.new_spool("PLA", 50) and not F.correct("PLA", 50) and not F.forget("PLA")
    assert not F.correct("ABS", 50)
    F.count("cube", "PLA", 0)
    assert F.read("PLA").grams == 100 and F.correct("PLA", 50)


def test_a_print_with_nothing_entered_does_not_come_off_a_later_spool():
    F.begin("cube", "PLA")
    F.count("cube", "PLA", 1000)
    F.new_spool("PLA", 100)
    F.count("cube", "PLA", 1000)
    assert F.read("PLA").grams == 100


# ---- when it may be too high ---------------------------------------------------------------------
def test_after_the_app_died_it_says_so_until_the_person_looks():
    F.new_spool("PLA", 100)
    F.new_spool("ABS", 100)
    F.begin("cube", "PLA")
    F.look_back()                                       # the app is opened again
    assert F.read("PLA").too_high == F.DIED and F.read("PLA").grams == 100 and not F.read("ABS").too_high
    F.begin("next", "PLA")
    F.count("next", "PLA", 1000)
    assert F.read("PLA").too_high == F.DIED and F.read("PLA").grams == pytest.approx(100 - METRE, abs=0.001)
    F.correct("PLA", 40)
    assert F.read("PLA").too_high == "" and F.read("PLA").size == 100
    F.look_back()
    assert F.read("PLA").too_high == ""


@pytest.mark.parametrize("again", ["restart", "count", "correct"])
def test_a_count_that_the_disk_refused(monkeypatch, again):
    F.new_spool("PLA", 100)
    F.begin("cube", "PLA")

    def full(*_):
        raise OSError(errno.ENOSPC, "No space left on device")
    with monkeypatch.context() as patched:
        patched.setattr(os, "fsync", full)
        assert not F.count("cube", "PLA", 1000)
        assert F.read("PLA").too_high == F.NOT_COUNTED and F.read("PLA").grams == 100
        assert not F.correct("PLA", 90) and F.read("PLA").too_high == F.NOT_COUNTED
    if again == "restart":
        F._missed.clear()
        F.look_back()
        assert F.read("PLA").too_high == F.DIED         # it knows no better, and still says it
    elif again == "count":
        F.begin("next", "PLA")
        F._missed.clear()                               # by now it is in the file
        F.count("next", "PLA", 1000)
        assert F.read("PLA").too_high == F.NOT_COUNTED
    else:                                               # in the same app, with no other print
        assert F.correct("PLA", 90) and F.read("PLA").too_high == ""
        F.look_back()
        assert F.read("PLA").too_high == ""


# ---- enough for a print? ---------------------------------------------------------------------------
@pytest.mark.parametrize("plastic", ["PLA", "ABS"])
def test_each_side_of_the_margin(plastic):
    F.new_spool(plastic, 100)
    left = F.read(plastic)
    edge = (100 - F.MARGIN) / F.grams(1, plastic)
    assert F.enough(left, edge - 1) == F.ENOUGH and F.enough(left, edge + 1) == F.CLOSE
    assert F.enough(left, left.mm - 1) == F.CLOSE and F.enough(left, left.mm + 1) == F.NOT_ENOUGH


def test_not_known_is_no_warning_and_too_high_is_never_enough():
    assert F.enough(F.read("PLA"), 1000) == F.CANNOT_TELL
    F.new_spool("PLA", 100)
    assert F.enough(F.read("PLA"), None) == F.CANNOT_TELL
    F.begin("cube", "PLA")
    F.look_back()
    assert F.enough(F.read("PLA"), 10) == F.CLOSE and F.enough(F.read("PLA"), 1e6) == F.NOT_ENOUGH


# ---- a disk that is full for longer --------------------------------------------------------------
@pytest.fixture
def disk(monkeypatch):
    """disk["full"] = True: nothing can be written, but a file can get another name."""
    state, real = {"full": False}, os.fsync

    def fsync(handle):
        if state["full"]:
            raise OSError(errno.ENOSPC, "No space left on device")
        real(handle)
    monkeypatch.setattr(os, "fsync", fsync)
    return state


def open_again():
    forget_all()
    F.look_back()


@pytest.mark.parametrize("ending", ["count", "died"])
@pytest.mark.parametrize("still_full", [False, True])
def test_a_disk_full_during_the_whole_print_and_then_a_new_start(disk, ending, still_full):
    """Shemp: the whole amount stood there again as if it were right."""
    F.new_spool("PLA", 100)
    F.new_spool("ABS", 100)
    disk["full"] = True
    F.begin("cube", "PLA")
    if ending == "count":
        assert not F.count("cube", "PLA", 20_000)
    disk["full"] = still_full
    for _ in range(2):
        open_again()
        assert F.read("PLA").grams == 100 and F.read("PLA").too_high == F.NOT_COUNTED
        assert F.enough(F.read("PLA"), 30_000) == F.CLOSE
        assert F.read("ABS").grams == 100 and not F.read("ABS").too_high
    disk["full"] = False
    assert F.correct("PLA", 40) and names() == ["filament.json"]
    open_again()
    assert F.read("PLA").grams == 40 and not F.read("PLA").too_high


def test_a_loading_that_the_disk_refused_is_known_after_a_new_start(disk):
    F.new_spool("PLA", 100)
    disk["full"] = True
    assert not used(1000)
    open_again()
    assert F.read("PLA").too_high == F.NOT_COUNTED


def test_room_again_before_the_print_ends_counts_it_as_always(disk):
    F.new_spool("PLA", 100)
    disk["full"] = True
    F.begin("cube", "PLA")
    disk["full"] = False
    assert F.count("cube", "PLA", 1000)
    assert F.read("PLA").grams == pytest.approx(100 - METRE, abs=0.001) and not F.read("PLA").too_high
    assert names() == ["filament.json"]


def test_an_older_file_that_is_still_there_does_not_count():
    F.new_spool("PLA", 100)
    F.correct("PLA", 40)
    F.FILE.with_name("filament.json.ABS+PLA.uncounted").write_text("{}")
    assert F.read("PLA").grams == 40 and not F.read("PLA").too_high


@pytest.mark.parametrize("seed", range(20))
def test_what_it_calls_right_is_right_whatever_the_disk_does(disk, seed):
    """Prints, loadings, corrections, deaths and new starts by chance, while the disk is full or not."""
    chance, true, going = random.Random(seed), {}, None

    def use(plastic, mm):
        true[plastic] = max(0, true.get(plastic, 0) - F.grams(mm, plastic))
    for step in range(400):
        plastic, mm = chance.choice(["PLA", "ABS"]), chance.uniform(0, 3000)
        do = chance.choice(["full", "room", "begin", "end", "end", "load", "say", "open", "forget"])
        if do in ("full", "room"):
            disk["full"] = do == "full"
        elif do == "begin" and not going:
            going = f"print {step}", plastic, mm
            F.begin(*going[:2])
        elif do == "end" and going:
            F.count(*going)
            use(*going[1:])
            going = None
        elif do == "load" and not going:
            used(mm, plastic)
            use(plastic, mm)
        elif do == "say":
            amount = chance.randint(50, 1000)
            if chance.choice([F.new_spool, F.correct])(plastic, amount):
                true[plastic] = amount
        elif do == "forget" and chance.random() < 0.2:
            F.forget(plastic)
        elif do == "open":                              # also in the middle of a print, as if it died
            if going:
                use(*going[1:])
            going = None
            open_again()
        for each in ("PLA", "ABS") if not going else ():
            left = F.read(each)
            if left.grams is not None:
                assert left.too_high or left.grams == pytest.approx(true[each], abs=1e-6), (step, do, each)
                assert left.grams >= true[each] - 1e-6, (step, do, each)
