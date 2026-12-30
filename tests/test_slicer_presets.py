"""Every folder here is a temporary one. A person's own PrusaSlicer settings are never touched."""
import errno
import os
import shutil
import signal
import stat
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from vector3 import bed_height, filecheck, ports
from vector3 import slicer_presets as presets
from vector3.gate import Limits

PRUSASLICER = Path("/Applications/PrusaSlicer.app/Contents/MacOS/PrusaSlicer")
FILES = ("filament/Vector 3 PLA.ini", "print/Vector 3.ini", "printer/Vector 3.ini")
OTHERS = {"PrusaSlicer.ini": b"version = 2.9.8\n\n[presets]\nprinter = Mine\n",
          "printer/Mine.ini": b"nozzle_diameter = 0.6\r\n", "print/0.2 fine.ini": b"\xff\x00 odd",
          "filament/Vector 3 PLA mine.ini": b"temperature = 200\n",
          "vendor/PrusaResearch.ini": b"[vendor]\n"}


def finished(height=133.2):
    return bed_height._finished_profile(height)


PROFILE = finished()
NEWER = PROFILE.replace("brim_width = 5", "brim_width = 7")


@pytest.fixture(autouse=True)
def closed(monkeypatch):
    """The PrusaSlicer of whoever runs the tests may well be open."""
    monkeypatch.setattr(presets, "is_open", lambda: False)


@pytest.fixture
def folder(tmp_path):
    folder = tmp_path / "PrusaSlicer"
    for name, content in OTHERS.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(content)
    return folder


def everything(folder):
    return {str(file.relative_to(folder)): file.read_bytes()
            for file in folder.rglob("*") if file.is_file()}


def ours(folder):
    return {name: (folder / name).read_bytes() for name in FILES if (folder / name).exists()}


# ---- writing ---------------------------------------------------------------------------
def test_the_first_time_three_files_are_added_and_nothing_else_changes(folder):
    assert presets.status(folder, PROFILE) == presets.MISSING
    assert presets.write(folder, PROFILE) is None
    after = everything(folder)
    assert {name: after.pop(name) for name in FILES} == ours(folder)
    assert after == OTHERS
    assert presets.status(folder, PROFILE) == presets.UP_TO_DATE


def test_it_also_works_before_there_is_any_preset(tmp_path):
    (tmp_path / "PrusaSlicer.ini").write_text("version = 2.9.8\n")
    presets.write(tmp_path, PROFILE)
    assert len(ours(tmp_path)) == 3


def test_when_up_to_date_nothing_is_written(folder, monkeypatch):
    presets.write(folder, PROFILE)
    monkeypatch.setattr(presets, "_beside", None)
    assert presets.write(folder, PROFILE) is None


@pytest.mark.parametrize("new", (NEWER, finished(132.9)), ids=("template", "bed height"))
def test_a_changed_profile_is_seen_and_updated(folder, new):
    presets.write(folder, PROFILE)
    before = everything(folder)
    assert presets.status(folder, new) == presets.OUT_OF_DATE
    assert presets.write(folder, new) is None           # ours, untouched: no backup needed
    assert presets.status(folder, new) == presets.UP_TO_DATE
    after = everything(folder)
    assert sum(before[name] != after[name] for name in before) == 1


def test_new_comments_in_the_template_do_not_make_it_out_of_date(folder):
    presets.write(folder, PROFILE)
    assert presets.status(folder, "# One more.\n" + PROFILE) == presets.UP_TO_DATE


@pytest.mark.parametrize("theirs", (
    b"layer_height = 0.1\n", b"", b"\xff\xfe", None), ids=("saved", "empty", "not text", "edited"))
def test_what_the_person_saved_is_kept_and_can_be_put_back(folder, theirs):
    presets.write(folder, PROFILE)
    file = folder / "print/Vector 3.ini"
    theirs = file.read_bytes().replace(b"0.2", b"0.1") if theirs is None else theirs
    file.write_bytes(theirs)
    assert presets.status(folder, PROFILE) == presets.CHANGED
    backup = presets.write(folder, PROFILE)
    assert everything(backup) == {"print/Vector 3.ini": theirs}
    assert presets.status(folder, PROFILE) == presets.UP_TO_DATE

    app_made = file.read_bytes()
    newer = presets.put_back(folder, backup)
    assert file.read_bytes() == theirs
    assert everything(newer) == {"print/Vector 3.ini": app_made}
    presets.put_back(folder, newer)                     # and back again
    assert file.read_bytes() == app_made


def test_changed_is_told_even_if_another_file_is_missing(folder):
    presets.write(folder, PROFILE)
    (folder / FILES[0]).unlink()
    (folder / FILES[1]).write_text("mine = 1\n")
    assert presets.status(folder, PROFILE) == presets.CHANGED


