"""Stop, the watchdog and the crash guard, against the pretend printer."""
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from vector3 import safety
from vector3.fake_printer import TICK, FakePort, FakePrinter
from vector3.gate import Gate, Refused
from vector3.link import DISCONNECTED, CannotConnect, LinkError, PrinterLink
from vector3.safety import HeaterWatch, Supervisor, too_warm

SPEED = 25
# A guard is usually done in 5 seconds. If this Mac is busy just as it opens the
# port, it can miss the sped-up "start", and then waits 25 seconds to try again.
GUARD_TIME = 40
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


def test_a_restart_by_stop_turns_the_heat_off_before_asking_what_it_is(boss, port, events):
    heat(boss, port, 60)
    port.printer.hood_up()                  # so that Stop has to restart it
    assert boss.stop().how == "restarted"
    assert boss.gate.unknown                # no answer yet, so it is not trusted
    boss.carry_on()
    with pytest.raises((Refused, LinkError)):
        boss.link.ask("M104 S190")
    assert is_off(port)
    ran = len(port.printer.executed)
    port.printer.close_hood()
    wait_for(lambda: not boss.gate.unknown)
    assert ("identified", "") in events
    after = port.printer.executed[ran:]
    assert "M115" in after and "M104 S0" in after[:after.index("M115")]
    heat(boss, port)


def test_stop_still_works_on_something_that_is_not_a_vector_3(boss, port):
    boss.close()
    port.printer.about = "FIRMWARE_NAME:Marlin"
    boss.connect()
    for command in ("M104 S190", "M140 S50", "G28"):
        with pytest.raises(Refused, match="Marlin"):
            boss.link.ask(command)
    port.printer.nozzle.target = 190        # hot for some other reason
    assert boss.stop().how == "asked" and is_off(port)
    port.printer.nozzle.target = 190
    port.printer.hood_up()
    assert boss.stop().heaters_off and is_off(port)
    port.printer.close_hood()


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


def low_watch(target=190):
    """One that has just reached its heat, 100 seconds after it was switched on."""
    w = HeaterWatch("nozzle", 15, 45, [5, 45], 15, 20, low=Gate().limits.watchdog)
    assert w.check(0, 20, target, False) is None and w.check(40, target - 3, target, False) is None
    assert w.check(100, target, target, False) is None
    return w


def alarm(w, readings, target=190, fan=False, start=101):
    """(seconds, words) of the first alarm, one reading a second. None if there is none."""
    for now, reading in enumerate(readings):
        words = w.check(start + now, reading, target, fan)
        if words:
            return now, words
    return None


@pytest.mark.parametrize("target", [180, 190, 210])
@pytest.mark.parametrize("below", [6, 9, 14])
def test_a_sensor_stuck_a_little_low_is_noticed(target, below):
    seconds, words = alarm(low_watch(target), [target - below] * 200, target)
    assert seconds == 60
    assert words == (
        f"The nozzle read {target - below} °C, {below} below its setting, for 60 seconds. The "
        "sensor may be loose or the heater weak. Look at them once everything is cold. If it happens "
        "again, do not print until you know why.")


