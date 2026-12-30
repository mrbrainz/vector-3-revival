"""Mac notifications. Sending one never waits, never raises and never touches the printer.

Opened from Vector 3.app (tools/make_mac_app.py), they are sent as Vector 3, by a program of
its own: mac_notify.py. Opened any other way, or if that did not work, by osascript.
"""
import os
import subprocess
import sys
import threading
import unicodedata
from pathlib import Path

from . import computer

LONGEST = 60            # characters of a file name
SECONDS = 15            # then a program that sends one is stopped
# The words go in as arguments, so nothing in them is ever read as a command.
COMMAND = (computer.NOTIFY, "-e", "on run argv", "-e",
           "display notification (item 2 of argv) with title (item 1 of argv)", "-e", "end run", "--")
HELPER = Path(__file__).with_name("mac_notify.py")


def plain(name):
    """A file name, fit to show: no line breaks or invisible characters, and not too long."""
    name = "".join(" " if unicodedata.category(each)[0] in "CZ" else each for each in name)
    name = " ".join(name.split())
    return name if len(name) <= LONGEST else name[:LONGEST - 3] + "..."


def tell(title, message):
    if not computer.MAC or os.environ.get("QT_QPA_PLATFORM") == "offscreen":
        return                          # nobody is looking: a test, for instance
    try:
        threading.Thread(target=_send, args=(title, message), name="notification",
                         daemon=True).start()
    except RuntimeError:
        pass                            # no thread to be had. The window says it as well


def _send(title, message):
    app = os.environ.get("VECTOR3_APP")     # the program inside Vector 3.app, set by its "start"
    if app and _run([app, str(HELPER), "send", title, message],
                    env={**os.environ, "__PYVENV_LAUNCHER__": sys.executable}):
        return
    _run([*COMMAND, title, message])


def _run(command, **more):
    """True if it worked."""
    try:
        return subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, timeout=SECONDS, **more).returncode == 0
    except (OSError, ValueError, subprocess.SubprocessError):
        return False