@pytest.mark.parametrize("leads_somewhere", (True, False))
def test_a_link_is_kept_as_a_link_and_not_written_through(folder, tmp_path, leads_somewhere):
    target = tmp_path / "elsewhere.ini"
    if leads_somewhere:
        target.write_text("layer_height = 0.1\n")
    (folder / FILES[1]).symlink_to(target)
    assert presets.status(folder, PROFILE) == presets.CHANGED
    backup = presets.write(folder, PROFILE)
    assert os.readlink(backup / FILES[1]) == str(target)
    assert target.exists() == leads_somewhere
    assert not leads_somewhere or target.read_text() == "layer_height = 0.1\n"
    presets.put_back(folder, backup)
    assert os.readlink(folder / FILES[1]) == str(target)


def test_two_backups_in_the_same_second_are_both_kept(folder):
    backups = set()
    for text in ("one", "two", "three"):
        (folder / FILES[1]).write_text(text)
        backups.add(presets.write(folder, PROFILE))
    assert sorted((backup / FILES[1]).read_text() for backup in backups) == ["one", "three", "two"]


# ---- what goes in them -----------------------------------------------------------------
def test_every_setting_of_the_template_lands_in_exactly_one_file():
    made = [line for content in presets.contents(PROFILE).values()
            for line in content.decode().splitlines() if not line.startswith("#")]
    extra = 'compatible_printers = "Vector 3"'
    assert made.count(extra) == 2
    assert sorted(line for line in made if line != extra) == sorted(
        line for line in PROFILE.splitlines() if line and not line.startswith("#"))


@pytest.mark.parametrize("text, words", (
    (PROFILE + "brand_new_setting = 1\n", "brand_new_setting"),
    (PROFILE + "layer_height = 0.1\n", "layer_height"),
    (PROFILE + "nonsense\n", "nonsense"),
    (PROFILE[:PROFILE.index("filament_diameter")], "nothing for"),
), ids=("unknown", "twice", "nonsense", "half of it"))
def test_a_profile_it_cannot_use_is_refused_and_nothing_changes(folder, text, words):
    for do in (presets.status, presets.write):
        with pytest.raises(presets.SlicerProblem, match=words):
            do(folder, text)
    assert everything(folder) == OTHERS


# ---- the bed height --------------------------------------------------------------------
TEMPLATE = bed_height.TEMPLATE.read_text(encoding="utf-8")
HEIGHT = "G92 Z133.20 ; bed height, measured with the Vector 3 app"


@pytest.mark.parametrize("text", (
    TEMPLATE, None, "", PROFILE.replace(HEIGHT, "G92 Z" + bed_height.UNFILLED),
    PROFILE.replace(HEIGHT, "G92 Z"), PROFILE.replace("\\n" + HEIGHT, ""),
    PROFILE.replace("G92 Z133.20", "G92 Z1.3.3"),
), ids=("template", "none", "empty", "hole", "no number", "no line", "odd number"))
@pytest.mark.parametrize("had_some", (False, True))
def test_without_a_measured_height_no_preset_is_written(folder, text, had_some):
    assert PROFILE.count(HEIGHT) == 1
    if had_some:
        presets.write(folder, PROFILE)
    before = everything(folder)
    for do in (presets.status, presets.write):
        with pytest.raises(presets.SlicerProblem, match="Do the paper test first"):
            do(folder, text)
    assert everything(folder) == before


@pytest.mark.parametrize("height", ("0", "99999", "1000000000", "129.00", "135.20"))
def test_a_height_that_cannot_be_right_is_refused(folder, height):
    for do in (presets.status, presets.write):
        with pytest.raises(presets.SlicerProblem, match="too far .* Do the paper test again"):
            do(folder, PROFILE.replace("G92 Z133.20", f"G92 Z{height}"))
    assert everything(folder) == OTHERS


def paper_test(height, usual):
    """As the app does it, for a made-up printer. Returns the finished profile."""
    ports.remember(ports.Device("/dev/cu.usbserial-TEST1", "TEST1", 0x0403, 0x6001, "TEST"))
    bed_height.save(height, usual)
    return bed_height.PROFILE.read_text(encoding="utf-8")


def test_they_carry_the_persons_own_height_and_follow_a_new_paper_test(folder):
    usual = Limits().usual_z_bottom
    for height, state in ((usual - 0.37, presets.MISSING), (usual - 0.21, presets.OUT_OF_DATE)):
        profile = paper_test(height, usual)
        assert presets.status(folder, profile) == state
        presets.write(folder, profile)
        assert presets.status(folder, profile) == presets.UP_TO_DATE
        assert bed_height.in_profile(folder / FILES[2]) == round(height, 2)


