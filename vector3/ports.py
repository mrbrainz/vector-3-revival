"""Finds the real printer's USB port, and who is using it, without opening it.

Opening the port restarts the printer, so nothing here ever does that.
"""
import os
import subprocess
from dataclasses import dataclass

from .link import CannotConnect

# The real printer stays out of reach until the supervised first test (B14).
# Only the owner may change this, and only when standing beside the printer.
REAL_PRINTER_ALLOWED = False

PRINTER_SERIAL = "A94RR9HL"     # of the USB chip on the printer's own board


@dataclass(frozen=True)
class Found:
    port: str | None = None     # None: not plugged in
    used_by: str = ""           # the program using it, "" for none
    unsure: bool = False        # could not find out who is using it


def is_real(port):
    return os.path.realpath(port).startswith(("/dev/cu.", "/dev/tty."))


def look(listing=None, run=subprocess.run):
    """Is the printer plugged in, and is its port free? Can take a second or two."""
    if listing is None:
        from serial.tools.list_ports import comports as listing
    for each in listing():
        if each.serial_number == PRINTER_SERIAL or each.device.endswith("-" + PRINTER_SERIAL):
            try:
                return Found(each.device, used_by(each.device, run))
            except (OSError, subprocess.SubprocessError):
                return Found(each.device, unsure=True)
    return Found()


def used_by(port, run=subprocess.run):
    """The name of another program that has the port open, or "".

    Sees only programs run by this Mac user, which is all that is needed here.
    """
    # The Mac gives every port two names. Either may be the one in use.
    other = port.replace("/dev/cu.", "/dev/tty.")
    said = run(["/usr/sbin/lsof", "-w", "-n", "-P", "-F", "pc", "--", port, other],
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
    started = run(["/bin/ps", "-o", "command=", "-p", str(pid)],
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
    """Raise CannotConnect unless it is fine to open this real port now."""
    if not REAL_PRINTER_ALLOWED:
        raise CannotConnect("The real printer cannot be used yet. The supervised first test "
                            "(B14) comes first.")
    found = find()
    if found.port != port:
        raise CannotConnect("The printer is not plugged in. Check the USB cable, and that the "
                            "printer is switched on.")
    if found.unsure:
        raise CannotConnect("Could not check whether another program is using the printer. "
                            "Close Pronterface if it is open, then try again.")
    if found.used_by:
        raise CannotConnect(in_use_message(found.used_by))
