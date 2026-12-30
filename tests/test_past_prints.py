"""The list of past prints: it lasts, and no fault in it reaches the caller."""
import datetime as dt
import errno
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from vector3 import chosen, printjob
from vector3 import past_prints as P

START = dt.datetime(2026, 12, 18, 14, 5, 9, 1234, dt.timezone(dt.timedelta(hours=1)))
CUBE = dict(file="cube é.gcode", printer="FT232R (usbserial-TEST)", start=START, taken=1260.5,
            bed_height=133.36, nozzle=190, bed=50, ended="finished", filament_mm=1520.5)
AT_THE_START = {name: CUBE[name] for name in ("file", "printer", "start", "bed_height", "nozzle",
                                              "bed")}


def add(hours=0, **other):
    key = P.add(**{**CUBE, "start": START + dt.timedelta(hours=hours), **other})
    assert key
    return key


def file(key):
    return P.FOLDER / f"{key}.json"


def names():
    return sorted(each.name for each in P.FOLDER.iterdir())


@pytest.fixture
def locked():
    """The folder can be read but not written. Undone afterwards, so it can be tidied up."""
    yield lambda: P.FOLDER.chmod(0o500)
    if P.FOLDER.exists():
        P.FOLDER.chmod(0o700)


def test_it_is_kept_in_the_settings_folder():
    assert P.FOLDER.parent == chosen.SETTINGS
    assert P.read() == ([], 0) and not P.FOLDER.exists()        # looking makes nothing
    key = add()
    assert names() == [f"{key}.json"]


def test_everything_survives_a_restart():
    key = add()
    assert P.answer(key, P.NOT_RIGHT) and P.note(key, "Corners “lifted”\nand 🙂")
    show = ("from vector3 import past_prints as P\n"
            "(one,), bad = P.read()\n"
            "print(ascii((bad, one.key, one.file, one.printer, one.start.isoformat(), one.taken,"
            " one.bed_height, one.nozzle, one.bed, one.ended, one.filament_mm, one.turned_out,"
            " one.note)))")
    said = subprocess.run([sys.executable, "-c", show], cwd=Path(__file__).parents[1],
                          capture_output=True, text=True, check=True).stdout
    assert eval(said) == (0, key, CUBE["file"], CUBE["printer"], START.isoformat(), 1260.5,
                          133.36, 190, 50, "finished", 1520.5, P.NOT_RIGHT,
                          "Corners “lifted”\nand 🙂")


def test_a_print_that_was_never_closed_is_listed_after_a_restart_as_not_known():
    """The app is killed in the middle of the print, by itself, in another process."""
    die = ("import datetime as dt, os\nfrom vector3 import past_prints as P\n"
           f"assert P.begin(**{ {**AT_THE_START, 'start': None}!r} | "
           f"dict(start=dt.datetime.fromisoformat({START.isoformat()!r})))\nos._exit(9)")
    assert subprocess.run([sys.executable, "-c", die],
                          cwd=Path(__file__).parents[1]).returncode == 9
    (one,), unreadable = P.read()
    assert (one.ended, one.taken, one.filament_mm, unreadable) == (P.NOT_KNOWN, None, None, 0)
    assert (one.file, one.start, one.bed_height, one.nozzle, one.bed) == (
        CUBE["file"], START, 133.36, 190, 50)
    assert P.NOT_KNOWN not in P.ENDINGS
    assert P.answer(one.key, P.GOOD) and P.note(one.key, "The Mac went off")
    assert P.read().prints[0].ended == P.NOT_KNOWN              # an answer is no ending
    assert P.delete(one.key) and P.read() == ([], 0)


@pytest.mark.parametrize("ended", P.ENDINGS)
def test_closing_a_print_completes_the_same_entry(ended):
    key = P.begin(**AT_THE_START)
    P.note(key, "Written while it printed")
    assert P.add(**{**CUBE, "ended": ended}) == key
    (one,), _ = P.read()
    assert (one.ended, one.taken, one.filament_mm) == (ended, 1260.5, 1520.5)
    assert one.note == "Written while it printed"


