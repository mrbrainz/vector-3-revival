"""Stop, the watchdog and the crash guard, against the pretend printer."""
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from vector3.fake_printer import FakePort
from vector3.gate import Gate, Refused
from vector3.link import LinkError, PrinterLink
from vector3.safety import HeaterWatch, Supervisor

SPEED = 25
ROOT = Path(__file__).parents[1]


@pytest.fixture
def port():
    with FakePort(speed=SPEED) as p:
        yield p


@pytest.fixture
def events():
    return []


@pytest.fixture
def boss(port, tmp_path, events):
    link = PrinterLink(log_dir=tmp_path, start_timeout=3, quiet=0.1, gate=Gate())
    link.gate.choose_material("PLA")
    s = Supervisor(port.path, link, lambda kind, detail: events.append((kind, detail)),
                   poll=0.04, clock=lambda: time.monotonic() * SPEED, guard_args=("--quiet",))
    s.connect()
    guard = s._guard
    yield s
    s.close()
    try:
        guard.wait(1)
    except subprocess.TimeoutExpired:       # still trying, as it should; not in a test
        guard.kill()


def wait_for(check, limit=12):
    end = time.monotonic() + limit
    while not check():
        assert time.monotonic() < end, "timed out"
        time.sleep(0.01)


def heat(boss, port, until=0):
    boss.link.ask("M104 S190")
    boss.link.ask("M140 S50")
    wait_for(lambda: port.printer.nozzle.temp >= until)


def is_off(port):
    return port.printer.nozzle.target == port.printer.bed.target == 0


def stops(events):
    return [detail for kind, detail in events if kind == "stopped"]


# ---- Stop, whatever the printer is doing -----------------------------------
def test_stop_while_heating_quietly(boss, port):
    heat(boss, port, 60)
    result = boss.stop()
    assert result.heaters_off and result.how == "asked" and is_off(port)
    assert port.connections == 1


@pytest.mark.parametrize("command", ["M109 S190", "M190 S50", "G28"])
def test_stop_cuts_into_commands_that_block(boss, port, command):
    boss.link.ask("M140 S50")
    boss.link.ask("M104 S190")
    worker = threading.Thread(target=lambda: pytest.raises(LinkError, boss.link.ask, command, 60))
    worker.start()
    wait_for(lambda: command in port.printer.executed)
    result = boss.stop()
    assert result.heaters_off and is_off(port)
    worker.join(5)
    assert not worker.is_alive()


def test_silence_before_the_heat_went_on_does_not_count(boss, port, events):
    boss._heard_at -= 1000                  # as after a long cold homing
    with boss.link._turn:                   # the next check finds the link busy
        boss.link.ask("M104 S190")
        time.sleep(0.2)
    time.sleep(0.2)
    assert not stops(events)


def test_stop_during_a_long_move(boss, port, events):
    boss.link.ask("G28", timeout=10)
    heat(boss, port)
    boss.link.ask("G1 Z20 F20")             # five minutes
    time.sleep(0.1)
    assert not stops(events)
    result = boss.stop()
    assert result.how == "restarted" and is_off(port)
    assert port.printer.actual["Z"] > 100


def test_stop_with_the_hood_up(boss, port):
    heat(boss, port, 60)
    port.printer.hood_up()
    result = boss.stop()
    assert result.how == "restarted" and is_off(port)


def test_stop_in_the_middle_of_a_print(boss, port):
    from printrun import gcoder
    boss.link.ask("G28", timeout=10)
    heat(boss, port, 60)
    assert boss.link._core.startprint(gcoder.LightGCode(["G1 X5 F600", "G1 X50"] * 400))
    time.sleep(0.2)
    assert boss.stop().heaters_off and is_off(port)
    ran = len(port.printer.executed)
    time.sleep(0.3)
    assert not any("G1 X" in c for c in port.printer.executed[ran:])


def test_nothing_more_runs_after_stop_until_carry_on(boss, port):
    heat(boss, port)
    boss.stop()
    for command in ("M104 S190", "G28", "G1 Z5 F150"):
        with pytest.raises(Refused, match="Stopped"):
            boss.link.ask(command)
    boss.carry_on()
    boss.link.ask("M104 S190")
    assert port.printer.nozzle.target == 190


