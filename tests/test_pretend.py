"""Every port is a real printer, unless it is the pretend one that this app started (B124)."""
import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest
from test_bed_height import PRINTER

from vector3 import bed_height, ports, pretend, proof
from vector3.fake_printer import FakePort
from vector3.gate import Gate, Refused
from vector3.link import CannotConnect, PrinterLink
from vector3.safety import Supervisor

ROOT = Path(__file__).parents[1]
REAL = ["/dev/cu.usbserial-TEST1", "/dev/tty.usbserial-TEST1", "/dev/cu.usbmodem14101",
        "/dev/ttyUSB0", "/dev/ttyACM0", "COM3", "com3", r"\\\\.\\COM12", "/dev/serial/by-id/usb-FTDI",
        "/dev/ttys004", "/dev/pts/3", "socket://10.0.0.5:23", "port", " ", "/", "/dev/null"]


@pytest.fixture
def port():
    with FakePort(speed=50) as made:
        yield made


@pytest.mark.parametrize("name", REAL)
def test_any_other_port_is_real_and_locked(name):
    assert ports.is_real(name)
    limits = Gate().limits
    assert proof.why_not_heat(name, limits) == proof.why_not_print(name, limits) == bed_height.CHOOSE_FIRST
    ports.remember(PRINTER)
    bed_height.use(limits)
    assert proof.why_not_heat(name, limits) == proof.why_not_print(name, limits) == proof.TEST_FIRST


@pytest.mark.parametrize("odd", [None, 0, b"/dev/ttyUSB0", ("x",), Path("/dev/ttyUSB0")])
def test_what_is_not_even_a_name_is_never_pretend(odd):
    assert ports.is_real(odd)


def test_no_port_at_all_locks_nothing():
    assert not ports.is_real("") and proof.why_not_heat("", Gate().limits) == ""


def test_our_own_is_pretend_plugged_in_pulled_out_and_closed(port):
    assert not ports.is_real(port.path)
    for _ in range(3):
        port.unplug()
        assert not ports.is_real(port.path)
        port.plug_in()
        assert not ports.is_real(port.path)
    port.close()
    assert not ports.is_real(port.path)


def test_only_by_its_own_name(port):
    """Not the terminal behind it, which the Mac gives to somebody else later."""
    assert ports.is_real(os.path.realpath(port.path)) and ports.is_real(port.path + "/")
    assert ports.is_real(os.path.join(os.path.dirname(port.path), ".", "port"))


@pytest.mark.parametrize("name", REAL[:6])
def test_a_real_printer_in_its_place_is_real(port, name):
    """However it got there. Nothing here opens it."""
    port.unplug()
    os.symlink(name, port.path)
    try:
        assert ports.is_real(port.path)
    finally:
        os.unlink(port.path)
    port.plug_in()
    assert not ports.is_real(port.path)


@pytest.mark.parametrize("make", [os.mkdir, lambda path: open(path, "w").close()])
def test_something_else_in_its_place_is_real(port, make):
    port.unplug()
    make(port.path)
    assert ports.is_real(port.path)
    os.rmdir(port.path) if os.path.isdir(port.path) else os.unlink(port.path)


def test_another_ones_link_to_our_terminal_is_real(port, tmp_path):
    os.symlink(os.readlink(port.path), tmp_path / "port")
    assert ports.is_real(str(tmp_path / "port"))


def test_a_pretend_printer_of_another_program_is_real(tmp_path):
    """The app did not start it, so it cannot know what it is. It is never opened unlocked."""
    other = subprocess.Popen([sys.executable, "-u", "-m", "vector3.fake_printer"], cwd=ROOT, text=True,
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    try:
        path = other.stdout.readline().split(": ", 1)[1].strip()
        assert os.path.islink(path) and ports.is_real(path)
        link = PrinterLink(log_dir=tmp_path, start_timeout=5, quiet=0.1, gate=Gate())
        link.gate.choose_material("PLA")
        boss = Supervisor(path, link, guard_args=("--quiet",))
        with pytest.raises(CannotConnect, match="Choose your printer first"):
            ports.check_may_connect(path)               # the app gets no further than this
        try:
            link.start_timeout = 30
            boss.connect()
            for command in ("M104 S190", "M140 S50"):
                with pytest.raises(Refused, match="[Cc]hoose"):
                    link.ask(command)
        finally:
            boss.close()
    finally:
        other.communicate("quit\n", timeout=20)


def test_it_never_wavers_while_the_cable_goes_in_and_out(port):
    """Practice must not turn into a real print for a moment, with its locks and its height."""
    said, over = set(), threading.Event()

    def ask():
        while not over.is_set():
            said.add(ports.is_real(port.path))
    asking = threading.Thread(target=ask)
    asking.start()
    for _ in range(200):
        port.unplug()
        port.plug_in()
    over.set()
    asking.join()
    assert said == {False}


def test_only_the_pretend_printer_can_add_one():
    users = [path.name for path in (ROOT / "vector3").rglob("*.py") if "pretend.add(" in path.read_text()]
    assert users == ["fake_printer.py"]
    assert not hasattr(pretend, "clear")
