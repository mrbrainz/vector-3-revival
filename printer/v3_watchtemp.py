#!/usr/bin/env python3
"""Read-only temperature watcher: sends only M105, once a second.

Usage: v3_watchtemp.py [--seconds 60]
Flags any reading that changes by more than 3 C from the previous one, or drops below 5 C.
"""
import argparse
import datetime as dt
import pathlib
import re
import sys
import time

import serial

PORT = "/dev/cu.usbserial-A94RR9HL"
LOG_DIR = pathlib.Path(__file__).resolve().parent / "logs"
LOG_DIR.mkdir(exist_ok=True)
LOG_PATH = LOG_DIR / f"watchtemp_{dt.datetime.now():%Y%m%d_%H%M%S}.log"
_log = open(LOG_PATH, "w", encoding="utf-8")


def log(msg):
    line = f"{dt.datetime.now():%H:%M:%S.%f}"[:-3] + f"  {msg}"
    print(line, flush=True)
    _log.write(line + "\n")
    _log.flush()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=int, default=60)
    a = ap.parse_args()
    log(f"log file: {LOG_PATH}  (read-only: M105 only)")
    with serial.Serial(PORT, 115200, timeout=0.2) as ser:
        buf, t0 = b"", time.time()
        while b"start" not in buf and time.time() - t0 < 20:
            buf += ser.read(ser.in_waiting or 1)
        if b"start" not in buf:
            log("no 'start' banner; sending nothing.")
            return 1
        time.sleep(4)
        ser.reset_input_buffer()
        log("watching... (wiggle now)")
        prev, drops, n = None, 0, 0
        end = time.time() + a.seconds
        while time.time() < end:
            ser.write(b"M105\n")
            r, t1 = b"", time.time()
            # wait for the FULL reply line (ends in newline), not just 'ok'
            while time.time() - t1 < 2 and not re.search(rb"B:\s*-?\d+[^\r\n]*[\r\n]", r):
                r += ser.read(ser.in_waiting or 1)
            log(f"    raw {r!r}  ({(time.time()-t1)*1000:.0f} ms)")
            m = re.search(rb"T:\s*(-?\d+).*?B:\s*(-?\d+)", r)
            if not m:
                log(f"  no reading ({r!r}) - hood up?")
                return 3
            t, b = int(m.group(1)), int(m.group(2))
            n += 1
            flag = ""
            if b < 5 or t < 5:
                flag, drops = "   <-- DROPOUT", drops + 1
            elif prev and (abs(b - prev[1]) > 3 or abs(t - prev[0]) > 3):
                flag = "   <-- JUMP"
            log(f"  T:{t:3d}  B:{b:3d}{flag}")
            prev = (t, b)
            time.sleep(max(0, 1 - (time.time() - t1)))
        log(f"RESULT: {n} readings, {drops} dropouts")
    return 0


if __name__ == "__main__":
    sys.exit(main())