# ---- old copies ------------------------------------------------------------------------
def test_old_copies_are_moved_not_deleted_and_can_be_put_back(folder):
    old = {"printer/vector3_prusaslicer.ini": b"a", "print/vector3_prusaslicer.ini": b"b",
           "filament/vector3_prusaslicer_draft.ini": b"c", "printer/Vector Three.ini": b"d"}
    for name, content in old.items():
        (folder / name).write_bytes(content)
    assert presets.old_copies(folder) == presets.OLD_NAMES
    assert everything(folder) == OTHERS | old                   # looking changes nothing

    backup = presets.move_old(folder, ["vector3_prusaslicer", "Vector Three"])
    assert presets.old_copies(folder) == ("vector3_prusaslicer_draft",)
    kept = {name: content for name, content in old.items() if "draft" not in name}
    assert everything(backup) == kept
    assert presets.put_back(folder, backup) is None
    assert everything(folder) == OTHERS | old


def test_only_old_vector_3_names_can_be_moved(folder):
    assert presets.old_copies(folder) == ()
    assert presets.move_old(folder, presets.OLD_NAMES) is None
    with pytest.raises(presets.SlicerProblem, match="Only old"):
        presets.move_old(folder, ["Mine"])
    assert everything(folder) == OTHERS


@pytest.mark.parametrize("which", (".", "elsewhere", "Vector 3 backup", "Vector 3 backup/none"))
def test_only_a_backup_made_here_can_be_put_back(folder, tmp_path, which):
    (tmp_path / "elsewhere/print").mkdir(parents=True)
    (tmp_path / "elsewhere/print/x.ini").write_text("x")
    with pytest.raises(presets.SlicerProblem, match="nothing in that backup"):
        presets.put_back(folder, (tmp_path if which == "elsewhere" else folder) / which)
    assert everything(folder) == OTHERS


# ---- our name in other letters ---------------------------------------------------------
OTHER_LETTERS = ("filament/VECTOR 3 PLA.ini", "print/vector 3.ini", "printer/Vector 3.INI")


@pytest.fixture
def same_to_the_mac(tmp_path):
    (tmp_path / "Letters").touch()
    if not (tmp_path / "letters").exists():
        pytest.skip("this disk tells the two names apart")


@pytest.mark.parametrize("name", OTHER_LETTERS)
def test_a_persons_own_with_our_name_in_other_letters_is_in_the_way(folder, same_to_the_mac, name):
    (folder / name).write_bytes(b"theirs = 1\n")
    for do in (presets.status, presets.write):
        with pytest.raises(presets.SlicerProblem) as said:
            do(folder, PROFILE)
        assert "in the way" in str(said.value) and "Nothing was changed" in str(said.value)
        assert f'"{Path(name).name.removesuffix(".ini")}"' in str(said.value)
    assert everything(folder) == OTHERS | {name: b"theirs = 1\n"}      # and none of ours


def test_nothing_is_put_back_over_one_with_other_letters(folder, same_to_the_mac):
    ready(folder)
    for file in FILES:
        (folder / file).unlink()
    (folder / OTHER_LETTERS[1]).write_bytes(b"theirs = 1\n")
    before = everything(folder)
    with pytest.raises(presets.SlicerProblem, match="in the way"):
        do("put_back", folder)
    assert everything(folder) == before


def test_an_old_name_in_other_letters_is_the_persons_own(folder, same_to_the_mac):
    (folder / "print/vector three.ini").write_text("theirs")
    assert presets.old_copies(folder) == ()
    assert presets.move_old(folder, presets.OLD_NAMES) is None
    assert (folder / "print/vector three.ini").read_text() == "theirs"


# ---- PrusaSlicer not there, or open ----------------------------------------------------
CHANGES = ("write", "move_old", "put_back")


def ready(folder):
    """Give each of CHANGES something to do."""
    (folder / FILES[1]).write_text("mine")
    presets.write(folder, PROFILE)
    (folder / FILES[1]).write_text("mine again")
    (folder / "print/Vector Three.ini").write_text("old")
    (folder / "printer/Vector Three.ini").write_text("old too")


def do(name, folder):
    if name == "write":
        return presets.write(folder, NEWER)
    if name == "move_old":
        return presets.move_old(folder, presets.OLD_NAMES)
    return presets.put_back(folder, next((folder / presets.BACKUPS).iterdir()))


@pytest.mark.parametrize("name", CHANGES)
def test_nothing_changes_while_prusaslicer_is_open(folder, monkeypatch, name):
    ready(folder)
    before = everything(folder)
    monkeypatch.setattr(presets, "is_open", lambda: True)
    with pytest.raises(presets.SlicerProblem, match="Close PrusaSlicer first"):
        do(name, folder)
    assert everything(folder) == before
    assert presets.status(folder, PROFILE) == presets.CHANGED       # looking is fine


@pytest.mark.parametrize("there", (False, True), ids=("no folder", "never opened"))
def test_it_says_so_if_prusaslicer_is_not_found(tmp_path, there):
    folder = tmp_path / "PrusaSlicer"
    if there:
        folder.mkdir()
    for do in (lambda: presets.status(folder, PROFILE), lambda: presets.write(folder, PROFILE),
               lambda: presets.old_copies(folder), lambda: presets.move_old(folder, ()),
               lambda: presets.put_back(folder, folder)):
        with pytest.raises(presets.SlicerProblem, match="Install PrusaSlicer, open it once"):
            do()
    assert folder.exists() == there and not any(tmp_path.rglob("*.ini"))


