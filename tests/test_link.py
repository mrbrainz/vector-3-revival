"""The printer link, run against the pretend printer."""
import threading
import time

import pytest
from printrun import gcoder

from vector3 import link as L
from vector3.fake_printer import M115, FakePort
from vector3.gate import NOT_CHECKED, Refused


@pytest.fixture
def port():
    with FakePort(speed=50) as p:
        yield p


@pytest.fixture
def link(port, tmp_path):
    with L.PrinterLink(log_dir=tmp_path, start_timeout=5, quiet=0.1) as made:
        made.gate.choose_material("PLA")
        made.before_heating = lambda: None      # stands in for the watchdog
        made.connect(port.path)
        yield made


def wait_for(check, limit=3):
    end = time.monotonic() + limit
    while not check():
        assert time.monotonic() < end, "timed out"
        time.sleep(0.01)


def test_connects_and_asks(port, link):
    assert link.state == L.READY
    assert link.ask("M114") == ["X:0.00Y:0.00Z:0.00E:0.00", "ok"]
    assert link.ask("M115")[0].startswith("FIRMWARE_NAME:rp3d.com")
    assert port.connections == 1


def test_connecting_only_asks_what_it_is(port, link):
    said = [line.split(maxsplit=2)[1:] for line in link.log_path.read_text().splitlines()]
    assert [words[1].strip() for words in said if words[0] == "sent"] == ["M115"]
    assert said.index(["sent", "M115"]) > said.index(["received", "PrinterHeight: 120.00"])
    assert port.printer.executed == ["M115"] and link.gate.unknown == ""


# ---- is it a Vector 3? -------------------------------------------------------
SAFE = ("M104 S0", "M140 S0", "M84", "M105")
RISKY = ("M104 S190", "M140 S50", "M109 S190", "M190 S50", "G28", "G1 X5", "M106 S255")


def stays_shut(port, link, why):
    """Checked at the link and at the last step before the port."""
    before = len(port.printer.executed)
    for command in RISKY:
        with pytest.raises(Refused, match=why):
            link.ask(command)
        link._core._send(command)
    with pytest.raises(Refused, match=why):
        link.begin_print()
        link.print_line("G28")
    link.end_print()
    for command in SAFE:
        link.ask(command)
    ran = [line.split("*")[0].split(" ", 1)[1] if line.startswith("N") else line
           for line in port.printer.executed[before:]]
    assert set(ran) <= {*SAFE, "M110 N-1"} and set(SAFE) <= set(ran)
    assert port.printer.nozzle.target == 0 and port.printer.bed.target == 0


@pytest.mark.parametrize("change, why", [
    (dict(about=M115.replace("rp3d.com F", "Marlin F")), 'calls itself "Marlin"'),
    (dict(about=M115.replace("TYPE:rp3d", "TYPE:Mendel")), "not answer like a Vector 3"),
    (dict(about=M115.replace("COUNT:1", "COUNT:2")), "not answer like a Vector 3"),
    (dict(about=""), "not answer like a Vector 3"),
    (dict(about="FIRMWARE_NAME:"), "not answer like a Vector 3"),
    (dict(about="FIRMWARE_NAME:rp3d.com"), "not answer like a Vector 3"),
    (dict(height=""), "not answer like a Vector 3"),
    (dict(height="PrinterHeight: nan"), "not answer like a Vector 3"),
    (dict(height="PrinterHeight: 130.00"), "set up for a height of 130 mm"),
])
def test_an_unknown_device_gets_no_heat_and_no_movement(tmp_path, change, why):
    with FakePort(speed=50) as port, \
            L.PrinterLink(log_dir=tmp_path, start_timeout=5, quiet=0.1) as link:
        for name, value in change.items():
            setattr(port.printer, name, value)
        link.banner_wait = 0.5
        link.gate.choose_material("PLA")
        link.before_heating = lambda: None
        link.connect(port.path)
        stays_shut(port, link, why)


def test_no_answer_keeps_it_shut_until_there_is_one(tmp_path):
    with FakePort(speed=50) as port, \
            L.PrinterLink(log_dir=tmp_path, start_timeout=5, quiet=0.1) as link:
        port.printer.hood_up()
        link.gate.choose_material("PLA")
        link.before_heating = lambda: None
        link.connect(port.path)
        assert link.state == L.NOT_ANSWERING and link.gate.unknown == NOT_CHECKED
        with pytest.raises(L.NotAnswering):
            link.ask("M104 S190")
        port.printer.close_hood()
        wait_for(lambda: link.state == L.READY)
        stays_shut(port, link, "does not know yet")     # the late answer alone is not enough
        link.identify()
        assert link.gate.unknown == ""
        link.ask("M104 S190")