def test_beginning_again_does_not_reopen_a_print_that_has_ended():
    key = add()
    before = file(key).read_bytes()
    assert P.begin(**AT_THE_START) == key
    assert P.add(**{**CUBE, "ended": "failed", "taken": 5}) == key
    assert file(key).read_bytes() == before


def test_a_print_cannot_be_added_without_saying_how_it_ended():
    key = P.begin(**AT_THE_START)
    assert P.add(**{**CUBE, "ended": P.NOT_KNOWN}) == ""
    assert [(one.key, one.taken) for one in P.read().prints] == [(key, None)]


def test_a_full_disk_when_it_begins_or_ends_loses_nothing_more(monkeypatch):
    def full(*_):
        raise OSError(errno.ENOSPC, "No space left on device")
    with monkeypatch.context() as patch:
        patch.setattr(os, "fsync", full)
        assert P.begin(**AT_THE_START) == ""
    key = add()                                         # there is room again at the end
    assert P.read().prints[0].ended == "finished"
    P.delete(key)
    P.begin(**AT_THE_START)
    with monkeypatch.context() as patch:
        patch.setattr(os, "fsync", full)
        assert P.add(**CUBE) == ""
    assert [one.ended for one in P.read().prints] == [P.NOT_KNOWN]


def test_every_ending_a_print_can_have_is_kept():
    endings = (printjob.FINISHED, printjob.CANCELLED, printjob.STOPPED, printjob.FAILED,
               P.CLOSED)
    assert set(endings) == set(P.ENDINGS)
    for hours, ended in enumerate(endings):
        add(hours, ended=ended)
    assert [one.ended for one in P.read().prints] == list(reversed(endings))    # newest first


def test_a_print_ended_by_closing_the_app_completes_its_entry():
    key = P.begin(**AT_THE_START)
    assert P.add(**{**CUBE, "ended": P.CLOSED}) == key
    assert P.add(**CUBE) == key             # told again, otherwise: the first one stays
    assert [(one.key, one.ended) for one in P.read().prints] == [(key, "closed")]


def test_newest_first_goes_by_the_real_time_not_the_clock_on_the_wall():
    later = P.add(**{**CUBE, "start": START.astimezone(dt.timezone(dt.timedelta(hours=-5)))
                     + dt.timedelta(hours=1)})
    first = add()
    assert [one.key for one in P.read().prints] == [later, first]


def test_what_is_not_known_can_be_left_out():
    add(taken=None, bed_height=None, nozzle=None, bed=None, filament_mm=None)
    one = P.read().prints[0]
    assert (one.taken, one.bed_height, one.nozzle, one.bed, one.filament_mm) == (None,) * 5


def test_no_filament_used_is_not_the_same_as_not_known():
    add(filament_mm=0)
    assert P.read().prints[0].filament_mm == 0


def test_the_same_print_twice_is_one_entry_and_keeps_its_answer():
    key = add()
    P.answer(key, P.GOOD)
    P.note(key, "Lovely")
    assert add() == key
    assert P.add(**{**CUBE, "start": START.astimezone(dt.timezone.utc)}) == key
    (one,), _ = P.read()
    assert (one.turned_out, one.note) == (P.GOOD, "Lovely")


def test_a_start_without_a_time_zone_is_this_macs_time():
    plain = dt.datetime(2026, 12, 18, 14, 5)
    assert P.add(**{**CUBE, "start": plain}) == P.add(**{**CUBE, "start": plain.astimezone()})
    assert P.read().prints[0].start == plain.astimezone()


def test_another_start_or_another_printer_is_another_print():
    assert len({add(), add(1), add(printer="Another"),
                add(start=START + dt.timedelta(milliseconds=1))}) == 4
    assert len(P.read().prints) == 4


def test_an_answer_and_a_note_can_be_changed_and_taken_back():
    key, other = add(), add(1)
    assert P.answer(key, P.GOOD) and P.answer(key, P.NO_ANSWER)
    assert P.note(key, "One") and P.note(key, "")
    assert {(one.turned_out, one.note) for one in P.read().prints} == {("", "")}
    assert P.note(other, "Two")
    assert [one.note for one in P.read().prints] == ["Two", ""]


