#!/usr/bin/env python3
"""Find the bottom (z_max) switch by lowering the bed in small steps.

Usage: v3_zmax.py --max 115 [--step 1] [--feed 150]

What it sends, and nothing else:
  M119                     check switches first (stops if z_max already pressed)
  G91                      relative moves
  repeat up to --max mm:
    G1 Z<step> F<feed>     bed DOWN <step> mm (+Z = bed down on this printer)
    (wait for the move to finish)
    M119                   read switches; stop as soon as z_max:H
  M114                     report position
  G90                      back to absolute
  M84                      motors off

Stops early (and still sends M84) on: z_max:H, no 'ok', an error/EC: reply,
an unreadable M119, or Ctrl-C. Never heats, never homes.
"""
import argparse
import datetime as dt
import pathlib
import re
import sys
import time

import serial

PORT = "/dev/cu.usbserial-A94RR9HL"
BAUD = 115200
ALARM = (b"error", b"ec:", b"thermal", b"runaway", b"kill", b"halt", b"!!")

LOG_DIR = pathlib.Path(__file__).resolve().parent / "logs"
LOG_DIR.mkdir(exist_ok=True)
LOG_PATH = LOG_DIR / f"zmax_{dt.datetime.now():%Y%m%d_%H%M%S}.log"
_log = open(LOG_PATH, "w", encoding="utf-8")


def log(msg):
    line = f"{dt.datetime.now():%H:%M:%S.%f}"[:-3] + f"  {msg}"
    print(line, flush=True)
    _log.write(line + "\n")
    _log.flush()


class Stop(Exception):
    pass


def send(ser, cmd, timeout=10.0):
    log(f"  >>> {cmd}")
    ser.write((cmd + "\n").encode("ascii"))
    reply, t0 = b"", time.time()
    while time.time() - t0 < timeout:
        reply += ser.read(ser.in_waiting or 1)
        if any(l.strip().lower().startswith(b"ok") for l in reply.splitlines()):
            time.sleep(0.2)
            reply += ser.read(ser.in_waiting)
            break
    for line in reply.splitlines() or [b"(nothing received)"]:
        log(f"  <{cmd}> {line.decode('ascii', 'replace')}")
    if any(a in reply.lower() for a in ALARM):
        raise Stop("alarm word in reply")
    if b"ok" not in reply.lower():
        raise Stop("no 'ok' (hood up? timeout?)")
    return reply.decode("ascii", "replace")


def zmax_state(reply):
    m = re.search(r"z_max:([HL])", reply)
    if not m:
        raise Stop("could not read z_max from M119")
    return m.group(1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max", type=float, required=True, help="max total mm to lower")
    ap.add_argument("--step", type=float, default=1.0)
    ap.add_argument("--feed", type=int, default=150)
    args = ap.parse_args()
    if not (0 < args.step <= 2) or not (0 < args.max <= 125) or not (50 <= args.feed <= 300):
        print("Refusing: step must be 0-2 mm, max 0-125 mm, feed 50-300.")
        return 2

    log(f"log file: {LOG_PATH}")
    log(f"lower bed up to {args.max} mm in {args.step} mm steps at F{args.feed}")
    move_wait = args.step / (args.feed / 60.0) + 0.5  # move time + margin
    lowered, found = 0.0, False
    with serial.Serial(PORT, BAUD, timeout=0.2) as ser:
        log("waiting for 'start' (board restarts on connect, ~11 s)...")
        buf, t0 = b"", time.time()
        while b"start" not in buf and time.time() - t0 < 20:
            buf += ser.read(ser.in_waiting or 1)
        if b"start" not in buf:
            log("no 'start' banner; sending nothing.")
            return 1
        t1 = time.time()
        while time.time() - t1 < 4:
            buf += ser.read(ser.in_waiting or 1)
        for line in buf.splitlines():
            log(f"  <boot> {line.decode('ascii', 'replace')}")

        result = 0
        try:
            if zmax_state(send(ser, "M119")) == "H":
                log("z_max already reads PRESSED before moving; not moving.")
                found = True
            else:
                send(ser, "G91")
                while lowered + args.step <= args.max + 1e-9:
                    send(ser, f"G1 Z{args.step:g} F{args.feed}")
                    time.sleep(move_wait)
                    lowered += args.step
                    state = zmax_state(send(ser, "M119"))
                    log(f"  lowered {lowered:g} mm, z_max:{state}")
                    if state == "H":
                        found = True
                        break
            send(ser, "M114")
        except Stop as e:
            log(f"STOP: {e}")
            result = 3
        except KeyboardInterrupt:
            log("STOP: Ctrl-C")
            result = 130
        finally:
            for cmd in ("G90", "M84"):
                try:
                    send(ser, cmd)
                except Exception as e:  # keep going so motors still get switched off
                    log(f"  (cleanup {cmd} failed: {e})")

    if found:
        log(f"RESULT: z_max switch PRESSED after lowering {lowered:g} mm")
    elif result == 0:
        log(f"RESULT: z_max NOT pressed after {lowered:g} mm (limit reached)")
    return result


if __name__ == "__main__":
    sys.exit(main())