def test_every_connection_is_checked_afresh(port, link):
    link.disconnect()
    time.sleep(0.25)                    # let the port really close, as the app does
    port.printer.about = "FIRMWARE_NAME:Marlin"
    link.connect(port.path)
    stays_shut(port, link, "Marlin")


def test_a_loose_sensor_does_not_hide_what_it_is(tmp_path):
    with FakePort(speed=50) as port, \
            L.PrinterLink(log_dir=tmp_path, start_timeout=5, quiet=0.1) as link:
        port.printer.unplug_nozzle()
        link.connect(port.path)
        assert link.gate.unknown == "" and link.state == L.READY


def test_nothing_is_sent_while_the_board_starts(tmp_path):
    """Real speed matters here: printcore asked again every 4 s, which held the board up."""
    with FakePort(speed=1) as port, \
            L.PrinterLink(log_dir=tmp_path, start_timeout=14, quiet=0.1) as link:
        link.connect(port.path)
        assert link.state == L.READY
        # Ready means it answers at once: Stop gives each of these 1 s after a restart.
        assert link.ask("M104 S0", timeout=1)[-1] == link.ask("M140 S0", timeout=1)[-1] == "ok"


def test_untrusted_bed_readings_are_hidden(link):
    readings = [link.temperatures() for _ in range(4)]
    assert readings[1].nozzle == 21 and readings[1].bed is None
    assert readings[-1].bed == 21
    assert 2 not in [r.bed for r in readings]


