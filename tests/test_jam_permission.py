"""Clearing a jam may heat to 225 C, PLA too. For nothing else, not for long, and never hotter."""
import signal

import pytest
from test_safety import (APP, boss, events, guard_finished, is_off, port, start_app,  # noqa: F401
                         stops, wait_for)

from vector3.gate import Gate, Refused
from vector3.safety import HeaterWatch

LIMITS = Gate().limits
JAM = LIMITS.jam


@pytest.fixture
def gate():
    made = Gate()
    made.choose_material("PLA")
    made.jam = True
    made.sending("M107")
    return made


def hot(boss):  # noqa: F811
    boss.begin_jam()
    boss.link.ask("M107")
    boss.link.ask("M104 S225")


# ---- what the gate lets through ---------------------------------------------
def test_the_owners_numbers():
    """The owner's yes of 2026-12-29. Another number needs a new one."""
    assert JAM == {"nozzle": 225, "minutes": 12, "nozzle_rise": [5, 30], "nozzle_fall": 10,
                   "unused_seconds": 120, "tries": 2}
    assert LIMITS.materials["PLA"].nozzle == 210


@pytest.mark.parametrize("plastic", ["PLA", "ABS"])
def test_nothing_above_225(gate, plastic):
    gate.choose_material(plastic)
    gate.sending("M104 S225")
    for target in ("225.1", "226", "230", "240"):
        with pytest.raises(Refused, match="225 C"):
            gate.sending(f"M104 S{target}")
    assert gate.state.nozzle_target == 225


def test_only_the_filament_moves_and_only_the_nozzle_heats(gate):
    for command in ("M104 S225", "G92 E0", "G1 E3 F40", "G4 P1", "M105", "M140 S0", "M114"):
        gate.sending(command)
    for command in ("G28", "G28 Z", "G0 X10", "G1 X10", "G1 E3 Z100", "G92 Z5", "G92 X0 E0", "G90",
                    "G91", "M83", "M106", "M106 S1", "M109 S200", "M140 S1", "M190 S50"):
        with pytest.raises(Refused, match="While a jam"):
            gate.sending(command)


def test_the_fan_must_be_off():
    gate = Gate()
    gate.choose_material("PLA")
    gate.jam = True
    with pytest.raises(Refused, match="fan off"):
        gate.sending("M104 S190")


@pytest.mark.parametrize("ending", ["M104 S0", "restart"])
def test_it_is_good_for_one_heating(gate, ending):
    gate.sending("M104 S225")
    gate.sending("M104 S190")               # for the last test. Still the same try
    gate.sending("M104 S225")
    gate.reset() if ending == "restart" else gate.sending(ending)
    assert not gate.jam
    with pytest.raises(Refused, match="too hot for PLA"):
        gate.sending("M104 S211")
    gate.sending("M104 S210")


@pytest.mark.parametrize("target", [211, 225])
def test_a_file_that_hot_is_refused_all_the_same(gate, target):
    for jam in (True, False):
        gate.jam = jam
        gate.sending("M104 S190") if jam else None
        problems = gate.check_lines([f"M104 S{target}", "G28"])
        assert [line for line, _, _ in problems] == [1] and "too hot for PLA" in problems[0][2]


# ---- the stricter watch --------------------------------------------------------
def watch():
    return HeaterWatch("nozzle", 15, 45, [5, 45], 15, 20, LIMITS.after_off, LIMITS.hot,
                       LIMITS.watchdog)


def first(readings, target=225, jam=JAM, w=None, start=0):
    w = w or watch()
    for now, reading in enumerate(readings, start):
        words = w.check(now, reading, target, False, jam)
        if words:
            return now, words
    return None


def test_heating_that_stalls_shows_sooner():
    stuck = list(range(20, 150, 2)) + [150] * 100
    (now, words), (before, _) = first(stuck), first(stuck, jam=None)
    assert now <= stuck.index(150) + 31 and "only got to 150 C" in words
    assert before == now + 15


