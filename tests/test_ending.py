"""What an Ending knows: why the print ended, where the bed is, and whether the part is whole."""
import threading
import time
from types import SimpleNamespace

import pytest

from test_printjob import (BODY, END, LONG, START, Running, at_descent, at_homing, at_printing, boss, carried_out, is_off,
                           job_from, moves, plain, port, wait_for)
from vector3 import link as L
from vector3 import printjob as P
from vector3.gate import Gate
from vector3.safety import Stopped

SHORT = START + moves(1, 5) + END
TO_THE_BOTTOM = "G28 Z", "G28 Y", "G1 Y135 F3000"
LAST = "M107", "M84"


@pytest.fixture(autouse=True)
def paper_is_pretend(monkeypatch):
    """Paper's port is only a name. Without this it counts as real: see ports.is_real()."""
    from vector3 import pretend
    monkeypatch.setitem(pretend._made, "paper", {"paper"})


class Paper:
    """A supervisor and a link in one that only write down what is sent. `at` is the number
    of the command that goes wrong, or that Cancel is pressed after."""

    def __init__(self, job, at=None, then="fail"):
        self.gate, self.at, self.then = Gate(), at, then
        self.gate.reset()
        self.gate.choose_material("PLA")
        self.gate.unknown = ""
        self.link, self.state, self.restarts, self.port = self, L.READY, 0, "paper"
        self.last_stop, self.poll, self.now = None, 0, 0.0
        self.on_event = lambda kind, detail: None
        self.sent, self.confirmed = [], []
        self.run = P.PrintRun(self, job, True)

    def clock(self):
        self.now += 0.3
        return self.now

    def print_line(self, command, timeout):
        self.sent.append(command)
        if len(self.sent) - 1 == self.at and self.then == "fail":
            raise L.NotAnswering("No reply.")
        self.gate.sending(command)
        self.confirmed.append(command)
        if len(self.sent) - 1 == self.at:
            self.run.cancel()

    def print_temperatures(self, timeout):
        state = self.gate.state
        return L.Temperatures(int(state.nozzle_target or 20), int(state.bed_target or 20))

    def stop(self, reason):
        self.last_stop = Stopped(reason, True, "asked")
        return self.last_stop

    def begin_print(self):
        pass

    def end_print(self):
        pass

    def expect_busy(self, seconds):
        pass


def on_paper(job, at=None, then="fail"):
    paper = Paper(job, at, then)
    return paper, paper.run.run()


def in_file(job):
    return [step.command for step in job.steps if not step.waits]


def last_plastic(commands):
    """Where the last line is that pushes filament out, in a file that counts E upwards."""
    return max(at for at, command in enumerate(commands)
               if command.startswith("G1") and " E" in command and "E-" not in command)


# ---- what is sent, written out as it was before these facts were kept ---------
BEGIN = ("M104 S0", "M140 S0", "G90", "M82", "G92 E0")


def test_a_finished_print_sends_what_it_always_did(tmp_path):
    job = job_from(tmp_path, SHORT)
    paper, ending = on_paper(job)
    assert ending.kind == P.FINISHED
    assert paper.sent == [*BEGIN, *in_file(job), "M104 S0", "M140 S0", *TO_THE_BOTTOM, *LAST]


def test_a_cancelled_print_sends_what_it_always_did(tmp_path):
    job = job_from(tmp_path, SHORT)
    whole = [*BEGIN, *in_file(job)]
    for at in range(len(whole)):
        paper, ending = on_paper(job, at, "cancel")
        sent = whole[:at + 1]
        moved = "G28" in sent
        # Straight after homing the bed is still at the bottom, so it is not homed again.
        still_down = moved and not any(" Z" in command for command in sent if command.startswith("G1"))
        down = TO_THE_BOTTOM[1:] if still_down else TO_THE_BOTTOM if moved else ()
        # The five at the beginning always go together.
        assert paper.sent == [*whole[:max(at + 1, len(BEGIN))], "M104 S0", "M140 S0", *down, *LAST], at
        # After the very last line there is nothing left to cancel.
        assert ending.kind == (P.CANCELLED if at < len(whole) - 1 else P.FINISHED)


