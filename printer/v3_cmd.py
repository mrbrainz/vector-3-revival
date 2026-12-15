#!/usr/bin/env python3
"""Send commands to a running v3_session.py and print its replies.

Usage: v3_cmd.py "G28" "G1 Z50 F300"
Waits (up to --wait s) until the session prints READY again, or stops.
"""
import argparse
import pathlib
import sys
import time

BASE = pathlib.Path(__file__).resolve().parent / "logs"
FIFO = BASE / "session.fifo"
CONSOLE = BASE / "session_console.txt"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("commands", nargs="+")
    ap.add_argument("--wait", type=float, default=240)
    a = ap.parse_args()
    if not FIFO.exists():
        print("No session running (logs/session.fifo missing).")
        return 1
    before = CONSOLE.read_text()
    with open(FIFO, "w") as f:
        f.write("\n".join(a.commands) + "\n")
    t0 = time.time()
    while time.time() - t0 < a.wait:
        new = CONSOLE.read_text()[len(before):]
        if new.rstrip().endswith("READY") or "STOP" in new or "QUIT" in new:
            print(new, end="")
            return 0 if "STOP" not in new else 3
        time.sleep(0.5)
    print(CONSOLE.read_text()[len(before):], end="")
    print("(timed out waiting for session)")
    return 2


if __name__ == "__main__":
    sys.exit(main())