def test_many_stops_at_once(boss, port):
    heat(boss, port)
    threads = [threading.Thread(target=boss.stop) for _ in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(20)
    assert is_off(port) and not boss.danger


# ---- faults the watchdog must catch by itself ------------------------------
def expect_stop(events, port, word):
    wait_for(lambda: stops(events))
    assert word in stops(events)[0].reason
    assert is_off(port)


def test_normal_heating_is_left_alone(boss, port, events):
    heat(boss, port)
    time.sleep(300 / SPEED)                 # five pretend minutes, overshoot included
    assert not stops(events)
    assert abs(port.printer.nozzle.temp - 190) < 5


def test_lowering_the_target_is_left_alone(boss, port, events):
    heat(boss, port, 185)
    boss.link.ask("M104 S150")
    boss.link.ask("M140 S0")
    time.sleep(90 / SPEED)
    assert not stops(events)


def test_broken_nozzle_heater(boss, port, events):
    port.printer.nozzle.broken = True
    heat(boss, port)
    expect_stop(events, port, "not heating up")


def test_broken_bed_heater(boss, port, events):
    port.printer.bed.broken = True
    heat(boss, port)
    expect_stop(events, port, "bed is not heating up")


def test_frozen_sensor_is_caught_before_it_gets_dangerous(boss, port, events):
    heat(boss, port, 100)
    port.printer.freeze_nozzle_sensor()
    expect_stop(events, port, "not heating up")
    assert port.printer.nozzle.temp < 230


def test_unplugged_sensor_also_turns_the_bed_off(boss, port, events):
    heat(boss, port, 60)
    port.printer.unplug_nozzle()
    expect_stop(events, port, "unplugged")


def test_heater_dies_when_hot(boss, port, events):
    heat(boss, port, 190)
    time.sleep(0.2)
    port.printer.nozzle.broken = True
    expect_stop(events, port, "cooled")


def test_hood_left_up_while_hot(boss, port, events):
    heat(boss, port, 60)
    port.printer.hood_up()
    expect_stop(events, port, "stopped answering")


def test_homing_while_heating_is_allowed_when_announced(boss, port, events):
    heat(boss, port)
    boss.expect_busy(90)
    boss.link.ask("G28", timeout=10)
    time.sleep(0.2)
    assert not stops(events) and port.printer.nozzle.target == 190


def test_heater_that_will_not_switch_off(boss, port, events):
    heat(boss, port, 100)
    boss.stop()
    assert stops(events)[-1].heaters_off
    step = port.printer.nozzle.step

    def stuck_on():                         # a shorted part: heats whatever we say
        step()
        port.printer.nozzle.temp += 0.1
    port.printer.nozzle.step = stuck_on
    wait_for(lambda: not stops(events)[-1].heaters_off)
    assert "POWER SWITCH" in stops(events)[-1].message
    with pytest.raises(Refused):
        boss.carry_on()


def test_heat_forgotten(boss, port, events):
    heat(boss, port)
    boss.link.last_command_at -= 16 * 60
    expect_stop(events, port, "nothing happening")


def test_printer_restarts_by_itself(boss, port, events):
    heat(boss, port, 60)
    with port.lock:
        port.printer.reset()
    wait_for(lambda: any(kind == "restarted" for kind, _ in events))
    assert is_off(port)
    with pytest.raises(Refused, match="Stopped"):
        boss.link.ask("G28")


def test_cable_pulled_warns_then_recovers_when_put_back(boss, port, events):
    heat(boss, port, 60)
    port.unplug()
    wait_for(lambda: stops(events))
    assert not stops(events)[0].heaters_off
    assert "POWER SWITCH NOW" in stops(events)[0].message
    assert port.printer.nozzle.target == 190        # truly still on
    with pytest.raises(Refused):
        boss.carry_on()
    port.plug_in()
    wait_for(lambda: stops(events)[-1].heaters_off)
    assert is_off(port) and not boss.danger


def test_cable_pulled_when_cold_is_no_emergency(boss, port, events):
    port.unplug()
    assert boss.stop().how == "never on"


def test_heat_is_refused_if_the_guard_is_gone(boss, port):
    boss._guard.kill()
    boss._guard.wait()
    with pytest.raises(Refused, match="guard"):
        boss.link.ask("M104 S190")
    assert is_off(port)


def test_guard_dying_while_hot_stops_the_heat(boss, port, events):
    heat(boss, port, 60)
    boss._guard.kill()
    expect_stop(events, port, "guard")


def test_closing_turns_heat_off(boss, port):
    heat(boss, port, 60)
    guard = boss._guard
    assert boss.close().heaters_off and is_off(port)
    assert guard.wait(5) == 0
    assert port.connections == 1            # the guard did not need to step in


# ---- the judging rules on their own ----------------------------------------
def watch():
    return HeaterWatch("nozzle", 15, 45, [5, 45], 15, 20)


def test_too_hot():
    w = watch()
    assert w.check(0, 100, 190) is None
    assert w.check(1, 205, 190) is None
    assert "too hot" in w.check(2, 206, 190)


def test_one_missing_reading_is_forgiven():
    w = watch()
    assert w.check(0, 100, 190) is None and w.check(1, 0, 190) is None
    assert w.check(2, 101, 190) is None and w.check(3, 0, 190) is None
    assert "unplugged" in w.check(4, 0, 190)


def test_the_real_logged_heat_up_passes():
    """Nozzle readings from the real heat test on 2026-12-15, every 2.1 s."""
    real = [22, 22, 22, 23, 26, 29, 34, 38, 43, 49, 54, 60, 66, 71, 77, 82, 87, 91, 96, 100, 104,
            107, 110, 114, 119, 141, 146, 149, 152, 156, 160, 162, 167, 174, 177, 179, 180, 182,
            184, 186, 187, 190, 191, 192, 195, 198, 198, 196, 193, 191, 190, 190]
    w = watch()
    assert [w.check(i * 2.1, t, 190) for i, t in enumerate(real)] == [None] * len(real)


# ---- the app dying ---------------------------------------------------------
APP = """
import sys, time
from vector3.gate import Gate
from vector3.link import PrinterLink
from vector3.safety import Supervisor
link = PrinterLink(log_dir=sys.argv[2], start_timeout=5, quiet=0.1, gate=Gate())
link.gate.choose_material("PLA")
s = Supervisor(sys.argv[1], link, poll=0.1, guard_args=("--quiet", "--patience", "1.5"))
s.connect()
if sys.argv[3] == "hot":
    link.ask("M104 S190"); link.ask("M140 S50")
print("READY", flush=True)
time.sleep(60)
"""


def guard_finished(port):
    """The guard is a separate program: let it finish before the port goes away."""
    return subprocess.run(["pgrep", "-f", f"guard.py {port.path}"],
                          stdout=subprocess.DEVNULL).returncode == 1


def start_app(port, tmp_path, heat="hot"):
    app = subprocess.Popen([sys.executable, "-c", APP, port.path, str(tmp_path), heat], cwd=ROOT,
                           stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    assert app.stdout.readline() == "READY\n"
    return app


@pytest.mark.parametrize("how", [signal.SIGKILL, signal.SIGSTOP, signal.SIGTERM, signal.SIGINT])
def test_app_dying_or_freezing_turns_heat_off(port, tmp_path, how):
    app = start_app(port, tmp_path)
    assert port.printer.nozzle.target == 190
    os.kill(app.pid, how)
    wait_for(lambda: is_off(port))
    app.wait(20)
    wait_for(lambda: guard_finished(port))


def test_app_dying_cold_leaves_the_printer_alone(port, tmp_path):
    app = start_app(port, tmp_path, "cold")
    app.kill()
    app.wait()
    time.sleep(1.5)
    assert port.connections == 1


def test_app_dies_with_the_cable_out(port, tmp_path):
    app = start_app(port, tmp_path)
    port.unplug()
    app.kill()
    app.wait()
    time.sleep(1)
    assert port.printer.nozzle.target == 190
    port.plug_in()
    wait_for(lambda: is_off(port))
    wait_for(lambda: guard_finished(port))
