"""The crash guard: a separate program that turns heaters off if the app dies.

Started by safety.Supervisor, never by hand. The app sends "hot" or "cold"
about once a second, and "bye" when it closes normally.

If the app vanishes, or freezes, while "hot", this:
  1. ends the app, if it is frozen, so that the port is free
  2. opens the port, which restarts the printer and so turns the heaters off
  3. sends heaters off as well
and keeps trying for 10 minutes if the port cannot be opened.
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
    "failing": "The Vector 3 app stopped working while the printer was hot, and the heaters "
               "cannot be reached. SWITCH THE PRINTER OFF AT ITS POWER SWITCH NOW.",
    "done": "The Vector 3 app stopped working while the printer was hot. The printer was "
            "restarted and its heaters are off. It stays hot for a while.",
}


def tell(key, quiet):
    print(f"guard: {MESSAGES[key]}", file=sys.stderr, flush=True)
    if not quiet and sys.platform == "darwin":
        subprocess.Popen(["osascript", "-e", f'display alert "Vector 3" message "{MESSAGES[key]}"'],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def wait_for_trouble(patience):
    """Returns "fine", "gone" or "frozen"."""
    hot, pending = False, b""
    while True:
        ready, _, _ = select.select([0], [], [], patience if hot else None)
        if not ready:
            return "frozen"
        data = os.read(0, 4096)
        if not data:
            return "gone" if hot else "fine"
        *words, pending = (pending + data).split(b"\n")
        for word in words:
            if word == b"bye":
                return "fine"
            hot = word == b"hot"


def restart_printer(port):
    with serial.Serial(port, 115200, timeout=0.2) as link:
        seen, end = b"", time.monotonic() + 25
        while b"start" not in seen:
            if time.monotonic() > end:
                return False
            seen += link.read(link.in_waiting or 1)
        time.sleep(0.5)
        for command in (b"M104 S0\n", b"M140 S0\n"):
            link.write(command)
            link.flush()
            time.sleep(0.5)
    return True


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("port")
    parser.add_argument("app", type=int)
    parser.add_argument("--patience", type=float, default=60)
    parser.add_argument("--quiet", action="store_true", help="no pop-up messages")
    args = parser.parse_args()
    for number in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(number, signal.SIG_IGN)

    trouble = wait_for_trouble(args.patience)
    if trouble == "fine":
        return 0
    if trouble == "frozen" and os.getppid() == args.app:
        os.kill(args.app, signal.SIGKILL)
    time.sleep(0.5)
    end, failures = time.monotonic() + 600, 0
    while time.monotonic() < end:
        try:
            if restart_printer(args.port):
                tell("done", args.quiet)
                return 0
        except OSError:
            pass
        failures += 1
        if failures == 2:
            tell("failing", args.quiet)
        time.sleep(1)
    return 1


if __name__ == "__main__":
    sys.exit(main())