def test_delete_takes_one_away_and_an_answer_does_not_bring_it_back():
    key, other = add(), add(1)
    assert P.delete(key) and P.delete(key)
    assert not P.answer(key, P.GOOD) and not P.note(key, "Hello")
    assert [one.key for one in P.read().prints] == [other]


GOOD_FILE = {**CUBE, "start": START.isoformat(), "turned_out": "", "note": ""}
DAMAGE = {
    "empty": b"", "cut short": json.dumps(GOOD_FILE).encode()[:60], "zeros": bytes(300),
    "not text": b"\xff\xfe\x00", "a list": b"[]", "a number": b"7", "nothing in it": b"{}",
    "very deep": b"[" * 200_000,
    **{f"{name} is {value!r}"[:40]: json.dumps({**GOOD_FILE, name: value}).encode()
       for name, value in [("start", "soon"), ("start", 5), ("start", "2026-12-18T14:05:09"),
                           ("taken", "long"), ("taken", -1), ("filament_mm", -1), ("filament_mm", "1 m"),
                           ("taken", float("nan")),
                           ("taken", 10 ** 400), ("bed", True), ("nozzle", "hot"),
                           ("bed_height", []), ("ended", []), ("ended", None),
                           ("turned_out", "ok"), ("note", None), ("file", 3)]},
}


def test_one_from_a_newer_or_older_version_can_still_be_read():
    newer, older = add(), add(1)
    file(newer).write_text(json.dumps({**GOOD_FILE, "filament": "red"}))
    file(older).write_text(json.dumps({name: value for name, value in GOOD_FILE.items()
                                       if name not in ("turned_out", "note", "filament_mm")}))
    assert len(P.read().prints) == 2


@pytest.mark.parametrize("ended", ["ran out of filament", "Closed", ""])
def test_an_ending_this_version_does_not_know_still_opens_and_stays_in_the_file(ended):
    key = add()
    file(key).write_text(json.dumps({**GOOD_FILE, "ended": ended}))
    assert P.answer(key, P.GOOD) and P.note(key, "Hi")
    assert P.begin(**AT_THE_START) == P.add(**CUBE) == key      # it has ended: nothing to complete
    (one,), unreadable = P.read()
    assert (one.key, one.ended, one.turned_out, one.note) == (key, P.NOT_KNOWN, P.GOOD, "Hi")
    assert (one.taken, unreadable, P.put_aside()) == (GOOD_FILE["taken"], 0, 0)
    assert json.loads(file(key).read_text())["ended"] == ended


def test_the_reason_is_kept():
    why = "The nozzle is too hot. It reads 231 °C."
    key = add(ended="failed", reason=why)
    assert P.note(key, "Hi") and P.answer(key, P.NOT_RIGHT)
    assert P.read().prints[0].reason == why


def test_a_print_that_began_gets_its_reason_when_it_ends():
    key = P.begin(**AT_THE_START)
    assert P.read().prints[0].reason == ""
    assert P.add(**{**CUBE, "ended": "failed"}, reason="Lost the connection.") == key
    assert P.read().prints[0].reason == "Lost the connection."


def test_one_from_before_reasons_were_kept_has_none():
    key = add()
    file(key).write_text(json.dumps({name: value for name, value in GOOD_FILE.items() if name != "reason"}))
    (one,), unreadable = P.read()
    assert (one.key, one.reason, unreadable, P.put_aside()) == (key, "", 0, 0)


@pytest.mark.parametrize("wrong", [None, 5, [], object(), b"bytes", "\ud800"])
def test_a_reason_that_cannot_be_kept_never_costs_the_print(wrong):
    key = add(ended="failed", reason=wrong)
    (one,), unreadable = P.read()
    assert (one.key, one.ended, one.reason, unreadable) == (key, "failed", "", 0)
    if wrong is None or isinstance(wrong, (int, list)):         # nor in a file
        file(key).write_text(json.dumps({**GOOD_FILE, "reason": wrong}))
        (one,), unreadable = P.read()
        assert (one.reason, unreadable, P.put_aside()) == ("", 0, 0)