def test_a_sensor_that_sinks_slowly_is_noticed():
    assert alarm(low_watch(), [190 - now // 10 for now in range(300)])[0] == 120


def test_a_little_low_is_no_alarm_when_it_is_ordinary():
    assert alarm(low_watch(), [185] * 2000) is None                         # only 5 below
    assert alarm(low_watch(), ([184] * 59 + [185]) * 20) is None            # never for 60 s
    assert alarm(low_watch(), [181] * 2000, fan=True) is None               # the fan does that
    assert alarm(low_watch(225), [215] * 2000, 225) is None                 # not for ABS


def test_low_counts_from_when_the_fan_goes_off():
    w = low_watch()
    assert alarm(w, [181] * 500, fan=True) is None
    assert alarm(w, [181] * 200, start=601)[0] == 60
    w = low_watch()
    for start in range(101, 1001, 60):      # never off for long enough
        assert alarm(w, [181] * 59, start=start) is None
        assert w.check(start + 59, 181, 190, True) is None


def test_a_new_setting_is_not_too_low_while_the_nozzle_is_on_its_way():
    w = low_watch()
    assert alarm(w, [190 + now // 8 for now in range(140)], 210) is None    # slowly up
    assert alarm(w, [210] * 50 + [204] * 59 + [210], 210, start=241) is None
    # Turned down, a healthy nozzle dips. 74 s was the longest that was calculated.
    w = low_watch(210)
    dip = [210 - now * 2 for now in range(10)] + [190] * 56 + [183] * 74 + [190] * 100
    assert alarm(w, dip, 190) is None
    # But a sensor that is stuck there is noticed all the same.
    w = low_watch(210)
    assert alarm(w, dip[:70] + [183] * 300, 190)[0] == 120 + 60


def test_the_old_limit_is_no_weaker():
    """15 or more below for 20 s, with the fan on or off."""
    for fan in (True, False):
        seconds, words = alarm(low_watch(), [175] * 21 + [174] * 30, fan=fan)
        assert seconds == 21 + 21 and "has cooled to 174 C" in words


def test_the_app_notices_a_stuck_sensor_with_the_fan_off(boss, port, events):
    boss.link.ask("M107")
    heat(boss, port, 185)
    wait_for(lambda: boss._watches[0].reached)
    port.printer.nozzle.stuck_at = 182
    wait_for(lambda: stops(events))
    assert stops(events)[0].reason.startswith("The nozzle read 182 °C, 8 below its setting, for 60 s")
    assert stops(events)[0].heaters_off and is_off(port)


def test_the_app_leaves_the_same_reading_alone_with_the_fan_on(boss, port, events):
    boss.link.ask("M107")
    heat(boss, port, 185)
    wait_for(lambda: boss._watches[0].reached)
    boss.link.ask("M106 S255")
    port.printer.nozzle.stuck_at = 182
    since = boss.clock()
    wait_for(lambda: boss.clock() > since + 90)
    assert not stops(events) and boss._watches[0].reached


def test_the_printer_starts_with_its_fan_on(boss):
    assert boss.gate.state.fan
    for command, on in (("M107", False), ("M106 S90", True), ("M106 S0", False), ("M106", True)):
        boss.link.ask(command)
        assert boss.gate.state.fan == on, command
    boss.link.ask("M107")
    boss.gate.reset()                       # as after a restart
    assert boss.gate.state.fan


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
import os
from vector3 import pretend
pretend.add(sys.argv[1], os.readlink(sys.argv[1]))          # as if this app had started it: see ports.is_real()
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


# ---- the app and the guard taking turns with the port ------------------------
# Run by the test, the test's app and the guard alike. Every use of the port is
# marked, and two at once leaves a file behind, however short it was.
ONE_AT_A_TIME = """
import fcntl, serial
class Marked(serial.Serial):
    mark = None
    def open(self):
        self.mark = open(self.port + ".used", "w")
        try:
            fcntl.flock(self.mark, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            open(self.port + ".clash", "w").close()
        try:
            super().open()
        except BaseException:
            self.mark.close()
            raise
    def close(self):
        super().close()
        if self.mark:
            self.mark.close()
serial.Serial = Marked
"""


@pytest.fixture
def marked(port, tmp_path, monkeypatch):
    """The path of a guard whose use of the port is checked against ours."""
    import serial
    guard = tmp_path / "marked_guard.py"
    guard.write_text(f"{ONE_AT_A_TIME}\nimport runpy\n"
                     f"runpy.run_path({str(safety.GUARD)!r}, run_name='__main__')\n")
    monkeypatch.setattr(serial, "Serial", serial.Serial)        # put back afterwards
    exec(ONE_AT_A_TIME, {})
    monkeypatch.setattr(safety, "GUARD", guard)
    yield guard
    subprocess.run(["pkill", "-KILL", "-f", f"guard.py {port.path}"])
    assert not os.path.exists(port.path + ".clash"), "two programs used the port at once"


@pytest.fixture
def failed(marked, boss, port):
    """The cable came out while hot and closing failed: the guard has the port."""
    heat(boss, port, 60)
    port.unplug()
    result = boss.close()
    assert not result.heaters_off and "POWER SWITCH" in result.message
    assert port.printer.nozzle.target == 190
    return boss


def watchdogs():
    return sum(t.name == "watchdog" for t in threading.enumerate())


def works_undisturbed(boss, port, seconds=1.5):
    """Connected, able to heat, and nobody else restarts the printer."""
    assert not boss.danger and watchdogs() == 1
    connections = port.connections
    boss.link.ask("M104 S190")
    time.sleep(seconds)                     # the old guard tried about once a second
    assert port.connections == connections and boss.link.restarts == 0
    assert port.printer.nozzle.target == 190, boss.last_stop


def test_marking_notices_two_at_once(port, monkeypatch):
    import serial
    monkeypatch.setattr(serial, "Serial", serial.Serial)
    exec(ONE_AT_A_TIME, {})
    with serial.Serial(port.path), serial.Serial(port.path):
        assert os.path.exists(port.path + ".clash")


def test_reconnecting_after_a_failed_close(failed, port):
    guard = failed._guard
    port.plug_in()
    failed.connect()
    works_undisturbed(failed, port)
    assert failed._guard is guard           # it handed over; there is no second one


def test_reconnecting_while_the_guard_is_restarting_the_printer(failed, port):
    port.printer.silent = True              # keeps the guard waiting for the start
    connections = port.connections
    port.plug_in()
    wait_for(lambda: port.connections > connections)
    port.printer.silent = False
    failed.connect()
    works_undisturbed(failed, port)


@pytest.mark.parametrize("retry", ["connect", "close", "stop"])
def test_guard_had_already_turned_the_heat_off(failed, port, retry):
    guard = failed._guard
    port.plug_in()
    assert guard.wait(10) == 0 and is_off(port)
    connections = port.connections
    result = getattr(failed, retry)()
    if retry == "connect":
        works_undisturbed(failed, port)
    else:
        assert result.heaters_off and "Heaters are off" in result.message
        assert port.connections == connections and not failed.danger


@pytest.mark.parametrize("retry", ["close", "stop"])
def test_trying_again_to_turn_the_heat_off(failed, port, retry):
    guard = failed._guard
    assert not getattr(failed, retry)().heaters_off         # the cable is still out
    assert guard.poll() is None and failed.danger
    port.plug_in()
    assert getattr(failed, retry)().heaters_off
    assert is_off(port) and not failed.danger
    assert guard.wait(5) == 0 and failed.link.state == DISCONNECTED


def test_failed_reconnect_hands_the_port_back(failed, port):
    with pytest.raises(CannotConnect, match="POWER SWITCH"):
        failed.connect()
    assert failed.danger and watchdogs() == 0
    port.plug_in()                          # and now without any help from the app
    assert failed._guard.wait(GUARD_TIME) == 0
    assert is_off(port)


def test_connecting_to_another_port_leaves_the_guard_at_work(failed, port):
    guard = failed._guard
    with FakePort(speed=SPEED) as other:
        failed.port = other.path
        failed.connect()
        works_undisturbed(failed, other)
        assert guard.poll() is None and port.printer.nozzle.target == 190
        port.plug_in()
        assert guard.wait(GUARD_TIME) == 0 and is_off(port)
        works_undisturbed(failed, other, 0.3)
        failed.close()


def test_new_guard_if_the_old_one_gave_up(failed, port):
    old = failed._guard
    old.kill()
    old.wait()
    with pytest.raises(CannotConnect):
        failed.connect()
    assert failed._guard is not old
    port.plug_in()
    assert failed._guard.wait(GUARD_TIME) == 0
    assert is_off(port)


def test_new_guard_if_it_dies_before_closing_fails(marked, boss, port):
    heat(boss, port, 60)
    port.unplug()
    old = boss._guard
    old.kill()
    old.wait()
    assert not boss.close().heaters_off
    port.plug_in()
    assert boss._guard.wait(GUARD_TIME) == 0
    assert is_off(port)


def test_guard_that_does_not_let_go_keeps_the_port(failed, port):
    guard = failed._guard
    guard.send_signal(signal.SIGSTOP)
    port.plug_in()
    with pytest.raises(CannotConnect, match="guard is still busy.*POWER SWITCH"):
        failed.connect()
    assert not failed.stop().heaters_off
    assert failed.link.state == DISCONNECTED
    guard.send_signal(signal.SIGCONT)       # it now answers the old requests late
    assert guard.wait(GUARD_TIME) == 0 and is_off(port)
    failed.connect()
    works_undisturbed(failed, port)


def test_second_connect_is_refused_and_harmless(marked, boss, port):
    boss.stop()
    with pytest.raises(CannotConnect, match="Already connected"):
        boss.connect()
    with pytest.raises(Refused, match="Stopped"):           # still stopped
        boss.link.ask("M104 S190")
    boss.carry_on()
    works_undisturbed(boss, port, 0.3)


def test_second_connect_after_losing_the_connection(marked, boss, port):
    boss.link.disconnect()
    with pytest.raises(CannotConnect, match="Already connected"):
        boss.connect()
    assert watchdogs() == 1
    boss.close()
    boss.connect()
    works_undisturbed(boss, port, 0.3)


def test_many_connects_at_once(marked, boss, port):
    boss.close()
    refused = []

    def connect():
        try:
            boss.connect()
        except CannotConnect as reason:
            refused.append(reason)
    threads = [threading.Thread(target=connect) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(20)
    assert len(refused) == 3
    works_undisturbed(boss, port, 0.3)


def test_stop_while_connecting_leaves_nothing_open(marked, boss, port):
    boss.close()
    refused = []
    worker = threading.Thread(target=lambda: refused.append(pytest.raises(LinkError, boss.connect)))
    connections = port.connections
    worker.start()
    wait_for(lambda: port.connections > connections)
    assert boss.stop().heaters_off
    worker.join(20)
    assert refused and boss.link.state == DISCONNECTED and watchdogs() == 0
    boss.connect()
    works_undisturbed(boss, port, 0.3)


def test_stop_when_disconnected_leaves_the_port_alone(marked, boss, port):
    boss.close()
    connections = port.connections
    assert boss.stop().how == "never on"
    assert port.connections == connections


def test_app_started_again_waits_for_the_old_guard(marked, port, tmp_path):
    app = start_app(port, tmp_path)
    port.unplug()
    app.kill()
    app.wait()
    link = PrinterLink(log_dir=tmp_path, start_timeout=3, quiet=0.1, gate=Gate())
    again = Supervisor(port.path, link, guard_args=("--quiet",))
    with pytest.raises(CannotConnect, match="already in use"):
        again.connect()
    port.plug_in()
    wait_for(lambda: is_off(port))
    wait_for(lambda: guard_finished(port))
    again.connect()
    assert again.close().heaters_off


# The app closes and reconnects with the cable out, and dies at the given point.
HANDOVER_APP = APP.split("print(")[0].replace("import sys, time", """
import os, sys, time
from pathlib import Path
from vector3 import safety
safety.GUARD = Path(sys.argv[4])
""" + ONE_AT_A_TIME).replace("start_timeout=5", "start_timeout=3").replace('"1.5"', 'sys.argv[7]') + """
point, how = sys.argv[5], int(sys.argv[6])
def here(name):
    if name == point:
        print("DYING", flush=True)
        os.kill(os.getpid(), how)
        time.sleep(60)
def wrap(thing, name, label):
    real = getattr(thing, name)
    def wrapped(*args):
        step = label(*args)
        here("before " + step)
        result = real(*args)
        here("after " + step)
        return result
    setattr(thing, name, wrapped)
said = []
def telling(word):
    said.append(word)
    return f"{word} ({said.count(word)})"
print("READY", flush=True)
sys.stdin.readline()
wrap(s, "_tell_guard", telling)
wrap(s, "_guard_answers", lambda request: "the answer")
s.close()
real = link.connect
def connect(port):
    here("before opening")
    try:
        real(port)
    finally:
        here("after opening")
link.connect = connect
try:
    s.connect()
except Exception:
    pass
here("the end")
"""


@pytest.fixture
def handover(marked, port, tmp_path):
    """Starts that app, makes closing fail, and returns once it is dying."""
    apps = []

    def run(point, how, trouble, patience=4.5):
        app = subprocess.Popen(
            [sys.executable, "-c", HANDOVER_APP, port.path, str(tmp_path), "hot", str(marked),
             point, str(int(how)), str(patience)], cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, text=True)
        apps.append(app)
        assert app.stdout.readline() == "READY\n"
        trouble()
        app.stdin.write("go\n")
        app.stdin.flush()
        assert app.stdout.readline() == "DYING\n", f"it ended early: {app.wait(5)}"
    yield run
    for app in apps:
        app.kill()
        app.communicate()


@pytest.mark.parametrize("how", [signal.SIGKILL, signal.SIGSTOP])
@pytest.mark.parametrize("point", [
    "before yours (1)", "after yours (1)", "before mine 1 (1)", "after mine 1 (1)",
    "after the answer", "before opening", "after opening", "before yours (2)",
    "after yours (2)", "the end"])
def test_app_dying_or_freezing_during_the_handover(handover, port, point, how):
    handover(point, how, port.unplug)
    assert port.printer.nozzle.target == 190            # nobody has turned it off yet
    port.plug_in()
    wait_for(lambda: is_off(port))
    wait_for(lambda: guard_finished(port))


def test_app_dying_after_interrupting_the_guard(handover, port):
    """The guard let go in the middle of a restart, so it must do it again."""
    def hang():
        port.printer.silent = True
    connections = port.connections
    handover("after the answer", signal.SIGKILL, hang, patience=20)     # closing is slow here
    port.printer.silent = False             # the guard starts again in half a second
    before = port.connections
    assert before > connections
    wait_for(lambda: guard_finished(port))
    assert port.connections > before and is_off(port)


# ---- heat-off that was sent but never confirmed ------------------------------
def off_is_lost(boss, port, trouble="hood"):
    """The nozzle's heat-off is sent by a panel, but never gets to the printer."""
    boss.link.ask("M104 S190")
    if trouble == "silent":
        port.printer.silent = True
    else:
        port.printer.hood_up()
    with pytest.raises(LinkError):
        boss.link.ask("M104 S0", timeout=0.1)
    assert not boss.gate.state.heating and port.printer.nozzle.target == 190
    if trouble == "cable":
        port.unplug()


def confirmed_cold(boss):
    boss.link.ask("M104 S0")
    boss.link.ask("M140 S0")
    wait_for(lambda: not boss._maybe_hot, 3)


@pytest.mark.parametrize("trouble", ["hood", "silent", "cable"])
def test_lost_heat_off_ends_in_stop(boss, port, events, trouble):
    off_is_lost(boss, port, trouble)
    wait_for(lambda: stops(events))
    result = stops(events)[0]
    if trouble == "hood":
        assert result.how == "restarted" and is_off(port)
    else:
        assert not result.heaters_off and "POWER SWITCH" in result.message


def test_lost_heat_off_waits_for_an_announced_long_job(boss, port, events):
    boss.expect_busy(60)
    off_is_lost(boss, port)
    time.sleep(45 / SPEED)
    assert not stops(events) and boss._maybe_hot
    expect_stop(events, port, "stopped answering")


def test_one_heater_off_and_the_other_off_lost(boss, port, events):
    boss.link.ask("M140 S50")
    boss.link.ask("M104 S190")
    boss.link.ask("M104 S0")
    port.printer.hood_up()
    with pytest.raises(LinkError):
        boss.link.ask("M140 S0", timeout=0.1)
    assert port.printer.bed.target == 50
    expect_stop(events, port, "stopped answering")


@pytest.mark.parametrize("lost", ["M104 S0", "M140 S0"])
def test_both_heaters_must_confirm(boss, port, events, monkeypatch, lost):
    real = boss.link.ask

    def ask(command, *args, **more):
        if command == lost:
            raise LinkError("No reply.")
        return real(command, *args, **more)
    heat(boss, port)
    boss.link.ask("M104 S0")
    boss.link.ask("M140 S0")
    boss._before_heating()                  # as if neither had been confirmed yet
    monkeypatch.setattr(boss.link, "ask", ask)
    time.sleep(0.3)
    assert boss._maybe_hot
    monkeypatch.undo()
    wait_for(lambda: not boss._maybe_hot, 3)


@pytest.mark.parametrize("trouble", ["hood_up", "unplug", "unplug_nozzle", "guard"])
def test_no_alarm_once_heat_off_is_confirmed(boss, port, events, trouble):
    heat(boss, port, 60)
    confirmed_cold(boss)
    if trouble == "guard":
        boss._guard.kill()
    else:
        getattr(port if trouble == "unplug" else port.printer, trouble)()
    time.sleep(90 / SPEED)
    assert not stops(events) and not boss.danger
    if trouble == "unplug":
        assert boss.stop().how == "never on"


def test_heating_again_after_a_confirmed_off_is_watched(boss, port, events):
    heat(boss, port)
    confirmed_cold(boss)
    boss.link.ask("M104 S190")
    assert boss._maybe_hot
    port.printer.hood_up()
    expect_stop(events, port, "stopped answering")


def test_confirming_never_cancels_new_heating(boss, port, events):
    for _ in range(40):
        boss.link.ask("M104 S0")
        time.sleep(0.02)                    # so that the watchdog is often mid-check
        boss.link.ask("M104 S190")
        time.sleep(0.03)
        assert boss._maybe_hot and port.printer.nozzle.target == 190
    assert not stops(events)


def test_stop_beginning_is_not_mistaken_for_a_stuck_heater(boss, port, events):
    off_is_lost(boss, port)
    boss.gate.stopped = True                # the first thing stop() does
    wait_for(lambda: stops(events))
    assert stops(events)[0].heaters_off and not boss._still_heating


def test_print_that_ends_with_heat_off_counts_as_cold(boss, port, events):
    from printrun import gcoder
    boss.link.ask("G28", timeout=10)
    lines = ["M104 S190", *["G1 X5 F600", "G1 X50"] * 20, "M104 S0", "M140 S0"]
    assert boss.link._core.startprint(gcoder.LightGCode(lines))
    wait_for(lambda: boss._maybe_hot)
    wait_for(lambda: not boss._maybe_hot)
    assert sum("G1 X50" in c for c in port.printer.executed) == 20 and is_off(port)
    port.unplug()
    time.sleep(0.3)
    assert not stops(events)


# ---- just after switching off (B28) -----------------------------------------
# Every reading after Stop on the real printer, 2026-12-15, until the app gave up.
REAL_STOP = [106, 108, 109, 110, 113, 114, 116, 118, 120, 125]
# The same for a Stop at 52 C, once a second: up to 84 C, then cooling.
REAL_COOL = [55, 58, 61, 63, 67, 69, 71, 72, 74, 76, 77, 78, 79, 80, 81, 81, 82, 82, 83, 83, 83,
             83, 84, 84, 84, 84, 84, 84, 84, 84, 84, 84, 83, 83, 83, 83, 83, 83, 83, 82, 82, 82,
             82, 82, 81, 81, 81, 81, 80, 80, 80, 80, 80, 79, 79, 79, 79, 78, 78, 78, 78, 78, 77,
             77, 77, 77, 76, 76, 76, 76, 76, 75, 75, 75, 75, 74, 74, 74, 74, 74, 73, 73, 73, 73,
             72, 72, 72, 72, 72, 71, 71, 71, 71, 71, 70, 70, 70, 70, 70, 69, 69, 69, 69, 69, 69,
             68, 68, 68, 68, 68, 67, 67, 67, 67, 67, 66, 66, 66]
REFERENCE = Gate().limits


def off_watch():
    return HeaterWatch("nozzle", 15, 45, [5, 45], 15, 20, REFERENCE.after_off)


def nozzle_heated_to(reading, target=190, slow=False):
    heater = FakePrinter().nozzle
    if slow:                        # heat arrives later than in any real test so far
        heater.power, heater.delay = 3.3, 14.0
    heater.target = target
    while heater.reading < reading:
        heater.step()
    return heater


def first_alarm(heater, seconds=300):
    """(seconds after switching off, reading), or None if there never was one."""
    w = off_watch()
    w.check(-1, heater.reading, 190)
    heater.target = 0
    for now in range(seconds):
        if w.check(now, heater.reading, 0):
            return now, heater.reading
        for _ in range(round(1 / TICK)):
            heater.step()
    return None


def test_the_real_stop_is_no_longer_an_alarm():
    w = off_watch()
    w.check(0, 105, 190)
    assert [w.check(i + 1, t, 0) for i, t in enumerate(REAL_STOP)] == [None] * len(REAL_STOP)


def test_the_real_cooling_is_no_alarm():
    w = off_watch()
    w.check(-1, 49, 190)
    assert [w.check(i * 1.02, t, 0) for i, t in enumerate(REAL_COOL)] == [None] * len(REAL_COOL)


def test_the_slow_nozzle_rises_as_far_as_the_real_one():
    heater = nozzle_heated_to(52, slow=True)
    heater.target, peak = 0, 0
    for _ in range(round(60 / TICK)):
        heater.step()
        peak = max(peak, heater.reading)
    assert peak >= max(REAL_COOL) == 84


@pytest.mark.parametrize("slow", [False, True])
@pytest.mark.parametrize("target", [190, 210])
def test_stopping_at_any_temperature_is_no_alarm(target, slow):
    for reading in range(22, 191):
        assert first_alarm(nozzle_heated_to(reading, target, slow)) is None, reading


def test_heater_stuck_on_is_caught_at_any_temperature():
    for reading in range(25, 191, 5):
        heater = nozzle_heated_to(reading)
        heater.stuck_on = True
        when, shown = first_alarm(heater)
        assert when <= 45 and shown <= 240, (reading, when, shown)


def test_heater_that_stays_level_is_caught():
    w = off_watch()
    w.check(0, 150, 190)
    said = [w.check(now, 150, 0) for now in range(1, 70)]
    assert not any(said[:60]) and any(said[60:])


def test_never_past_the_highest():
    w = off_watch()
    w.check(0, 205, 210)
    assert w.check(1, 206, 0) is None and w.check(5, 225, 0) is None
    assert "still getting hotter" in w.check(6, 226, 0)


def test_usual_rule_returns_once_it_has_cooled():
    w = off_watch()
    w.check(0, 100, 190)
    for now, reading in ((1, 101), (15, 120), (40, 110), (62, 100), (63, 90)):
        assert w.check(now, reading, 0) is None
    assert w.check(90, 106, 0)


def test_false_first_reading_after_a_restart_is_not_believed():
    w = off_watch()
    w.check(0, 180, 190)
    assert [w.check(now, t, 0) for now, t in ((15, 2), (16, 181), (17, 182), (30, 178), (80, 150))] \
        == [None] * 5


def test_stop_by_restarting_while_hot_is_no_alarm(boss, port, events):
    heat(boss, port, 150)
    boss.expect_busy(90)
    boss.link._core.send_now("G28")         # it will not answer until this is done
    time.sleep(0.05)
    boss.stop()
    time.sleep(90 / SPEED)
    assert [each.how for each in stops(events)] == ["restarted"] and not boss.danger


def test_stop_at_105_on_the_whole_app(boss, port, events):
    heat(boss, port, 105)
    boss.stop()
    time.sleep(90 / SPEED)
    assert len(stops(events)) == 1 and stops(events)[0].heaters_off and not boss.danger
    highest = max(detail.nozzle for kind, detail in events if kind == "temperatures")
    assert highest > 125 and port.printer.nozzle.reading < highest and port.connections == 1


def test_temperatures_go_on_after_the_alarm_and_power_off_and_on_puts_it_right(boss, port, events):
    heat(boss, port, 100)
    port.printer.nozzle.stuck_on = True
    boss.stop()
    wait_for(lambda: boss._still_heating and boss.danger)
    count = len(events)
    wait_for(lambda: len([1 for kind, _ in events[count:] if kind == "temperatures"]) > 5)
    assert boss.danger
    port.unplug()                           # the power switch also cuts its USB chip
    port.printer.nozzle.stuck_on = False
    wait_for(lambda: not boss._still_heating)
    assert boss.danger
    port.plug_in()
    wait_for(lambda: not boss.danger, 20)
    assert stops(events)[-1].heaters_off and is_off(port)


# ---- heating again while still warm -------------------------------------------
# Every 4 s from M104 S190 at 177 C on the real printer, 2026-12-16. The heater was fine.
REAL_REHEAT = [177, 176, 174, 170, 167, 164, 162, 161, 160, 160, 161, 161]


def test_reheating_from_warm_looks_like_a_broken_heater():
    """So the panels wait for too_warm() instead, and this rule stays strict."""
    w = off_watch()
    said = [w.check(i * 4.2, t, 190) for i, t in enumerate(REAL_REHEAT)]
    assert not any(said[:-1]) and "not heating up" in said[-1]
    assert too_warm(177) and too_warm(100) and not too_warm(99) and not too_warm(None)