def test_a_failed_print_sends_nothing_more(tmp_path):
    job = job_from(tmp_path, SHORT)
    whole = on_paper(job)[0].sent
    for at in range(len(whole)):
        paper, ending = on_paper(job, at)
        assert paper.sent == whole[:at + 1] and ending.kind == P.FAILED


def test_a_stopped_print_only_gets_heat_off_and_motors_off(tmp_path, port, boss):
    job = job_from(tmp_path, START + LONG + END)
    running = Running(boss, job)
    at_printing(port, running)
    boss.stop()
    assert running.wait().kind == P.STOPPED
    ran = carried_out(port.printer)
    whole = [*BEGIN, *in_file(job)]
    assert ran[-3:] == ["M104 S0", "M140 S0", "M84"]
    assert ran[-len(ran) + ran.index("G90") - 2:-3] == whole[:len(ran) - ran.index("G90") - 1]


# ---- the facts, whichever command goes wrong ----------------------------------
FILES = {
    "ours": SHORT,
    "no homing at the end": START + moves(1, 5) + "M84\n",
    "ends with a pause": START + moves(1, 5) + "G4 S1\nG1 X5 F3000\n",
    "goes down by itself": START + moves(1, 5) + "G1 Z130 F3000\nG1 X5\n",
    "homes at the end": START + moves(1, 5) + "G28\n",
    "homes, then one more line": START + moves(1, 5) + "G28 X Y\nG1 X30 Y30 E0.5 F3000\nG1 X5\n",
}


@pytest.mark.parametrize("then", ["fail", "cancel"])
@pytest.mark.parametrize("text", FILES.values(), ids=FILES)
def test_the_facts_at_every_command(tmp_path, text, then):
    job = job_from(tmp_path, text)
    whole = on_paper(job)[0].sent
    end_of_file = len(BEGIN) + len(in_file(job))
    last = last_plastic(whole[:end_of_file])
    first = next(at for at, command in enumerate(whole) if " E0.1" in command)
    seen = set()
    for at in range(len(whole) if then == "fail" else end_of_file - 1):
        paper, ending = on_paper(job, at, then)
        sent, done = paper.sent, paper.confirmed
        assert ending.plastic == (at >= first), at
        waited = [n for n, command in enumerate(done) if command.startswith(("G28", "G4"))]
        # The bed is homed after a Cancel too, but that does not make a part whole.
        all_fed = at >= last if then == "cancel" else len(done) > last
        assert ending.complete == (all_fed and any(n > last for n in waited)), at
        if then == "cancel":
            assert ending.bed == (P.LOWERED if "G1 Y135 F3000" in sent else P.NOT_MOVED), at
            assert ending.reason == ""
        else:
            shutdown = done[end_of_file:]
            down = "G28 Z" in shutdown or "G28 Y" in shutdown or (
                # Homed as the last move of the file: nothing can be going on any more.
                text.endswith("G28\n") and shutdown[:2] == ["M104 S0", "M140 S0"] and len(sent) > end_of_file + 2)
            moved = any(command.startswith(("G1", "G28")) for command in sent)
            assert ending.bed == (P.LOWERED if down else P.NOT_LOWERED if moved else P.NOT_MOVED), at
            assert ending.reason == "No reply."
        assert ending.lost == ""
        seen.add((ending.bed, ending.plastic, ending.complete))
    assert len(seen) >= 3


def test_a_part_too_tall_to_lower(tmp_path):
    job = job_from(tmp_path, START + moves(1, 5) + "G1 Z130\nG1 X30 E0.5\n" + END.replace("Z5", "Z0"))
    paper, ending = on_paper(job)
    assert "G28 Z" not in paper.sent and (ending.kind, ending.bed) == (P.FINISHED, P.NOT_LOWERED)
    assert ending.complete                              # by the G28 X Y in the file's end
    paper, ending = on_paper(job, len(paper.sent) - 9, "cancel")
    assert "G28 Z" not in paper.sent and (ending.kind, ending.bed) == (P.CANCELLED, P.NOT_MOVED)
    assert ending.plastic


def test_an_ending_made_elsewhere_promises_nothing():
    ending = P.Ending(P.FAILED, "", "", True)
    assert (ending.reason, ending.bed, ending.plastic, ending.complete, ending.lost) \
        == ("", P.NOT_LOWERED, True, False, "")