@pytest.mark.parametrize("said, answer", (
    ("/sbin/launchd\n/Applications/PrusaSlicer.app/Contents/MacOS/PrusaSlicer\n", True),
    ("/Volumes/My disk/Original Prusa Drivers/PrusaSlicer.app/Contents/MacOS/PrusaSlicer \n", True),
    ("/sbin/launchd\n/Applications/PrusaSlicer.app/Contents/MacOS/prusa-helper\n", False),
    ("", False)))
def test_open_is_told_by_the_name_of_the_program(monkeypatch, said, answer):
    monkeypatch.undo()
    monkeypatch.setattr(presets.subprocess, "run",
                        lambda *a, **k: subprocess.CompletedProcess(a, 0, said, ""))
    assert presets.is_open() is answer


def test_the_mac_really_answers(monkeypatch):
    monkeypatch.undo()
    assert presets.is_open() in (True, False)


@pytest.mark.parametrize("problem", (OSError("no"), subprocess.TimeoutExpired("ps", 10)))
def test_if_it_cannot_tell_nothing_is_changed(folder, monkeypatch, problem):
    monkeypatch.undo()

    def fail(*a, **k):
        raise problem
    monkeypatch.setattr(presets.subprocess, "run", fail)
    with pytest.raises(presets.SlicerProblem, match="could not tell"):
        presets.write(folder, PROFILE)
    assert everything(folder) == OTHERS


# ---- when it goes wrong half-way -------------------------------------------------------
def whole(before, now, name, new):
    """Nothing of the person's is lost, and each preset is the old one or the new one, whole."""
    presets_now = {file: content for file, content in now.items()
                   if file.endswith(".ini") and "backup" not in file}
    for file, content in before.items():
        assert content in now.values(), f"{file} is lost"
    for file, content in presets_now.items():
        assert content in (before.get(file), new.get(file)), f"{file} is half-written"
    if name != "move_old":                              # a preset is never gone in between
        assert {file for file in before if "backup" not in file} <= set(presets_now)


def a_copy(folder, name):
    copy = folder.parent / name / "PrusaSlicer"
    shutil.copytree(folder, copy, symlinks=True)
    return copy


def finished_copy(folder, name):
    """What a `name` that goes well leaves."""
    copy = a_copy(folder, "goes well")
    do(name, copy)
    return everything(copy)


@pytest.mark.parametrize("step", ("fsync", "replace", "rename", "mkdir"))
@pytest.mark.parametrize("name", CHANGES)
def test_a_full_disk_at_any_step_loses_nothing(folder, monkeypatch, name, step):
    ready(folder)
    before, new = everything(folder), finished_copy(folder, name)
    real, calls, said = getattr(os, step), 0, 0
    for nth in range(1, 30):
        copy, calls = a_copy(folder, str(nth)), 0

        def fail(*a, **k):
            nonlocal calls
            calls += 1
            if calls == nth:
                raise OSError(errno.ENOSPC, "No space left on device")
            return real(*a, **k)
        with monkeypatch.context() as patch:
            patch.setattr(os, step, fail)
            try:
                do(name, copy)
            except presets.SlicerProblem as problem:
                assert "No space left" in str(problem) and "Nothing was lost" in str(problem)
                said += 1
        whole(before, everything(copy), name, new)
        assert not [file for file in everything(copy) if "/." in file]      # no leftovers
        if said == nth:
            assert everything(copy) == before                               # all or none
        if calls < nth:
            break
    assert calls < nth                                  # so every one has had its turn
    unused = {("move_old", "fsync"), ("move_old", "replace"), ("write", "rename"),
              ("put_back", "rename")}
    assert (said == 0) == ((name, step) in unused)


@pytest.mark.parametrize("name", ("write", "put_back"))
@pytest.mark.parametrize("nth", (1, 2, 3))
def test_if_undoing_fails_too_it_says_exactly_what_was_changed(folder, monkeypatch, name, nth):
    """The nth file cannot be put in its place, and after that nothing can."""
    for file in FILES:                              # all three are the person's own
        (folder / file).write_text(f"mine, {file}")
    if name == "put_back":
        presets.write(folder, PROFILE)
    before, backups = everything(folder), set((folder / presets.BACKUPS).glob("*"))
    real, calls = os.replace, 0

    def fail(from_, to):
        nonlocal calls
        if presets.BACKUPS not in str(to):
            calls += 1
            if calls >= nth:
                raise OSError(errno.EIO, "Input/output error")
        return real(from_, to)
    with monkeypatch.context() as patch:
        patch.setattr(os, "replace", fail)
        with pytest.raises(presets.SlicerProblem) as said:
            do(name, folder)
    now = everything(folder)
    changed = {file.removesuffix(".ini") for file in FILES if now[file] != before[file]}
    assert len(changed) == nth - 1 and not [file for file in now if "/." in file]
    if nth == 1:                                    # nothing was changed, so nothing is told
        assert type(said.value) is presets.SlicerProblem and "as it was" in str(said.value)
        assert set((folder / presets.BACKUPS).glob("*")) == backups and now == before
        return
    assert isinstance(said.value, presets.HalfDone) and set(said.value.files) == changed
    assert all(file in str(said.value) for file in changed)
    assert str(said.value.backup) in str(said.value)
    backup, = set((folder / presets.BACKUPS).glob("*")) - backups
    assert backup == said.value.backup
    assert everything(backup) == {file: before[file] for file in FILES}
    presets.put_back(folder, backup)                # and that undoes it
    assert ours(folder) == {file: before[file] for file in FILES}


