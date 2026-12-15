#!/usr/bin/env python3
"""Listen-only test for the Eaglemoss Vector 3.

NEVER writes to the port. For each baud rate it opens the port twice:
  reset   - normal open (DTR asserted, which usually resets a Melzi/Arduino board)
  noreset - DTR/RTS set low before opening, to avoid the reset pulse
and records everything that arrives, with timestamps, to logs/listen_<timestamp>.log.
"""
import argparse
import datetime as dt
import pathlib
import sys
import time

import serial

DEFAULT_PORT = "/dev/cu.usbserial-A94RR9HL"
BAUDS = [115200, 250000, 57600, 38400, 19200, 9600]

LOG_DIR = pathlib.Path(__file__).resolve().parent / "logs"
LOG_DIR.mkdir(exist_ok=True)
LOG_PATH = LOG_DIR / f"listen_{dt.datetime.now():%Y%m%d_%H%M%S}.log"
_log = open(LOG_PATH, "w", encoding="utf-8")


def log(msg):
    line = f"{dt.datetime.now():%H:%M:%S.%f}"[:-3] + f"  {msg}"
    print(line, flush=True)
    _log.write(line + "\n")
    _log.flush()


def printable_ratio(data):
    if not data:
        return 1.0
    return sum(1 for b in data if b in (9, 10, 13) or 32 <= b < 127) / len(data)


def listen(port, baud, mode, seconds):
    ser = serial.Serial()
    ser.port, ser.baudrate, ser.timeout = port, baud, 0.1
    if mode == "noreset":
        ser.dtr = False
        ser.rts = False
    try:
        ser.open()
    except serial.SerialException as e:
        log(f"  open failed: {e}")
        return b""
    t0 = time.time()
    total = b""
    with ser:
        while time.time() - t0 < seconds:
            chunk = ser.read(ser.in_waiting or 1)
            if chunk:
                total += chunk
                log(f"  +{time.time() - t0:5.2f}s  {len(chunk):3d} B  "
                    f"text={chunk.decode('ascii', 'replace')!r}  hex={chunk.hex(' ')}")
    r = printable_ratio(total)
    log(f"  summary {baud}/{mode}: {len(total)} bytes, printable={r:.0%}"
        + ("  <-- READABLE TEXT" if total and r > 0.9 else ""))
    return total


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", default=DEFAULT_PORT)
    ap.add_argument("--seconds", type=float, default=15)
    ap.add_argument("--baud", type=int, action="append")
    args = ap.parse_args()
    log(f"log file: {LOG_PATH}  (listen only, nothing is written to the port)")
    for baud in args.baud or BAUDS:
        for mode in ("reset", "noreset"):
            log(f"=== {baud} baud, {mode} ===")
            listen(args.port, baud, mode, args.seconds)
    return 0


if __name__ == "__main__":
    sys.exit(main())
