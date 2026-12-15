#!/usr/bin/env python3
"""Live endstop watcher for the Vector 3 (read-only).

Waits for the boot banner, then sends ONLY M119 once a second and prints a clear
line whenever a switch changes. Stop with Ctrl+C. Logs to logs/endstops_<timestamp>.log.
"""
import datetime as dt
import pathlib
import sys
import time

import serial

PORT = sys.argv[1] if len(sys.argv) > 1 else "/dev/cu.usbserial-A94RR9HL"
BAUD = 115200
LOG_DIR = pathlib.Path(__file__).resolve().parent / "logs"
LOG_DIR.mkdir(exist_ok=True)
LOG_PATH = LOG_DIR / f"endstops_{dt.datetime.now():%Y%m%d_%H%M%S}.log"
_log = open(LOG_PATH, "w", encoding="utf-8")


def log(msg):
    line = f"{dt.datetime.now():%H:%M:%S}  {msg}"
    print(line, flush=True)
    _log.write(line + "\n")
    _log.flush()


def main():
    log(f"log file: {LOG_PATH}")
    with serial.Serial(PORT, BAUD, timeout=0.2) as ser:
        log("waiting for printer to boot (about 11 s)...")
        buf, t0 = b"", time.time()
        while b"start" not in buf and time.time() - t0 < 20:
            buf += ser.read(ser.in_waiting or 1)
        if b"start" not in buf:
            log("no 'start' from printer; is it on and the hood down? stopping.")
            return 1
        time.sleep(4)
        ser.reset_input_buffer()
        log("READY. Press one switch at a time. Ctrl+C to stop. (Only M119 is sent.)")
        last = None
        while True:
            ser.write(b"M119\n")
            reply, t1 = b"", time.time()
            while b"ok" not in reply and time.time() - t1 < 2:
                reply += ser.read(ser.in_waiting or 1)
            state = " ".join(l.decode("ascii", "replace").strip()
                             for l in reply.splitlines() if b"_m" in l)
            if not state:
                log(f"no endstop reply (hood lifted?) raw={reply!r}")
            elif state != last:
                pressed = [p.split(":")[0] for p in state.split() if p.endswith(":H")]
                log(f"{state}   -> pressed: {', '.join(pressed) or 'none'}")
                last = state
            time.sleep(1)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        log("stopped by user")
