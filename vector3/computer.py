"""All that differs between computers, in one place.

The app is tried with a real printer on a Mac only. Anywhere else it is for practice, until
STOP and the crash guard have passed there too. A Stop test counts for one kind of computer.
Only guard.py has its one line of this for itself: a guard needs as few files as it can.
"""
import fcntl
import sys
from pathlib import Path

MAC = sys.platform == "darwin"
PRACTICE_ONLY = ("On this computer you can only practise for now: nobody has tested the app here with a real "
                 "printer yet. For your real printer, use a Mac.")

LOCKS = Path("/tmp")                                    # the same for every copy of the app
WHO_USES = "/usr/sbin/lsof"
PROCESSES = "/bin/ps"
STAY_AWAKE = "caffeinate", "-ims", "-w"                 # and the number of the program it is for
NOTIFY = "/usr/bin/osascript"
SHOW_FILE = "/usr/bin/open", "-R"                       # points at it, never opens it


def own_files():
    """The folder in which every program keeps the person's settings, each in one of its own."""
    return Path.home() / ("Library/Application Support" if MAC else ".config")


def lock(file):
    """Raises BlockingIOError if another program has it. Let go by itself when ours ends, even in
    a crash, or when the last one that got the file from us does."""
    fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)


def both_names(port):
    """The Mac gives every port two names. Either may be the one in use."""
    return port, port.replace("/dev/cu.", "/dev/tty.")
