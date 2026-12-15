#!/usr/bin/env python3
"""Read-only probe for the Eaglemoss Vector 3.

Opens the serial port, tries each baud rate in turn, waits for a boot banner,
then sends ONLY read-only queries (M115, M105, and optionally M114/M119).
Everything is printed and logged to logs/probe_<timestamp>.log.

Any command not in READ_ONLY is refused by send(), so this script cannot heat,
move or flash the printer.
"""
import argparse
import datetime as dt
import pathlib
import sys
import time

import serial

READ_ONLY = {"M115", "M105", "M114", "M119"}
DEFAULT_PORT = "/dev/cu.usbserial-A94RR9HL"
BAUDS = [115200, 250000]

LOG_DIR = pathlib.Path(__file__).resolve().parent / "logs"
LOG_DIR.mkdir(exist_ok=True)
LOG_PATH = LOG_DIR / f"probe_{dt.datetime.now():%Y%m%d_%H%M%S}.log"
_log = open(LOG_PATH, "w", encoding="utf-8")


def log(msg):
    line = f"{dt.datetime.now():%H:%M:%S.%f}"[:-3] + f"  {msg}"
    print(line)
    _log.write(line + "\n")
    _log.flush()


def printable_ratio(data: bytes) -> float:
    if not data:
        return 1.0
    ok = sum(1 for b in data if b in (9, 10, 13) or 32 <= b < 127)
    return ok / len(data)


def read_for(ser, seconds, label):
    """Read whatever arrives for `seconds`; log each line. Returns raw bytes."""
    buf = b""
    end = time.time() + seconds
    while time.time() < end:
        chunk = ser.read(ser.in_waiting or 1)
        if chunk:
            buf += chunk
            end = max(end, time.time() + 0.5)  # keep listening while data flows
    for raw in buf.splitlines():
        log(f"  <{label}> {raw.decode('ascii', 'replace')!s}  (raw={raw!r})"
            if printable_ratio(raw) < 0.9 else f"  <{label}> {raw.decode('ascii')}")
    if not buf:
        log(f"  <{label}> (nothing received)")
    return buf


def send(ser, cmd, wait=3.0):
    if cmd.split()[0].upper() not in READ_ONLY:
        raise RuntimeError(f"Refusing non read-only command: {cmd!r}")
    log(f"  >>> {cmd}")
    ser.write((cmd + "\n").encode("ascii"))
    ser.flush()
    return read_for(ser, wait, cmd)


def probe(port, baud, extra):
    log(f"=== {port} @ {baud} baud ===")
    try:
        ser = serial.Serial(port, baud, timeout=0.2)
    except serial.SerialException as e:
        log(f"  open failed: {e}")
        return None
    with ser:
        # Opening the port toggles DTR, which normally resets a Melzi/Arduino board.
        # The Vector 3 takes ~11 s after open to print "start"; anything sent
        # before that is lost (and may keep the bootloader waiting). So wait.
        log("  port open, waiting up to 20 s for 'start' banner (sending nothing)...")
        banner = b""
        t0 = time.time()
        while time.time() - t0 < 20 and b"start" not in banner:
            banner += ser.read(ser.in_waiting or 1)
        for raw in banner.splitlines():
            log(f"  <boot> {raw.decode('ascii', 'replace')}")
        banner += read_for(ser, 4.0, "boot")  # catch lines that follow "start"
        if b"start" not in banner:
            log("  no 'start' banner seen; not sending any commands at this baud")
            return False
        results = {"banner": banner}
        results["M115"] = send(ser, "M115")
        results["M105"] = send(ser, "M105")
        if extra:
            results["M114"] = send(ser, "M114")
            results["M119"] = send(ser, "M119")
    allbytes = b"".join(results.values())
    ratio = printable_ratio(allbytes)
    ok = bool(allbytes) and ratio > 0.9 and b"ok" in allbytes.lower()
    log(f"  summary: {len(allbytes)} bytes, printable={ratio:.0%}, "
        f"'ok' seen={b'ok' in allbytes.lower()} -> {'LOOKS GOOD' if ok else 'no valid response'}")
    return ok


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", default=DEFAULT_PORT)
    ap.add_argument("--baud", type=int, action="append",
                    help="baud rate(s) to try (default: 115200 then 250000)")
    ap.add_argument("--extra", action="store_true", help="also send M114 and M119")
    args = ap.parse_args()
    log(f"log file: {LOG_PATH}")
    for baud in args.baud or BAUDS:
        if probe(args.port, baud, args.extra):
            log(f"RESULT: working baud = {baud}")
            return 0
    log("RESULT: no baud rate gave a valid response")
    return 1


if __name__ == "__main__":
    sys.exit(main())