def test_one_command_at_a_time_from_many_threads(port, link):
    results = []
    threads = [threading.Thread(target=lambda: results.append(link.ask("M114")[-1]))
               for _ in range(40)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert results == ["ok"] * 40 and port.printer.lost_bytes == 0


def test_slow_command_waits_for_the_real_end(port, link):
    link.ask("G28", timeout=10)
    assert port.printer.position["Z"] == 120


def test_hood_up_sends_nothing_more_then_recovers(port, link):
    port.printer.hood_up()
    before = len(port.printer.executed)
    with pytest.raises(L.NotAnswering):
        link.ask("M105", timeout=0.2)
    assert link.state == L.NOT_ANSWERING
    for _ in range(3):
        with pytest.raises(L.NotAnswering):
            link.ask("G28", timeout=0.2)
    port.printer.close_hood()
    wait_for(lambda: link.state == L.READY)
    assert port.printer.executed[before:] == ["M105"]       # no pile-up
    assert link.ask("M114")[0].startswith("X:")             # replies still line up


def test_unplugged_nozzle_is_reported_not_hung(port, link):
    port.printer.unplug_nozzle()
    time.sleep(0.05)
    with pytest.raises(L.PrinterFault) as caught:
        link.ask("M84", timeout=2)
    assert (caught.value.code, caught.value.text) == (1, "Hotend")
    assert link.state == L.READY


def test_cable_pulled_while_waiting_then_reconnect(port, link):
    failures = []

    def heat():
        try:
            link.ask("M109 S190", timeout=30)
        except L.LinkError as problem:
            failures.append(problem)
    worker = threading.Thread(target=heat)
    worker.start()
    wait_for(lambda: port.printer.nozzle.target == 190)
    port.unplug()
    worker.join(3)
    assert isinstance(failures[0], L.ConnectionLost)
    assert link.state == L.DISCONNECTED
    with pytest.raises(L.ConnectionLost):
        link.ask("M105")
    link.disconnect()
    port.plug_in()
    link.connect(port.path)
    assert link.ask("M114")[-1] == "ok"
    assert port.printer.nozzle.target == 0


def test_printer_restarting_by_itself(port, link):
    link.ask("G28", timeout=10)
    link.temperatures(), link.temperatures(), link.temperatures()
    with port.lock:
        port.printer.reset()
    with pytest.raises(L.PrinterRestarted):
        link.ask("M114", timeout=3)
    wait_for(lambda: "PrinterHeight" in link.log_path.read_text().split("start\n")[-1])
    assert link.ask("M114")[0] == "X:0.00Y:0.00Z:0.00E:0.00"
    assert link.temperatures().bed is None


def test_no_printer_there(tmp_path):
    link = L.PrinterLink(log_dir=tmp_path)
    with pytest.raises(L.CannotConnect):
        link.connect(str(tmp_path / "nothing"))
    assert link.state == L.DISCONNECTED


def test_printer_that_never_starts(port, tmp_path):
    port.printer.silent = True
    link = L.PrinterLink(log_dir=tmp_path, start_timeout=0.5)
    with pytest.raises(L.CannotConnect):
        link.connect(port.path)
    assert link.state == L.DISCONNECTED


@pytest.mark.parametrize("bad", ["", "; note", "M105 ; note", "M105\nM104 S190", "M117 a:b", "hello"])
def test_unsafe_text_is_refused(port, link, bad):
    before = len(port.printer.executed)
    with pytest.raises(ValueError):
        link.ask(bad)
    assert len(port.printer.executed) == before


def test_log_has_both_directions(link):
    link.ask("M119")
    text = link.log_path.read_text()
    assert "sent     M119" in text and "received x_min:L" in text


def test_disconnect_does_not_wait_for_a_slow_command(port, link):
    failures = []

    def heat():
        try:
            link.ask("M109 S190", timeout=60)
        except L.LinkError as problem:
            failures.append(problem)
    worker = threading.Thread(target=heat)
    worker.start()
    wait_for(lambda: port.printer.nozzle.target == 190)
    began = time.monotonic()
    link.disconnect()
    assert time.monotonic() - began < 1
    worker.join(1)
    assert isinstance(failures[0], L.ConnectionLost)


# ---- groundwork for printing (B13): Printrun's own print mode --------------
def print_lines(port, link, lines, damage_after=None):
    """Print with printcore directly. Returns what the printer ran."""
    link.ask("G28", timeout=10)
    before = len(port.printer.executed)
    core = link._core

    def sent(gline):
        if gline.raw == damage_after:
            port.printer.corrupt_next = True
    core.printsendcb = sent
    assert core.startprint(gcoder.LightGCode(lines))
    wait_for(lambda: not core.printing and not port.printer.busy, 5)
    ran = [line.split("*")[0].split(" ", 1)[1] for line in port.printer.executed[before:]]
    return [line for line in ran if "M110" not in line]


MOVES = ["G91", "G1 X1 F3000", "G1 X2", "G1 X3", "G1 X4", "G90"]


def test_damaged_line_during_a_print_is_sent_again(port, link):
    assert print_lines(port, link, MOVES, damage_after="G1 X2") == MOVES
    assert "Resend:" in link.log_path.read_text()


def test_damaged_first_line_silently_loses_a_command(port, link):
    """Not what we want, but what Printrun does. B13 must work around it."""
    port.printer.corrupt_next = True
    assert print_lines(port, link, MOVES) == MOVES[1:]


# ---- the safety gate, on every route to the printer ------------------------
DANGEROUS = ["M104 S250", "M140 S90", "M500", "G1 Z-5 F300"]


@pytest.mark.parametrize("command", DANGEROUS)
def test_gate_stops_a_single_command(port, link, command):
    with pytest.raises(Refused):
        link.ask(command)
    link.ask("M114")
    assert command not in port.printer.executed
    assert link.state == L.READY


@pytest.mark.parametrize("command", DANGEROUS)
def test_gate_stops_a_command_given_straight_to_printrun(port, link, command):
    link._core.send_now(command)
    wait_for(lambda: f"refused  {command}" in link.log_path.read_text())
    link.ask("M114")
    assert command not in port.printer.executed


@pytest.mark.parametrize("command", ["M104 S250", "M140 S90", "M500", "G1 Z-20 F300"])
def test_gate_stops_a_print(port, link, command):
    ran = print_lines(port, link, ["G90", "G1 X5 F3000", command, "G1 X9"])
    assert ran == ["G90", "G1 X5 F3000"]
    link.ask("M114")                                        # link still works


def test_resent_relative_move_is_only_counted_once(port, link):
    assert print_lines(port, link, MOVES, damage_after="G1 X2") == MOVES
    assert link.gate.state.position[0] == 10 == port.printer.position["X"]


def test_position_is_forgotten_after_a_fault_or_restart(port, link):
    link.ask("G28", timeout=10)
    link.ask("G1 X5 F3000")
    port.printer.unplug_nozzle()
    time.sleep(0.05)
    with pytest.raises(L.PrinterFault):
        link.ask("M114")
    with pytest.raises(Refused):
        link.ask("G1 X6 F3000")


def test_no_heat_without_a_watchdog(port, link):
    link.before_heating = None
    with pytest.raises(Refused, match="watchdog"):
        link.ask("M104 S190")
    link._core.send_now("M104 S190")
    wait_for(lambda: "refused  M104 S190" in link.log_path.read_text())
    assert link.ask("M104 S0") == ["ok"]
    assert "M104 S190" not in port.printer.executed