@pytest.mark.parametrize("name", ("write", "put_back"))
@pytest.mark.parametrize("theirs", (True, False))
def test_two_that_were_replaced_are_both_undone(folder, monkeypatch, name, theirs):
    for file in FILES if theirs or name == "put_back" else ():
        (folder / file).write_text(f"mine, {file}")
    if name == "put_back":
        presets.write(folder, PROFILE)
    before, real, calls = everything(folder), os.replace, 0

    def fail(from_, to):
        nonlocal calls
        calls += presets.BACKUPS not in str(to)
        if calls == 3:
            calls += 1
            raise OSError(errno.ENOSPC, "No space left on device")
        return real(from_, to)
    monkeypatch.setattr(os, "replace", fail)
    with pytest.raises(presets.SlicerProblem, match="Everything is as it was"):
        do(name, folder)
    assert calls > 3 or not theirs
    assert everything(folder) == before


def fails_at(monkeypatch, step, *when):
    """Let these calls of os.`step` fail, counted from 1. Those for the backup do not count."""
    real, calls = getattr(os, step), []

    def fail(from_, to):
        if step == "rename" or presets.BACKUPS not in str(to):
            calls.append(to)
            if len(calls) in when:
                raise OSError(errno.EIO, "Input/output error")
        return real(from_, to)
    monkeypatch.setattr(os, step, fail)


def test_after_undoing_only_some_it_names_only_the_rest(folder, monkeypatch):
    for file in FILES:
        (folder / file).write_text(f"mine, {file}")
    with monkeypatch.context() as patch:
        fails_at(patch, "replace", 3, 5)                # the third, and the second undoing
        with pytest.raises(presets.HalfDone) as said:
            presets.write(folder, PROFILE)
    assert said.value.files == ("filament/Vector 3 PLA",)
    assert [(folder / file).read_text().startswith("mine") for file in FILES] == [False, True, True]
    names = ("printer/Vector Three.ini", "print/Vector Three.ini", "filament/Vector Three.ini")
    for file in names:
        (folder / file).write_text("old")
    fails_at(monkeypatch, "rename", 3, 5)
    with pytest.raises(presets.HalfDone) as said:
        presets.move_old(folder, presets.OLD_NAMES)
    assert list(said.value.files) == [file.removesuffix(".ini") for file in names
                                      if not (folder / file).exists()]
    assert len(said.value.files) == 1


@pytest.mark.parametrize("name", CHANGES)
@pytest.mark.parametrize("theirs", (True, False), ids=("theirs", "ours"))
@pytest.mark.parametrize("which", (0, 1, 2, "folder"))
def test_one_locked_in_finder_changes_nothing_and_leaves_nothing(folder, name, theirs, which):
    presets.write(folder, PROFILE)
    for file in FILES:                              # all three have to be replaced
        text = (folder / file).read_bytes()
        body = text.split(b"\n", 1)[1] + b"older = 1\n"
        (folder / file).write_bytes(b"mine = 1\n" if theirs else presets.MARK.encode()
                                    + presets._sum(body).encode() + b"\n" + body)
        (folder / file).with_name("Vector Three.ini").write_text("old")
    assert set(presets.look(folder, NEWER).files.values()) == {
        presets.CHANGED if theirs else presets.OUT_OF_DATE}
    if name == "put_back":
        shutil.copytree(folder, folder / presets.BACKUPS / "one", ignore=shutil.ignore_patterns(
            "Prusa*", "vendor", presets.BACKUPS, "Mine*", "0.2*", "*mine*", "Vector Three*"))
    locked = folder / (FILES[which] if which != "folder" else "print")
    if name == "move_old" and which != "folder":
        locked = locked.with_name("Vector Three.ini")
    before = everything(folder)
    places = {str(place) for place in folder.rglob("*")}
    os.chflags(locked, stat.UF_IMMUTABLE)
    try:
        for _ in range(3):
            with pytest.raises(presets.SlicerProblem, match="is locked. Nothing was changed") as said:
                do(name, folder)
            assert f'"{locked.name}"' in str(said.value) and said.value.locked == locked
        assert everything(folder) == before
        left = {str(place) for place in folder.rglob("*")} - places
        assert left <= {str(folder / presets.BACKUPS)}
    finally:
        for each in folder.rglob("*"):      # also what a fault leaves: pytest has to tidy up
            os.chflags(each, 0, follow_symlinks=False)
    do(name, folder)                                # and unlocked it works


