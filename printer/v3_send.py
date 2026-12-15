#!/usr/bin/env python3
"""Send an owner-approved list of G-code commands to the Vector 3, one at a time.

Usage: v3_send.py "G91" "G1 X5 F600" "G90" "M114"

- Waits for the 'start' boot banner before sending anything.
- Sends one command, waits for 'ok' (up to --timeout s), logs everything.
- Stops at the first command with no 'ok' or with an error/thermal message.
- Heater commands are refused unless --allow-heat is given; flashing-related
  commands are always refused.
"""
import argparse
import datetime as dt
import pathlib
import sys
import time

import serial

PORT = "/dev/cu.usbserial-A94RR9HL"
BAUD = 115200
HEAT = {"M104", "M109", "M140", "M190"}
NEVER = {"M500", "M502", "M997", "M999", "M350", "M92", "M301", "M304"}
ALARM = (b"error", b"ec:", b"thermal", b"runaway", b"kill", b"halt", b"!!")

LOG_DIR = pathlib.Path(__file__).resolve().parent / "logs"
LOG_DIR.mkdir(exist_ok=True)
LOG_PATH = LOG_DIR / f"send_{dt.datetime.now():%Y%m%d_%H%M%S}.log"
_log = open(LOG_PATH, "w", encoding="utf-8")


def log(msg):
    line = f"{dt.datetime.now():%H:%M:%S.%f}"[:-3] + f"  {msg}"
    print(line, flush=True)
    _log.write(line + "\n")
    _log.flush()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("commands", nargs="+")
    ap.add_argument("--timeout", type=float, default=10)
    ap.add_argument("--allow-heat", action="store_true")
    args = ap.parse_args()

    for c in args.commands:
        word = c.split()[0].upper()
        if word in NEVER or (word in HEAT and not args.allow_heat):
            print(f"Refusing {c!r} (not allowed by this script's rules)")
            return 2

    log(f"log file: {LOG_PATH}")
    log(f"approved commands: {args.commands}")
    with serial.Serial(PORT, BAUD, timeout=0.2) as ser:
        log("waiting for 'start' (board restarts on connect, ~11 s)...")
        buf, t0 = b"", time.time()
        while b"start" not in buf and time.time() - t0 < 20:
            buf += ser.read(ser.in_waiting or 1)
        if b"start" not in buf:
            log("no 'start' banner; sending nothing.")
            return 1
        t1 = time.time()
        while time.time() - t1 < 4:  # let the rest of the banner arrive
            buf += ser.read(ser.in_waiting or 1)
        for line in buf.splitlines():
            log(f"  <boot> {line.decode('ascii', 'replace')}")

        for cmd in args.commands:
            log(f"  >>> {cmd}")
            ser.write((cmd + "\n").encode("ascii"))
            reply, t2 = b"", time.time()
            while time.time() - t2 < args.timeout:
                reply += ser.read(ser.in_waiting or 1)
                if any(l.strip().lower().startswith(b"ok") for l in reply.splitlines()):
                    time.sleep(0.2)
                    reply += ser.read(ser.in_waiting)
                    break
            for line in reply.splitlines() or [b"(nothing received)"]:
                log(f"  <{cmd}> {line.decode('ascii', 'replace')}")
            if any(a in reply.lower() for a in ALARM):
                log("STOP: alarm word in reply.")
                return 3
            if b"ok" not in reply.lower():
                log("STOP: no 'ok' (hood up? timeout?). Remaining commands not sent.")
                return 4
    log("done")
    return 0


if __name__ == "__main__":
    sys.exit(main())
