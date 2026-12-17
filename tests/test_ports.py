"""Finding the printer's port and who is using it, with made-up listings only."""
import os
import subprocess
from types import SimpleNamespace

import no_real_ports
import pytest

from vector3 import chosen, ports
from vector3.link import CannotConnect

PORT = "/dev/cu.usbserial-A94RR9HL"


FTDI = dict(vid=0x0403, pid=0x6001, product="FT232R USB UART")


def device(name=PORT, serial="A94RR9HL", **other):
    return SimpleNamespace(device=name, serial_number=serial, **{**FTDI, **other})


def listing(*extra):
    """As the Mac gives them. Its own ports are not on USB."""
    own = device("/dev/cu.Bluetooth-Incoming-Port", None, vid=None, pid=None, product=None)
    return lambda: [own, *extra]


def choose(made):
    ports.remember(ports.likely(listing(made))[0])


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


OTHER = device("/dev/cu.usbserial-B7001XYZ", "B7001XYZ")
NO_SERIAL = dict(serial=None, vid=0x1A86, pid=0x7523, product="USB Serial")


def test_nothing_is_taken_for_the_printer_until_the_person_says_so():
    run = programs()
    found = ports.look(listing(device()), run)
    assert found.port is None and not found.chosen
    assert [each.label for each in found.devices] == ["FT232R USB UART (usbserial-A94RR9HL)"]
    assert run.asked == []
    with pytest.raises(CannotConnect, match="Choose your printer first"):
        ports.check_may_connect(PORT, find=lambda: found)
    with pytest.raises(CannotConnect, match="Choose your printer first"):
        ports.check_may_connect(None, find=lambda: found)


def test_another_serial_number_is_remembered():
    choose(OTHER)
    found = ports.look(listing(device(), OTHER), programs())
    assert found.port == OTHER.device and found.chosen and len(found.devices) == 2
    # In another socket, where the Mac may call it something else.
    moved = device("/dev/cu.usbserial-99", "B7001XYZ")
    assert ports.look(listing(device(), moved), programs()).port == moved.device


def test_the_remembered_printer_is_not_there():
    choose(OTHER)
    for there in (listing(), listing(device()),
                  listing(device(OTHER.device, "IMPOSTOR")), listing(device(OTHER.device, None)),
                  listing(device(OTHER.device, "B7001XYZ", pid=1))):
        found = ports.look(there, programs())
        assert found.port is None and found.chosen
        with pytest.raises(CannotConnect, match="not plugged in"):
            ports.check_may_connect(OTHER.device, find=lambda: found)


def test_a_device_without_a_serial_number_goes_by_its_port():
    choose(device("/dev/cu.usbserial-1410", **NO_SERIAL))
    same = device("/dev/cu.usbserial-1410", **NO_SERIAL)
    assert ports.look(listing(same), programs()).port == same.device
    assert ports.look(listing(device("/dev/cu.usbserial-1420", **NO_SERIAL)), programs()).port is None


def test_two_with_the_same_serial_number_are_not_guessed_between():
    choose(device("/dev/cu.usbserial-1", "0001"))
    one, two = device("/dev/cu.usbserial-2", "0001"), device("/dev/cu.usbserial-3", "0001")
    assert ports.look(listing(one, two), programs()).port is None
    known = device("/dev/cu.usbserial-1", "0001")
    assert ports.look(listing(one, known), programs()).port == known.device


def test_two_seen_together_with_the_same_serial_number_go_by_their_ports():
    one, two = ports.likely(listing(device("/dev/cu.usbserial-2", "0001"), device("/dev/cu.usbserial-3", "0001")))
    ports.remember(one)                     # the only one there
    alone = ports.remembered().key
    ports.remember(two, (one, two))
    kept = ports.remembered()
    assert kept.twin and kept.key != alone  # so it does not get the height of the other
    assert ports.look(listing(device(one.port, "0001")), programs()).port is None
    assert ports.look(listing(device(two.port, "0001")), programs()).port == two.port


@pytest.mark.parametrize("text", ["", "nonsense", "port = 5", 'port = "/dev/cu.x"',
                                  'port = ""\nserial = ""\nvid = 1\npid = 1\nname = ""',
                                  'port = "a"\nserial = 5\nvid = 1\npid = 1\nname = ""'])
def test_a_damaged_choice_means_choosing_again(text):
    chosen.PRINTER_FILE.parent.mkdir(parents=True, exist_ok=True)
    chosen.PRINTER_FILE.write_text(text)
    assert ports.remembered() is None


def test_odd_names_survive_being_saved():
    odd = device(serial='a"b\\c\n\x7f', product="Dr\u00fccker \U0001f5a8")
    choose(odd)
    assert ports.remembered() == ports.likely(listing(odd))[0]
    assert str(chosen.PRINTER_FILE).startswith(os.environ["VECTOR3_SETTINGS"])


@pytest.mark.parametrize("name, started, expected", [
    ("Python", "/x/Python /x/.pronterface-venv/bin/pronterface.py", "Pronterface"),
    ("Pronterface", "/Applications/Pronterface.app/Contents/MacOS/Pronterface", "Pronterface"),
    ("screen", "screen " + PORT, "screen"),
    ("Python", "/x/Python /y/vector3/guard.py " + PORT, "the Vector 3 crash guard"),
])
def test_names_the_program_using_the_port(name, started, expected):
    choose(device())
    run = programs(lsof=f"p999999\nc{name}\nf5\n", ps=started)
    found = ports.look(listing(device()), run)
    assert (found.port, found.used_by) == (PORT, expected)
    # Both of the Mac's names for the port are checked.
    assert PORT in run.asked[0] and PORT.replace("cu.", "tty.") in run.asked[0]


def test_this_app_itself_does_not_count():
    choose(device())
    found = ports.look(listing(device()), programs(lsof=f"p{os.getpid()}\ncPython\n"))
    assert (found.port, found.used_by, found.unsure) == (PORT, "", False)


def test_not_knowing_is_not_the_same_as_free():
    choose(device())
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
    (ports.Found(chosen=True), "not plugged in"),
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