def test_a_folder_it_cannot_look_into_leaves_no_backup(folder, monkeypatch):
    save_theirs(folder)
    real, calls = os.listdir, 0

    def fail(place):
        nonlocal calls
        calls += 1
        if calls == nth:
            raise PermissionError(errno.EACCES, "Permission denied")
        return real(place)
    before = everything(folder)
    for nth in range(1, 30):
        calls = 0
        with monkeypatch.context() as patch:
            patch.setattr(os, "listdir", fail)
            try:
                presets.write(folder, PROFILE)
            except presets.SlicerProblem:
                assert everything(folder) == before
        if calls < nth:
            break
        assert everything(folder) == before
    assert 6 <= nth < 29


def test_who_may_read_it_and_its_date_are_kept(folder):
    file = folder / FILES[1]
    file.write_text("mine")
    file.chmod(0o640)
    os.utime(file, (1_000_000_000, 1_000_000_000))
    kept = presets.write(folder, PROFILE) / FILES[1]
    assert kept.stat().st_mtime == 1_000_000_000 and kept.stat().st_mode & 0o777 == 0o640
    assert file.stat().st_mode & 0o777 == 0o640


def test_half_done_names_no_backup_if_nothing_of_the_persons_was_replaced(folder, monkeypatch):
    real = os.replace

    def fail(from_, to):
        if "printer" in str(to):
            raise OSError(errno.ENOSPC, "No space left on device")
        return real(from_, to)
    with monkeypatch.context() as patch:
        patch.setattr(os, "replace", fail)
        patch.setattr(presets.Path, "unlink", fail_always)
        with pytest.raises(presets.HalfDone) as said:
            presets.write(folder, PROFILE)
    assert said.value.backup is None and "backup" not in str(said.value)
    assert said.value.files == ("filament/Vector 3 PLA", "print/Vector 3")
    assert presets.write(folder, PROFILE) is None and len(ours(folder)) == 3


def fail_always(*_, **__):
    raise OSError(errno.EIO, "Input/output error")


# ---- something else than the person was asked about --------------------------------------
def save_theirs(folder):
    (folder / FILES[1]).write_text("mine = 1\n")


@pytest.mark.parametrize("before, meanwhile", (
    (lambda folder: None, save_theirs),
    (lambda folder: presets.write(folder, PROFILE), save_theirs),
    (save_theirs, lambda folder: (folder / FILES[1]).write_text("mine = 2\n")),
    (save_theirs, lambda folder: (folder / FILES[1]).unlink()),
    (save_theirs, lambda folder: (folder / FILES[0]).write_text("mine too")),
    (lambda folder: presets.write(folder, PROFILE), lambda folder: (folder / FILES[2]).unlink()),
    (lambda folder: (folder / FILES[1]).symlink_to("/nowhere/a"),
     lambda folder: ((folder / FILES[1]).unlink(), (folder / FILES[1]).symlink_to("/nowhere/b"))),
), ids=("new", "over ours", "again", "gone", "another", "ours gone", "link"))
def test_what_changed_since_the_question_is_not_replaced(folder, before, meanwhile):
    before(folder)
    seen = presets.look(folder, NEWER)
    meanwhile(folder)
    now, links = everything(folder), os.path.islink(folder / FILES[1])
    with pytest.raises(presets.ChangedMeanwhile, match="nothing was changed") as said:
        presets.write(folder, NEWER, seen)
    assert everything(folder) == now and os.path.islink(folder / FILES[1]) == links
    assert said.value.now == presets.look(folder, NEWER) != seen
    presets.write(folder, NEWER, said.value.now)                # asked again, with yes
    assert presets.status(folder, NEWER) == presets.UP_TO_DATE


def test_another_bed_height_since_the_question_is_not_written(folder):
    seen = presets.look(folder, PROFILE)
    with pytest.raises(presets.ChangedMeanwhile):
        presets.write(folder, finished(132.9), seen)
    assert everything(folder) == OTHERS


def test_other_changes_since_the_question_do_not_matter(folder):
    seen = presets.look(folder, PROFILE)
    (folder / "print/Mine too.ini").write_text("x")
    presets.write(folder, PROFILE, seen)
    assert presets.status(folder, PROFILE) == presets.UP_TO_DATE


def test_it_says_which_files_it_would_change(folder):
    presets.write(folder, PROFILE)
    seen = presets.look(folder, finished(132.9))
    assert seen.state == presets.OUT_OF_DATE
    assert seen.files == {"filament": presets.UP_TO_DATE, "print": presets.UP_TO_DATE,
                          "printer": presets.OUT_OF_DATE}


