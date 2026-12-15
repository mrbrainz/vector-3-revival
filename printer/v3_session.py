#!/usr/bin/env python3
"""Keep ONE connection open so the printer remembers where it homed.

Every new connection resets the board (and loses the home position), so for
bed levelling this script stays connected and takes commands one line at a
time from a named pipe:

    v3_session.py &                       # start (runs until QUIT)
    echo "G28" > logs/session.fifo        # send a command
    echo "QUIT" > logs/session.fifo       # motors off, disconnect

Rules (same as v3_send.py, stricter on heat):
- Heater commands (M104/M109/M140/M190) are always refused here.
- Flashing/EEPROM/PID commands are always refused.
- If a reply has an alarm word (error/EC:/thermal/...) or no 'ok', the
  session sends M84 and exits.
Log: logs/session_<timestamp>.log
"""
import datetime as dt
import os
import pathlib
import sys
import time

import serial

PORT = "/dev/cu.usbserial-A94RR9HL"
BAUD = 115200
HEAT = {"M104", "M109", "M140", "M190"}
NEVER = {"M500", "M502", "M997", "M999", "M350", "M92", "M301", "M304", "M303"}
ALARM = (b"error", b"ec:", b"thermal", b"runaway", b"kill", b"halt", b"!!")

BASE = pathlib.Path(__file__).resolve().parent / "logs"
BASE.mkdir(exist_ok=True)
FIFO = BASE / "session.fifo"
LOG_PATH = BASE / f"session_{dt.datetime.now():%Y%m%d_%H%M%S}.log"
_log = open(LOG_PATH, "w", encoding="utf-8")


def log(msg):
    line = f"{dt.datetime.now():%H:%M:%S.%f}"[:-3] + f"  {msg}"
    print(line, flush=True)
    _log.write(line + "\n")
    _log.flush()


def send(ser, cmd, timeout):
    log(f"  >>> {cmd}")
    ser.write((cmd + "\n").encode("ascii"))
    reply, t0 = b"", time.time()
    while time.time() - t0 < timeout:
        reply += ser.read(ser.in_waiting or 1)
        if any(l.strip().lower().startswith(b"ok") for l in reply.splitlines()) and reply.endswith(b"\n"):
            break
    for line in reply.splitlines() or [b"(nothing received)"]:
        log(f"  <{cmd}> {line.decode('ascii', 'replace')}")
    if any(a in reply.lower() for a in ALARM):
        return "alarm"
    if b"ok" not in reply.lower():
        return "no-ok"
    return "ok"


def main():
    if FIFO.exists():
        FIFO.unlink()
    os.mkfifo(FIFO)
    log(f"log file: {LOG_PATH}")
    log(f"command pipe: {FIFO}")
    with serial.Serial(PORT, BAUD, timeout=0.2) as ser:
        buf, t0 = b"", time.time()
        while b"start" not in buf and time.time() - t0 < 20:
            buf += ser.read(ser.in_waiting or 1)
        if b"start" not in buf:
            log("no 'start' banner; sending nothing.")
            return 1
        time.sleep(4)
        buf += ser.read(ser.in_waiting)
        for line in buf.splitlines():
            log(f"  <boot> {line.decode('ascii', 'replace')}")
        log("READY")
        while True:
            with open(FIFO, "r") as f:  # blocks until a writer sends something
                lines = [l.strip() for l in f.read().splitlines() if l.strip()]
            for cmd in lines:
                if cmd.upper() == "QUIT":
                    send(ser, "M84", 10)
                    log("QUIT: motors off, disconnecting")
                    FIFO.unlink()
                    return 0
                word = cmd.split()[0].upper()
                if word in HEAT or word in NEVER:
                    log(f"  REFUSED {cmd!r} (not allowed in session)")
                    continue
                timeout = 180 if word == "G28" else 60
                r = send(ser, cmd, timeout)
                if r != "ok":
                    log(f"STOP ({r}): sending M84 and ending session")
                    try:
                        send(ser, "M84", 10)
                    finally:
                        FIFO.unlink()
                    return 3
            log("READY")


if __name__ == "__main__":
    sys.exit(main())
