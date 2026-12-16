"""Finding the printer's port and who is using it, with made-up listings only."""
import os
import subprocess
from types import SimpleNamespace

import no_real_ports
import pytest

from vector3 import ports
from vector3.link import CannotConnect

PORT = "/dev/cu.usbserial-A94RR9HL"


def device(name, serial=None):
    return SimpleNamespace(device=name, serial_number=serial)


def listing(*extra):
    return lambda: [device("/dev/cu.Bluetooth-Incoming-Port"),
                    device("/dev/cu.usbserial-OTHER", "OTHER"), *extra]


def programs(lsof="", ps="", code=None, stderr=""):
    """A pretend subprocess.run. Remembers what it was asked."""
    def run(command, **_):
        run.asked.append(command)
        is_lsof = command[0].endswith("lsof")
        out = lsof if is_lsof else ps
        status = (0 if lsof else 1) if code is None else code
        return subprocess.CompletedProcess(command, status if is_lsof else 0, out,
                                           stderr if is_lsof else "")
    run.asked = []
    return run


def test_finds_only_the_printers_own_cable():
    assert ports.look(listing(), programs()) == ports.Found()
    assert ports.look(listing(device(PORT, "A94RR9HL")), programs()) == ports.Found(PORT)
    assert ports.look(listing(device(PORT)), programs()) == ports.Found(PORT)


@pytest.mark.parametrize("name, started, expected", [
    ("Python", "/x/Python /x/.pronterface-venv/bin/pronterface.py", "Pronterface"),
    ("Pronterface", "/Applications/Pronterface.app/Contents/MacOS/Pronterface", "Pronterface"),
    ("screen", "screen " + PORT, "screen"),
    ("Python", "/x/Python /y/vector3/guard.py " + PORT, "the Vector 3 crash guard"),
])
def test_names_the_program_using_the_port(name, started, expected):
    run = programs(lsof=f"p999999\nc{name}\nf5\n", ps=started)
    found = ports.look(listing(device(PORT)), run)
    assert found == ports.Found(PORT, used_by=expected)
    # Both of the Mac's names for the port are checked.
    assert PORT in run.asked[0] and PORT.replace("cu.", "tty.") in run.asked[0]


def test_this_app_itself_does_not_count():
    assert ports.look(listing(device(PORT)),
                      programs(lsof=f"p{os.getpid()}\ncPython\n")) == ports.Found(PORT)


def test_not_knowing_is_not_the_same_as_free():
    assert ports.look(listing(device(PORT)), programs(stderr="no permission")).unsure
    assert ports.look(listing(device(PORT)), programs(code=2)).unsure

    def slow(*_, **__):
        raise subprocess.TimeoutExpired("lsof", 10)
    assert ports.look(listing(device(PORT)), slow).unsure


def test_lsof_really_spots_another_program(tmp_path):
    """The one check with the real lsof, on an ordinary file."""
    file = tmp_path / "pretend-port"
    file.write_text("")
    assert ports.used_by(str(file)) == ""
    with open(file) as held:
        other = subprocess.Popen(["/bin/sleep", "30"], stdin=held)
    try:
        assert ports.used_by(str(file)) == "sleep"
    finally:
        other.kill()
        other.wait()


def test_the_real_printer_can_be_switched_off(monkeypatch):
    assert ports.REAL_PRINTER_ALLOWED is True       # the owner's decision, after B14
    monkeypatch.setattr(ports, "REAL_PRINTER_ALLOWED", False)
    with pytest.raises(CannotConnect, match="switched off"):
        ports.check_may_connect(PORT, find=lambda: pytest.fail("no need to look"))


@pytest.mark.parametrize("found, words", [
    (ports.Found(), "not plugged in"),
    (ports.Found(PORT, used_by="Pronterface"), "Pronterface is using the printer"),
    (ports.Found(PORT, unsure=True), "Could not check"),
])
def test_refusals(found, words):
    with pytest.raises(CannotConnect, match=words):
        ports.check_may_connect(PORT, find=lambda: found)
    ports.check_may_connect(PORT, find=lambda: ports.Found(PORT))


def test_the_safety_net_stops_real_ports():
    import serial
    for attempt in (lambda: open(PORT), lambda: os.open(PORT, os.O_RDWR),
                    lambda: serial.Serial(PORT), lambda: subprocess.run(["cat", PORT])):
        no_real_ports.tried.clear()
        with pytest.raises((PermissionError, serial.SerialException)):
            attempt()
        assert no_real_ports.tried
    no_real_ports.tried.clear()