def test_one_saved_without_an_ending_still_opens():
    key = add()
    file(key).write_text(json.dumps({name: value for name, value in GOOD_FILE.items()
                                     if name != "ended"}))
    (one,), unreadable = P.read()
    assert (one.key, one.ended, unreadable) == (key, P.NOT_KNOWN, 0)
    assert P.note(key, "Hi") and P.read().prints[0].note == "Hi"


@pytest.mark.parametrize("data", DAMAGE.values(), ids=DAMAGE)
def test_a_damaged_one_is_put_aside_and_the_others_stay(data):
    key, other = add(), add(1)
    file(key).write_bytes(data)
    prints, unreadable = P.read()
    assert ([one.key for one in prints], unreadable) == ([other], 1)
    assert names() == sorted([f"{key}.json.damaged", f"{other}.json"])
    assert (P.FOLDER / f"{key}.json.damaged").read_bytes() == data
    assert P.read().unreadable == 0


@pytest.mark.parametrize("do", [lambda key: P.answer(key, P.GOOD), lambda key: P.note(key, "Hi"),
                                lambda key: add() == key])
def test_nothing_writes_over_a_damaged_one(do):
    key = add()
    for number in 1, 2:                                 # the second does not replace the first
        file(key).write_bytes(b"broken %d" % number)
        do(key)
        add()
    assert (P.FOLDER / f"{key}.json.damaged").read_bytes() == b"broken 1"
    assert (P.FOLDER / f"{key}.json.2.damaged").read_bytes() == b"broken 2"
    assert len(P.read().prints) == 1


# ---- how many were put aside -----------------------------------------------------------
@pytest.fixture
def newly_opened(monkeypatch):
    """As when the app has just been opened."""
    monkeypatch.setattr(P, "_aside", set())


FINDING = {"reading": lambda key: P.read(), "answering": lambda key: P.answer(key, P.GOOD),
           "a note": lambda key: P.note(key, "Hi"),
           "beginning": lambda key: P.begin(**AT_THE_START),
           "saving": lambda key: add()}


@pytest.mark.parametrize("find", FINDING.values(), ids=FINDING)
def test_one_put_aside_is_counted_once_whoever_finds_it(newly_opened, find):
    key, other = add(), add(1)
    assert P.put_aside() == 0
    file(key).write_bytes(b"broken")
    assert P.put_aside() == 0                           # nobody has found it yet
    find(key)
    assert P.put_aside() == 1
    for again in FINDING.values():
        again(key)
    assert P.put_aside() == 1
    file(other).write_bytes(b"broken")
    assert P.read().unreadable == 1 and P.put_aside() == 2


def test_the_same_print_damaged_twice_counts_as_one(newly_opened):
    for _ in 1, 2:
        file(add()).write_bytes(b"broken")
        P.read()
    assert len([name for name in names() if name.endswith(".damaged")]) == 2
    assert P.put_aside() == 1


def test_one_from_an_earlier_time_or_that_cannot_be_moved_is_not_counted(newly_opened, locked):
    P.FOLDER.mkdir(parents=True)
    (P.FOLDER / "20261218T130509Z-00000000.json.damaged").write_bytes(b"broken")
    broken = add()
    file(broken).write_bytes(b"broken")
    locked()
    assert P.read().unreadable == 1 and not P.answer(broken, P.GOOD)
    assert P.put_aside() == 0


def test_found_by_many_at_once_it_is_still_one(newly_opened):
    key = add()
    file(key).write_bytes(b"broken")
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda n: list(FINDING.values())[n % 3](key), range(48)))
    assert P.put_aside() == 1


def test_a_folder_that_cannot_be_written_still_shows_its_prints(locked):
    key, broken = add(), add(1)
    file(broken).write_bytes(b"broken")
    locked()
    assert P.add(**{**CUBE, "start": START + dt.timedelta(hours=2)}) == ""
    assert P.add(**{**CUBE, "start": START + dt.timedelta(hours=1)}) == ""      # the broken one
    assert not P.answer(key, P.GOOD) and not P.note(key, "Hi") and not P.delete(key)
    prints, unreadable = P.read()
    assert [one.key for one in prints] == [key] and unreadable == 1
    assert file(broken).read_bytes() == b"broken"


