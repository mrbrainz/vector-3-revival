"""The crash guard: a separate program that turns heaters off if the app dies.

Started by safety.Supervisor, never by hand. The app sends "hot" or "cold"
about once a second, and "bye" when it closes normally.

Only one of the two uses the port at a time. It is the app's until the app:
- vanishes or freezes while "hot", or
- says "yours": it has closed the port and could not turn the heaters off.
Then this:
  1. ends the app, if it is frozen, so that the port is free
  2. opens the port, which restarts the printer and so turns the heaters off
  3. sends heaters off as well
and keeps trying for 10 minutes if the port cannot be opened.

If the app wants another go it says "mine <number>". This closes the port,
repeats those words back, and only then is the port the app's again. From that
moment this watches the app as before, counting the printer as hot, so there is
no point in the handover at which nobody would turn the heaters off.

The exit code is 0 if the heaters are off, 1 if it gave up.
"""
import argparse
import os
import select
import signal
import subprocess
import sys
import time

import serial

MESSAGES = {
    "failing": "The Vector 3 app lost control of the printer while it was hot, and the heaters "
               "cannot be reached. SWITCH THE PRINTER OFF AT ITS POWER SWITCH NOW.",
    "done": "The Vector 3 app lost control of the printer while it was hot. The printer was "
            "restarted and its heaters are off. It stays hot for a while.",
}


def tell(key, quiet):
    print(f"guard: {MESSAGES[key]}", file=sys.stderr, flush=True)
    if not quiet and sys.platform == "darwin":
        subprocess.Popen(["osascript", "-e", f'display alert "Vector 3" message "{MESSAGES[key]}"'],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class App:
    """What the app says, one word at a time."""

    def __init__(self):
        self.gone = False
        self._words, self._pending = [], b""

    def next_word(self, seconds):
        """The next word, "" if there is none in time, or None if the app has gone."""
        end = None if seconds is None else time.monotonic() + seconds
        while not self._words:
            if self.gone:
                return None
            left = None if end is None else max(0, end - time.monotonic())
            if not select.select([0], [], [], left)[0]:
                return ""
            data = os.read(0, 4096)
            self.gone = not data
            *lines, self._pending = (self._pending + data).split(b"\n")
            self._words += [line.decode() for line in lines if line]
        return self._words.pop(0)

    def wants_port(self, seconds):
        """Wait this long, or until the app asks for the port back ("mine ...")."""
        end = time.monotonic() + seconds
        while not self.gone:
            word = self.next_word(max(0, end - time.monotonic()))
            if word == "":
                return None
            if word and word.startswith("mine"):
                return word
        time.sleep(max(0, end - time.monotonic()))
        return None

    def reply(self, word):
        try:
            os.write(1, word.encode() + b"\n")
        except OSError:
            pass                        # it has gone; next_word() will notice


def wait_for_trouble(app, patience, hot):
    """Returns "fine", "gone", "frozen" or "handed over"."""
    while True:
        word = app.next_word(patience if hot else None)
        if word is None:
            return "gone" if hot else "fine"
        if word == "":
            return "frozen"
        if word == "bye":
            return "fine"
        if word == "yours":
            return "handed over"
        hot = word != "cold"


def restart_printer(port, app):
    """Returns True if the heaters are off, False if not, or the app's request
    for the port. The port is closed again in every case."""
    with serial.Serial(port, 115200, timeout=0.2) as link:
        seen, end = b"", time.monotonic() + 25
        while b"start" not in seen:
            if time.monotonic() > end:
                return False
            request = app.wants_port(0)
            if request:
                return request
            seen += link.read(link.in_waiting or 1)
        time.sleep(0.5)
        for command in (b"M104 S0\n", b"M140 S0\n"):
            link.write(command)
            link.flush()
            time.sleep(0.5)
    return True


def take_over(port, app, quiet):
    """As restart_printer(), but keeps trying. False means it gave up."""
    end, failures = time.monotonic() + 600, 0
    request = app.wants_port(0.5)
    while not request and time.monotonic() < end:
        try:
            result = restart_printer(port, app)
            if result:
                return result
        except OSError:
            pass
        failures += 1
        if failures == 2:
            tell("failing", quiet)
        request = app.wants_port(1)
    return request or False


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("port")
    parser.add_argument("app", type=int)
    parser.add_argument("--patience", type=float, default=60)
    parser.add_argument("--quiet", action="store_true", help="no pop-up messages")
    args = parser.parse_args()
    for number in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(number, signal.SIG_IGN)

    app, hot = App(), False
    while True:
        trouble = wait_for_trouble(app, args.patience, hot)
        if trouble == "fine":
            return 0
        if trouble == "frozen" and os.getppid() == args.app:
            os.kill(args.app, signal.SIGKILL)
        result = take_over(args.port, app, args.quiet)
        if result is True:
            tell("done", args.quiet)
            return 0
        if result is False:
            return 1
        app.reply(result)               # the port is the app's again
        hot = True


if __name__ == "__main__":
    sys.exit(main())
