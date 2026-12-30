"""Finds the real printer's USB port, and who is using it, without opening it.

Opening the port restarts the printer, so nothing here ever does that.

The person chooses their printer once, from what is plugged in. It is remembered
in printer.toml, in their settings folder, by the serial number of its USB chip,
so it is found again in any socket. Some chips have none: those are remembered by
port name instead, which stays the same only in the same USB socket. So are two that
were plugged in together with the same serial number. What is really at the other end is
checked after connecting: see Gate.meet() in gate.py.
"""
import os
import subprocess
from dataclasses import dataclass, replace

from . import bed_height, chosen, computer, pretend
from .chosen import Device, remembered
from .link import CannotConnect

# Whether the app may use a real printer at all. Allowed since Stop and the crash guard
# passed supervised tests on one printer; each printer must still pass its own Stop test.
# Only the printer's owner may change this, and only on purpose. False keeps the app off
# real printers completely.
REAL_PRINTER_ALLOWED = True


@dataclass(frozen=True)
class Found:
    port: str | None = None     # of the chosen printer. None: not plugged in, or none chosen
    used_by: str = ""           # the program using it, "" for none
    unsure: bool = False        # could not find out who is using it
    devices: tuple = ()         # every Device that could be a printer
    chosen: bool = False        # a printer has been chosen, plugged in or not


def is_real(port):
    """Every port is, unless it is the pretend printer that this app itself has started. No
    port at all ("", before anything was connected) is not."""
    return port != "" and not pretend.is_ours(port)


def real_allowed():
    """Whether the app may use a real printer: in this copy of it, and on this kind of computer."""
    return REAL_PRINTER_ALLOWED and computer.MAC


def _tidy(text):
    return "".join(each for each in str(text or "") if each.isprintable()).strip()


def likely(listing=None):
    """Every USB serial device. Leaves out the Mac's own ports, such as Bluetooth."""
    if listing is None:
        from serial.tools.list_ports import comports as listing
    return tuple(sorted(
        (Device(each.device, _tidy(each.serial_number), each.vid, each.pid or 0,
                _tidy(each.product)) for each in listing() if each.vid is not None),
        key=lambda device: device.port))


def remember(device, devices=()):
    """Keep this as the person's printer. Opens nothing. `devices` is all it was picked from."""
    twin = bool(device.serial) and any(
        each.port != device.port and each.key == device.key for each in devices)
    bed_height.adopt_old()              # if it still waits, it belongs to the printer chosen before
    chosen.write_choice(replace(device, twin=twin))
    bed_height.adopt_old()


def _find(wanted, devices):
    """The wanted one among these, or None if it is not there or not certain."""
    same = [each for each in devices
            if (each.serial, each.vid, each.pid) == (wanted.serial, wanted.vid, wanted.pid)]
    for each in same:
        if each.port == wanted.port:
            return each
    return same[0] if not wanted.by_port and len(same) == 1 else None


def look(listing=None, run=subprocess.run):
    """What is plugged in, is the chosen printer among it, and is its port free?

    Can take a second or two.
    """
    devices, wanted = likely(listing), remembered()
    printer = _find(wanted, devices) if wanted else None
    if printer is None:
        return Found(devices=devices, chosen=wanted is not None)
    try:
        return Found(printer.port, used_by(printer.port, run), devices=devices, chosen=True)
    except (OSError, subprocess.SubprocessError):
        return Found(printer.port, unsure=True, devices=devices, chosen=True)


def used_by(port, run=subprocess.run):
    """The name of another program that has the port open, or "".

    Sees only programs run by this Mac user, which is all that is needed here.
    """
    said = run([computer.WHO_USES, "-w", "-n", "-P", "-F", "pc", "--", *computer.both_names(port)],
               capture_output=True, text=True, timeout=10)
    if said.returncode not in (0, 1) or (said.stderr.strip() and not said.stdout.strip()):
        raise OSError(said.stderr.strip() or "lsof failed")
    pid = None
    for line in said.stdout.splitlines():
        if line.startswith("p"):
            pid = int(line[1:])
        elif line.startswith("c") and pid != os.getpid():
            return _plain_name(pid, line[1:], run)
    return ""


def _plain_name(pid, name, run):
    """Python programs all show up as "Python", so look at what was started."""
    started = run([computer.PROCESSES, "-o", "command=", "-p", str(pid)],
                  capture_output=True, text=True, timeout=10).stdout.lower()
    if "pronterface" in started:
        return "Pronterface"
    if "vector3/guard.py" in started:
        return "the Vector 3 crash guard"
    return name or "another program"


def in_use_message(program):
    if program == "the Vector 3 crash guard":
        return ("The Vector 3 crash guard is using the printer, to make sure its heaters are "
                "off. Wait a few minutes and try again.")
    return f"{program} is using the printer. Disconnect or close {program} first."


def check_may_connect(port, find=look):
    """Raise CannotConnect unless it is fine to open this real port now.

    Looks afresh: the port must still be the chosen printer's, and free."""
    if not computer.MAC:
        raise CannotConnect(computer.PRACTICE_ONLY)
    if not real_allowed():
        raise CannotConnect("The real printer is switched off in this copy of the app.")
    found = find()
    if found.port is None and not found.chosen:
        raise CannotConnect("Choose your printer first, in the Printer panel of the app.")
    if not port or found.port != port:
        raise CannotConnect("The printer is not plugged in. Check the USB cable, and that the "
                            "printer is switched on.")
    if found.unsure:
        raise CannotConnect("Could not check whether another program is using the printer. "
                            "Close Pronterface if it is open, then try again.")
    if found.used_by:
        raise CannotConnect(in_use_message(found.used_by))