# ---- on the pretend printer ---------------------------------------------------
def facts(ending):
    return ending.bed, ending.plastic, ending.complete, ending.lost


def during(command, port, running):
    """The printer has begun with it."""
    wait_for(lambda: command in map(plain, port.printer.executed))


def pull_out(port, boss):
    port.unplug()


def restart(port, boss):
    with port.lock:
        port.printer.reset()


def stop(port, boss):
    boss.stop()


STOPS = {"stop": (stop, P.STOPPED, "Stopped by you.", ""),
         "cable": (pull_out, P.FAILED, "Lost the connection", P.CONNECTION),
         "restart": (restart, P.FAILED, "The printer restarted by itself.", P.RESTARTED)}
however = pytest.mark.parametrize("what, kind, reason, lost", STOPS.values(), ids=STOPS)


def test_finished_and_cancelled(tmp_path, port, boss):
    ending = Running(boss, job_from(tmp_path)).wait()
    assert facts(ending) == (P.LOWERED, True, True, "") and ending.reason == ""
    running = Running(boss, job_from(tmp_path))
    port.printer.executed.clear()
    at_homing(port, running)
    running.run.cancel()
    ending = running.wait()
    assert facts(ending) == (P.LOWERED, False, False, "") and ending.reason == ""


@however
def test_while_the_bed_is_going_down(tmp_path, port, boss, what, kind, reason, lost):
    running = Running(boss, job_from(tmp_path))
    during("G28 Z", port, running)
    what(port, boss)
    ending = running.wait()
    assert ending.kind == kind and ending.reason.startswith(reason)
    assert facts(ending) == (P.NOT_LOWERED, True, True, lost)       # G28 X Y was over: it is whole


@however
def test_once_the_bed_is_down(tmp_path, port, boss, what, kind, reason, lost):
    # Without an end of its own, so that the bed has a long way to go in Y as well.
    running = Running(boss, job_from(tmp_path, START + BODY + "G1 X20 Y138 F3000\n"))
    during("G28 Y", port, running)
    what(port, boss)
    ending = running.wait()
    assert ending.kind == kind and ending.reason.startswith(reason)
    assert facts(ending) == (P.LOWERED, True, True, lost)


@however
def test_in_the_middle_of_a_print(tmp_path, port, boss, what, kind, reason, lost):
    running = Running(boss, job_from(tmp_path, START + LONG + END))
    at_printing(port, running)
    what(port, boss)
    ending = running.wait()
    assert ending.kind == kind and ending.reason.startswith(reason)
    assert facts(ending) == (P.NOT_LOWERED, True, False, lost)


@however
def test_before_the_first_plastic(tmp_path, port, boss, what, kind, reason, lost):
    running = Running(boss, job_from(tmp_path))
    at_homing(port, running)
    what(port, boss)
    ending = running.wait()
    assert ending.kind == kind and ending.reason.startswith(reason)
    assert facts(ending) == (P.NOT_LOWERED, False, False, lost)


def test_stop_with_the_cable_out_as_well(tmp_path, port, boss):
    """The first stop is the reason, and that the printer has gone is still known."""
    running = Running(boss, job_from(tmp_path, START + LONG + END))
    at_printing(port, running)
    ask_off = boss._ask_off

    def too_late():
        boss._ask_off = ask_off       # only once: the watchdog goes on trying
        time.sleep(0.5)         # the print has already ended by the Stop, and knows of no cable
        port.unplug()
        return ask_off()

    boss._ask_off = too_late
    boss.stop()
    ending = running.wait()
    assert ending.kind == P.STOPPED and ending.reason == "Stopped by you." and not ending.heaters_off
    assert ending.lost == P.CONNECTION
    port.plug_in()
    wait_for(lambda: boss.last_stop.heaters_off)


def test_a_cable_that_is_soon_back_was_still_lost(tmp_path, port, boss):
    running = Running(boss, job_from(tmp_path, START + LONG + END))
    at_printing(port, running)
    port.unplug()
    wait_for(lambda: boss.link.state == L.DISCONNECTED or boss.gate.stopped)
    port.plug_in()
    ending = running.wait()
    assert ending.kind == P.FAILED and ending.heaters_off and is_off(port)
    assert ending.lost == P.CONNECTION