def test_if_moving_and_undoing_both_fail_it_says_where_the_copies_are(folder, monkeypatch):
    ready(folder)
    before, real, calls = everything(folder), os.rename, []

    def fail(*a, **k):
        calls.append(a)
        if len(calls) > 1:
            raise OSError(errno.EIO, "Input/output error")
        return real(*a, **k)
    backups = set((folder / presets.BACKUPS).iterdir())
    with monkeypatch.context() as patch:
        patch.setattr(os, "rename", fail)
        with pytest.raises(presets.SlicerProblem, match="Only some") as said:
            presets.move_old(folder, presets.OLD_NAMES)
    backup, = set((folder / presets.BACKUPS).iterdir()) - backups
    assert str(backup) in str(said.value) and len(everything(backup)) == 1
    assert isinstance(said.value, presets.HalfDone) and said.value.backup == backup
    assert [f"{file}.ini" for file in said.value.files] == list(everything(backup))
    assert sorted(everything(folder).values()) == sorted(before.values())
    presets.put_back(folder, backup)                    # and that undoes it
    assert everything(folder) == before


@pytest.mark.parametrize("name, room", (("write", 100), ("write", 3), ("put_back", 3)))
def test_a_file_that_really_stops_half_way_is_never_seen(folder, name, room):
    """The Mac itself cuts every file off after `room` bytes."""
    ready(folder)
    before, new = everything(folder), finished_copy(folder, name)
    script = textwrap.dedent("""
        import resource, sys
        from pathlib import Path
        from vector3 import slicer_presets as presets
        folder, name, room, profile = Path(sys.argv[1]), sys.argv[2], int(sys.argv[3]), sys.argv[4]
        presets.is_open = lambda: False
        profile = Path(profile).read_text(encoding="utf-8")
        resource.setrlimit(resource.RLIMIT_FSIZE, (room, room))
        try:
            if name == "write":
                presets.write(folder, profile)
            else:
                presets.put_back(folder, next((folder / presets.BACKUPS).iterdir()))
        except presets.SlicerProblem as problem:
            sys.exit(7 if "File too large" in str(problem) else 8)
        """)
    profile = folder.parent / "newer.txt"
    profile.write_text(NEWER, encoding="utf-8")
    run = subprocess.run([sys.executable, "-c", script, folder, name, str(room), profile],
                         cwd=Path(__file__).resolve().parent.parent, timeout=60,
                         capture_output=True, text=True)
    assert run.returncode == 7, run.stderr
    whole(before, everything(folder), name, new)
    assert not [file for file in everything(folder) if "/." in file]


@pytest.mark.parametrize("name", CHANGES)
def test_killed_at_any_step_loses_nothing(folder, name):
    """Really killed, by a signal nothing can catch, just before each step in turn."""
    ready(folder)
    before, new = everything(folder), finished_copy(folder, name)
    script = textwrap.dedent("""
        import os, signal, sys
        from pathlib import Path
        from vector3 import slicer_presets as presets
        folder, name, nth, profile = Path(sys.argv[1]), sys.argv[2], int(sys.argv[3]), sys.argv[4]
        presets.is_open = lambda: False
        def before(real):
            def step(*a, **k):
                global nth
                nth -= 1
                if nth == 0:
                    os.kill(os.getpid(), signal.SIGKILL)
                return real(*a, **k)
            return step
        for each in ("fsync", "replace", "rename", "mkdir", "open"):
            setattr(os, each, before(getattr(os, each)))
        if name == "write":
            presets.write(folder, Path(profile).read_text(encoding="utf-8"))
        elif name == "move_old":
            presets.move_old(folder, presets.OLD_NAMES)
        else:
            presets.put_back(folder, next((folder / presets.BACKUPS).iterdir()))
        """)
    profile = folder.parent / "newer.txt"
    profile.write_text(NEWER, encoding="utf-8")
    runs = []
    for nth in range(1, 26):                            # side by side, each on its own copy
        copy = a_copy(folder, str(nth))
        runs.append((copy, subprocess.Popen(
            [sys.executable, "-c", script, copy, name, str(nth), profile],
            cwd=Path(__file__).resolve().parent.parent, stderr=subprocess.PIPE)))
    ends = [(copy, run.communicate(timeout=60)[1], run.returncode) for copy, run in runs]
    killed = [copy for copy, _, code in ends if code == -signal.SIGKILL]
    assert len(killed) >= 3
    assert all(code in (0, -signal.SIGKILL) for _, _, code in ends), ends
    assert any(code == 0 for _, _, code in ends)        # so every step has had its turn
    for copy in killed:
        whole(before, everything(copy), name, new)
        presets.write(copy, NEWER)                      # and it can simply be done again
        assert presets.status(copy, NEWER) == presets.UP_TO_DATE


