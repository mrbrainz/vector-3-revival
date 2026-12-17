"""Mac notifications. Sending one never waits, never raises and never touches the printer."""
import os
import subprocess
import sys
import threading
import unicodedata

LONGEST = 60            # characters of a file name
# The words go in as arguments, so nothing in them is ever read as a command.
COMMAND = ("/usr/bin/osascript", "-e", "on run argv", "-e",
           "display notification (item 2 of argv) with title (item 1 of argv)", "-e", "end run", "--")


def plain(name):
    """A file name, fit to show: no line breaks or invisible characters, and not too long."""
    name = "".join(" " if unicodedata.category(each)[0] in "CZ" else each for each in name)
    name = " ".join(name.split())
    return name if len(name) <= LONGEST else name[:LONGEST - 3] + "..."


def tell(title, message):
    if sys.platform != "darwin" or os.environ.get("QT_QPA_PLATFORM") == "offscreen":
        return                          # nobody is looking: a test, for instance
    try:
        threading.Thread(target=_send, args=(title, message), name="notification",
                         daemon=True).start()
    except RuntimeError:
        pass                            # no thread to be had. The window says it as well


def _send(title, message):
    try:
        subprocess.run([*COMMAND, title, message], stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15)
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