def test_a_mistake_in_the_app_is_a_reason_too(tmp_path, port, boss):
    running = Running(boss, job_from(tmp_path))
    at_descent(port, running)
    running.run.on_progress = lambda progress: 1 / 0
    ending = running.wait()
    assert "wrong in the app" in ending.reason and ending.lost == "" and ending.heaters_off


# ---- a fault and STOP at the same moment --------------------------------------
HOT = "The nozzle is too hot: 230 C when set to 190 C."


@pytest.mark.parametrize("later", [0, 0.01, 0.03, 0.1, 0.5])
def test_stop_just_after_a_fault_does_not_hide_it(tmp_path, port, boss, later):
    running = Running(boss, job_from(tmp_path, START + LONG + END))
    at_printing(port, running)
    fault = threading.Thread(target=boss.stop, args=(HOT,))
    fault.start()
    wait_for(lambda: boss.gate.stopped)
    time.sleep(later)
    boss.stop()
    fault.join()
    ending = running.wait()
    assert (ending.kind, ending.reason) == (P.FAILED, HOT) and ending.detail.startswith(HOT)
    assert ending.heaters_off and is_off(port)


def test_a_fault_just_after_stop_is_named_as_well(tmp_path, port, boss):
    """Found before the STOP, but it had to wait until that was over."""
    running = Running(boss, job_from(tmp_path, START + LONG + END))
    at_printing(port, running)
    fault = threading.Thread(target=boss.stop, args=(HOT,))
    ask_off = boss._ask_off

    def meanwhile():
        boss._ask_off = ask_off
        fault.start()
        time.sleep(0.01)
        return ask_off()

    boss._ask_off = meanwhile
    boss.stop()
    fault.join()
    ending = running.wait()
    assert (ending.kind, ending.reason) == (P.FAILED, HOT) and ending.heaters_off and is_off(port)


@pytest.mark.parametrize("place", [at_homing, at_printing])
def test_stop_alone_is_no_fault(tmp_path, port, boss, place):
    """Also while homing, when it has to close the port itself and restart the printer."""
    if place is at_homing:              # cold, or the watchdog may have something to say (B87)
        port.printer.nozzle.temp = port.printer.bed.temp = 25
    heard = []
    boss.on_event = tell = lambda kind, detail: heard.append(kind)
    running = Running(boss, job_from(tmp_path, START + LONG + END))
    place(port, running)
    boss.stop()
    boss.stop()
    ending = running.wait()
    assert (ending.kind, ending.reason, ending.lost) == (P.STOPPED, "Stopped by you.", "")
    assert heard.count("stopping") == heard.count("stopped") == 2 and boss.on_event is tell


def test_stop_after_the_cable_came_out(tmp_path, port, boss):
    running = Running(boss, job_from(tmp_path, START + LONG + END))
    at_printing(port, running)
    port.unplug()
    boss.stop()
    ending = running.wait()
    assert ending.kind == P.FAILED and ending.reason.startswith("Lost the connection")
    assert ending.lost == P.CONNECTION and not ending.heaters_off
    port.plug_in()
    wait_for(lambda: boss.last_stop.heaters_off)


def test_a_fault_that_waits_for_the_stop_to_finish_is_heard(tmp_path):
    paper = Paper(job_from(tmp_path, SHORT))
    send = paper.print_line

    def print_line(command, timeout):
        if len(paper.sent) == 20:
            paper.on_event("stopping", "Stopped by you.")
            paper.last_stop = Stopped("Stopped by you.", True, "asked")
            threading.Timer(0.02, paper.on_event, ("stopping", HOT)).start()
            raise L.PrintEnded("The print was ended.")
        send(command, timeout)

    paper.print_line = print_line
    ending = paper.run.run()
    assert (ending.kind, ending.reason) == (P.FAILED, HOT)


def test_stop_and_then_closing_the_app_is_no_fault(tmp_path, port, boss):
    running = Running(boss, job_from(tmp_path, START + LONG + END))
    at_printing(port, running)
    stop = threading.Thread(target=boss.stop)
    stop.start()
    wait_for(lambda: boss.gate.stopped)
    assert boss.close().heaters_off
    stop.join()
    ending = running.wait()
    assert (ending.kind, ending.reason) == (P.STOPPED, "Stopped by you."), ending