@pytest.mark.parametrize("name", CHANGES)
def test_a_read_only_folder_is_said_and_changes_nothing(folder, name):
    ready(folder)
    before = everything(folder)
    places = [folder, *(place for place in folder.rglob("*") if place.is_dir())]
    for place in places:
        place.chmod(0o500)
    try:
        with pytest.raises(presets.SlicerProblem, match="Permission denied"):
            do(name, folder)
        assert everything(folder) == before
    finally:
        for place in places:
            place.chmod(0o700)


def test_a_preset_it_may_not_read_is_said_and_left_alone(folder):
    file = folder / FILES[1]
    file.write_text("mine")
    file.chmod(0)
    try:
        for do in (presets.status, presets.write):
            with pytest.raises(presets.SlicerProblem, match="could not read"):
                do(folder, PROFILE)
    finally:
        file.chmod(0o600)
    assert file.read_text() == "mine" and len(ours(folder)) == 1


# ---- the real PrusaSlicer --------------------------------------------------------------
def cube(path, size=20):
    corners = [(x * size, y * size, z * size) for x in (0, 1) for y in (0, 1) for z in (0, 1)]
    sides = ((0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3))
    out = ["solid cube"]
    for a, b, c, d in sides:
        for three in ((a, b, c), (a, c, d)):
            out += ["facet normal 0 0 0", "outer loop"]
            out += ["vertex {} {} {}".format(*corners[each]) for each in three]
            out += ["endloop", "endfacet"]
    path.write_text("\n".join([*out, "endsolid cube", ""]))


@pytest.mark.skipif(not PRUSASLICER.exists(), reason="PrusaSlicer is not on this Mac")
@pytest.mark.parametrize("inherits", ["", "Vector 3"])
def test_the_real_prusaslicer_keeps_settings_under_another_name_after_an_update(tmp_path, inherits):
    """As PrusaSlicer saves "Vector 3 mine": every setting in it, with or without where it came from."""
    folder, model, out = tmp_path / "settings", tmp_path / "cube.stl", tmp_path / "cube.gcode"
    folder.mkdir()
    (folder / "PrusaSlicer.ini").write_text("version = 2.9.8\n")
    usual = Limits().usual_z_bottom
    presets.write(folder, paper_test(usual - 0.37, usual))
    file = folder / "print" / "Vector 3.ini"
    lines = [line for line in file.read_text().splitlines() if not line.startswith(("brim_width", "inherits"))]
    mine = file.with_name("Vector 3 mine.ini")
    mine.write_text("\n".join([*lines, "brim_width = 9", f"inherits = {inherits}", ""]))
    kept = mine.read_bytes()
    presets.write(folder, paper_test(usual - 0.47, usual).replace("brim_width = 5", "brim_width = 7"))
    assert "brim_width = 7" in file.read_text() and mine.read_bytes() == kept
    cube(model)
    for name, brim in (("Vector 3 mine", 9), ("Vector 3", 7)):
        run = subprocess.run(
            [PRUSASLICER, "--datadir", folder, "--printer-profile", "Vector 3", "--print-profile", name,
             "--material-profile", "Vector 3 PLA", "--center", "70,72.5", "-g", "-o", out, model],
            capture_output=True, text=True, timeout=120)
        assert run.returncode == 0, run.stdout + run.stderr
        assert f"\n; brim_width = {brim}\n" in out.read_text()


@pytest.mark.skipif(not PRUSASLICER.exists(), reason="PrusaSlicer is not on this Mac")
def test_the_real_prusaslicer_slices_a_cube_with_them_and_the_app_accepts_it(tmp_path):
    folder, model, out = tmp_path / "settings", tmp_path / "cube.stl", tmp_path / "cube.gcode"
    folder.mkdir()
    (folder / "PrusaSlicer.ini").write_text("version = 2.9.8\n")
    usual = Limits().usual_z_bottom
    profile = paper_test(usual - 0.37, usual)
    presets.write(folder, profile)
    before = everything(folder)
    cube(model)
    run = subprocess.run(
        [PRUSASLICER, "--datadir", folder, "--printer-profile", "Vector 3", "--print-profile",
         "Vector 3", "--material-profile", "Vector 3 PLA", "--center", "70,72.5", "-g", "-o", out,
         model], capture_output=True, text=True, timeout=120)
    assert run.returncode == 0 and out.exists(), run.stdout + run.stderr
    assert everything(folder) == before

    check = filecheck.check_file(out, "PLA")
    assert check.ok, check.text()
    assert not check.warnings, check.text()             # it warns about any other bed height
    assert f"\nG92 Z{usual - 0.37:.2f} ;" in out.read_text()
    # Every setting arrived: PrusaSlicer writes the ones it used at the end of the file.
    used = dict(line[2:].split(" = ", 1) for line in out.read_text().splitlines()
                if line.startswith("; ") and " = " in line)
    for line in profile.splitlines():
        if line and not line.startswith("#"):
            name, value = line.split(" = ", 1)
            assert used[name] == value, name