def test_up_there_the_nozzle_gets_the_same_time_as_ever():
    slow = list(range(20, 205, 2)) + [205 + n // 20 for n in range(400)]
    assert first(slow) is None and first(slow, jam=None) is None


@pytest.mark.parametrize("below, noticed", [(10, False), (11, True), (14, True)])
def test_a_little_too_low_is_noticed(below, noticed):
    up = list(range(20, 226, 2)) + [225] * 10
    assert bool(first(up + [225 - below] * 100)) == noticed
    assert first(up + [225 - below] * 100, jam=None) is None


def test_no_rule_is_weaker():
    dog = LIMITS.watchdog
    (step, window), (jam_step, jam_window) = dog["nozzle_rise"], JAM["nozzle_rise"]
    assert jam_step >= step and jam_window <= window and JAM["nozzle_fall"] <= dog["nozzle_fall"]
    assert JAM["unused_seconds"] <= dog["unused_minutes"] * 60


# ---- the whole thing, on the pretend printer ------------------------------------
def test_pla_may_be_heated_to_225_for_a_jam(boss, port):  # noqa: F811
    with pytest.raises(Refused, match="too hot for PLA"):
        boss.link.ask("M104 S225")
    hot(boss)
    assert port.printer.nozzle.target == 225
    boss.link.ask("G1 E3 F40")
    boss.link.ask("M104 S0")
    assert not boss.gate.jam and is_off(port)
    with pytest.raises(Refused, match="too hot for PLA"):
        boss.link.ask("M104 S225")


def test_no_stop_test_no_heat(boss, monkeypatch):  # noqa: F811
    monkeypatch.setattr("vector3.proof.why_not_heat", lambda *_: "Do the Stop test first.")
    boss.begin_jam()
    boss.link.ask("M107")
    with pytest.raises(Refused, match="Stop test first"):
        boss.link.ask("M104 S225")


def test_twelve_minutes_and_not_a_second_more(boss, port, events):  # noqa: F811
    hot(boss)
    assert boss._jam_until - boss.clock() <= 720
    boss._jam_until = boss.clock() + 30
    wait_for(lambda: stops(events))
    assert stops(events)[0].reason == "The 12 minutes for one try at clearing the jam are over."
    assert is_off(port) and not boss.gate.jam


def test_a_try_that_is_over_cannot_be_heated(boss):  # noqa: F811
    boss.begin_jam()
    boss.link.ask("M107")
    boss._jam_until = boss.clock() - 1
    with pytest.raises(Refused, match="time for this try"):
        boss.link.ask("M104 S225")


@pytest.mark.parametrize("how", ["stop", "close", "cable", "restart"])
@pytest.mark.parametrize("heated", [True, False])
def test_every_way_out_ends_it(boss, port, events, how, heated):  # noqa: F811
    hot(boss) if heated else boss.begin_jam()
    if how == "stop":
        boss.stop("Stopped by you.")
    elif how == "close":
        boss.close()
    elif how == "restart":
        with port.lock:
            port.printer.reset()
        wait_for(lambda: any(kind == "restarted" for kind, _ in events) or stops(events))
    else:
        port.unplug()
        if heated:
            wait_for(lambda: stops(events))
        port.plug_in()
        boss.stop("Stopped by you.")
    wait_for(lambda: is_off(port))
    assert not boss.gate.jam


def test_it_does_not_begin_while_anything_is_on(boss, monkeypatch):  # noqa: F811
    boss.link.ask("M104 S190")
    with pytest.raises(Refused, match="heater is on"):
        boss.begin_jam()
    boss.link.ask("M104 S0")
    wait_for(lambda: not boss._maybe_hot)
    boss.begin_trial(20, 110, 50)
    with pytest.raises(Refused, match="busy"):
        boss.begin_jam()
    boss.end_trial()
    boss.begin_jam()
    for again in (boss.begin_jam, lambda: boss.begin_trial(20, 110, 50)):   # nor be made longer
        with pytest.raises(Refused, match="jam is being cleared"):
            again()
    boss.end_jam()
    monkeypatch.setattr(boss.gate.limits, "jam", None)
    with pytest.raises(Refused, match="missing"):
        boss.begin_jam()


def test_it_cannot_be_ended_with_the_heat_on(boss):  # noqa: F811
    hot(boss)
    with pytest.raises(Refused, match="heat off first"):
        boss.end_jam()
    assert boss.gate.jam


@pytest.mark.parametrize("how", [signal.SIGKILL, signal.SIGSTOP])
def test_the_app_dying_turns_the_heat_off(port, tmp_path, monkeypatch, how):  # noqa: F811
    monkeypatch.setattr("test_safety.APP", APP.replace(
        'link.ask("M104 S190"); link.ask("M140 S50")',
        's.begin_jam(); link.ask("M107"); link.ask("M104 S225")'))
    app = start_app(port, tmp_path)
    assert port.printer.nozzle.target == 225
    app.send_signal(how)
    wait_for(lambda: is_off(port))
    app.kill()
    app.wait(20)
    wait_for(lambda: guard_finished(port))


def test_the_app_uses_the_stricter_rules_only_for_a_jam(boss, port, events):  # noqa: F811
    hot(boss)
    wait_for(lambda: stops(events) or getattr(boss._watches[0], "reached", False), limit=60)
    assert not stops(events)
    port.printer.nozzle.stuck_at = 212
    wait_for(lambda: stops(events))
    assert "has cooled to 212 C when set to 225 C" in stops(events)[0].reason and is_off(port)