def test_one_that_may_not_be_read_is_left_as_it_is():
    key, other = add(), add(1)
    file(key).chmod(0)
    prints, unreadable = P.read()
    assert [one.key for one in prints] == [other] and unreadable == 1
    assert P.add(**CUBE) == "" and not P.answer(key, P.GOOD)
    file(key).chmod(0o600)
    assert len(P.read().prints) == 2


@pytest.mark.parametrize("failing", ["fsync", "replace"])
def test_a_full_disk_costs_only_what_was_being_kept(monkeypatch, failing):
    key = add()
    P.note(key, "Before")

    def full(*_):
        raise OSError(errno.ENOSPC, "No space left on device")
    monkeypatch.setattr(os, failing, full)
    assert P.add(**{**CUBE, "start": START + dt.timedelta(hours=1)}) == ""
    assert not P.note(key, "After") and not P.answer(key, P.GOOD)
    assert names() == [f"{key}.json"]                   # and nothing half written is left
    (one,), unreadable = P.read()
    assert one.note == "Before" and unreadable == 0


@pytest.mark.parametrize("in_the_way", ["the settings folder", "the prints folder"])
def test_a_file_where_the_folder_should_be(in_the_way):
    path = chosen.SETTINGS if in_the_way == "the settings folder" else P.FOLDER
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("in the way")
    try:
        assert P.add(**CUBE) == "" and P.read() == ([], 1)
        assert path.read_text() == "in the way"
    finally:
        path.unlink()


@pytest.mark.parametrize("wrong", [dict(start=None), dict(start="today"), dict(taken="long"),
                                   dict(taken=float("inf")), dict(filament_mm=-5),
                                   dict(ended="lost"),
                                   dict(file=None), dict(printer=None),
                                   dict(printer=object()), dict(nozzle="hot"),
                                   dict(start=dt.datetime.max.replace(tzinfo=START.tzinfo)),
                                   dict(start=dt.datetime.min)])
def test_values_that_make_no_sense_are_not_kept_and_raise_nothing(wrong):
    key = P.add(**{**CUBE, **wrong})
    assert P.read().unreadable == 0
    add(1)
    if "start" not in wrong:
        assert key == "" and len(P.read().prints) == 1


@pytest.mark.parametrize("key", ["", None, 5, "../printer", "/etc/hosts", "x"])
def test_a_key_that_is_none_touches_nothing(key):
    chosen.write(chosen.PRINTER_FILE, "mine")
    chosen.write(chosen.SETTINGS / "printer.json", "mine")
    add()
    assert not P.answer(key, P.GOOD) and not P.note(key, "Hi") and not P.delete(key)
    assert (chosen.SETTINGS / "printer.json").read_text() == "mine"
    assert len(P.read().prints) == 1


def test_an_answer_or_note_of_the_wrong_kind_changes_nothing():
    key = add()
    before = file(key).read_bytes()
    assert not P.answer(key, "great") and not P.answer(key, None) and not P.note(key, None)
    assert file(key).read_bytes() == before


def test_other_files_in_the_folder_are_left_alone():
    key = add()
    for name in ".DS_Store", f"{key} copy.json", f".{key}.json.abc", "readme.json":
        (P.FOLDER / name).write_text("?")
    before = names()
    assert len(P.read().prints) == 1 and P.read().unreadable == 0
    assert names() == before


def test_an_answer_and_a_note_at_the_same_moment_are_both_kept():
    keys = [add(hours) for hours in range(20)]
    with ThreadPoolExecutor(8) as pool:
        done = [pool.submit(do, key, value) for key in keys
                for do, value in ((P.answer, P.GOOD), (P.note, "Hi"))]
    assert all(each.result() for each in done)
    assert {(one.turned_out, one.note) for one in P.read().prints} == {(P.GOOD, "Hi")}


def test_the_plastic_is_kept_and_older_prints_do_not_say_it():
    key = add(plastic="ABS")
    assert P.read().prints[0].plastic == "ABS" and P.note(key, "x") and P.read().prints[0].plastic == "ABS"
    kept = json.loads(file(key).read_text())
    del kept["plastic"]                                     # as every version before this one wrote it
    file(key).write_text(json.dumps(kept))
    (one,), unreadable = P.read()
    assert one.plastic == "" and not unreadable
