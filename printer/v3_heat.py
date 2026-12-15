#!/usr/bin/env python3
"""Short, supervised heat test for the Vector 3.

Usage: v3_heat.py [--nozzle 190] [--bed 50] [--hold 30] [--max-time 300]

Sends exactly:
  M105                 read starting temperatures (stops if odd)
  M104 S<nozzle>       nozzle target   (capped at 190)
  M140 S<bed>          bed target      (capped at 50)
  M105 every 2 s       watch both temperatures
  M104 S0, M140 S0     heaters OFF (always, on every exit path)
  M105 a few times     confirm they are cooling

Heaters are switched off as soon as ANY of these happens:
  - both reached target and held for --hold seconds (success)
  - --max-time seconds since heating started
  - nozzle > min(target + 10, 200) C, or bed > target + 8 C
  - nozzle has not risen 10 C after 60 s, or bed not 3 C after 120 s
  - any reading below 5 C, an error/EC:/thermal reply, a missing 'ok',
    an unreadable M105, Ctrl-C, or any other exception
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
NOZZLE_HARD_CAP = 200  # owner decision 2026-12-15: heater cut if nozzle reads above 200 C (targets still max 190)
ALARM = (b"error", b"ec:", b"thermal", b"runaway", b"kill", b"halt", b"!!")

LOG_DIR = pathlib.Path(__file__).resolve().parent / "logs"
LOG_DIR.mkdir(exist_ok=True)
LOG_PATH = LOG_DIR / f"heat_{dt.datetime.now():%Y%m%d_%H%M%S}.log"
_log = open(LOG_PATH, "w", encoding="utf-8")


def log(msg):
    line = f"{dt.datetime.now():%H:%M:%S.%f}"[:-3] + f"  {msg}"
    print(line, flush=True)
    _log.write(line + "\n")
    _log.flush()


class Stop(Exception):
    pass


def send(ser, cmd, timeout=10.0, quiet=False):
    if not quiet:
        log(f"  >>> {cmd}")
    ser.write((cmd + "\n").encode("ascii"))
    reply, t0 = b"", time.time()
    while time.time() - t0 < timeout:
        reply += ser.read(ser.in_waiting or 1)
        if any(l.strip().lower().startswith(b"ok") for l in reply.splitlines()):
            time.sleep(0.1)
            reply += ser.read(ser.in_waiting)
            break
    if not quiet:
        for line in reply.splitlines() or [b"(nothing received)"]:
            log(f"  <{cmd}> {line.decode('ascii', 'replace')}")
    if any(a in reply.lower() for a in ALARM):
        raise Stop(f"alarm in reply to {cmd}: {reply!r}")
    if b"ok" not in reply.lower():
        raise Stop(f"no 'ok' for {cmd} (hood up? timeout?)")
    return reply.decode("ascii", "replace")


def temps(ser):
    r = send(ser, "M105", quiet=True)
    m = re.search(r"T:\s*(-?\d+(?:\.\d+)?).*?B:\s*(-?\d+(?:\.\d+)?)", r)
    if not m:
        raise Stop(f"could not read M105: {r!r}")
    t, b = float(m.group(1)), float(m.group(2))
    if t < 5 or b < 5:
        raise Stop(f"sensor reading too low (T:{t} B:{b}) - wire loose?")
    return t, b


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--nozzle", type=int, default=190)
    ap.add_argument("--bed", type=int, default=50)
    ap.add_argument("--hold", type=int, default=30)
    ap.add_argument("--max-time", type=int, default=300)
    ap.add_argument("--fan-off", action="store_true", help="send M107 (print-head fan off) before heating")
    a = ap.parse_args()
    if not (0 < a.nozzle <= 190 and 0 <= a.bed <= 50 and a.max_time <= 300 and 0 <= a.hold <= 120):
        print("Refusing: nozzle max 190, bed max 50, max-time max 300 s, hold max 120 s.")
        return 2

    log(f"log file: {LOG_PATH}")
    log(f"heat test: nozzle {a.nozzle} C, bed {a.bed} C, hold {a.hold} s, limit {a.max_time} s")
    heaters_on = False
    result = 0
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

        try:
            # The bed reading is ~2 C for the first 1-2 M105s after the board
            # restarts (seen repeatedly), so let readings settle first: read raw
            # M105 once a second until 3 in a row agree within 2 C (max 15 s).
            hist = []
            for _ in range(15):
                r = send(ser, "M105", quiet=True)
                m = re.search(r"T:\s*(-?\d+(?:\.\d+)?).*?B:\s*(-?\d+(?:\.\d+)?)", r)
                if m:
                    hist.append((float(m.group(1)), float(m.group(2))))
                    log(f"  settle: T:{hist[-1][0]} B:{hist[-1][1]}")
                    last3 = hist[-3:]
                    if len(last3) == 3 and all(
                        abs(x[0] - last3[0][0]) <= 2 and abs(x[1] - last3[0][1]) <= 2 for x in last3
                    ):
                        break
                time.sleep(1)
            t_start, b_start = temps(ser)
            log(f"  start temps: nozzle {t_start} C, bed {b_start} C")
            if t_start > 40 or b_start > 40:
                raise Stop("already warm at start - odd, not heating")

            if a.fan_off:
                send(ser, "M107")
            heaters_on = True  # set before sending so cleanup always runs
            send(ser, f"M104 S{a.nozzle}")
            if a.bed > 0:
                send(ser, f"M140 S{a.bed}")
            hs = time.time()
            reached_at = None
            while True:
                time.sleep(2)
                el = time.time() - hs
                t, b = temps(ser)
                log(f"  {el:5.0f} s  nozzle {t:5.1f} / {a.nozzle}   bed {b:5.1f} / {a.bed}")
                if t > min(a.nozzle + 10, NOZZLE_HARD_CAP):
                    raise Stop(f"nozzle overshoot {t} C")
                if b > max(a.bed, b_start) + 8:  # bed target 0 -> compare with its starting temp
                    raise Stop(f"bed overshoot {b} C")
                if el > 60 and t < t_start + 10:
                    raise Stop("nozzle not heating (rose < 10 C in 60 s)")
                if el > 120 and a.bed > 0 and b < b_start + 3:
                    raise Stop("bed not heating (rose < 3 C in 120 s)")
                if reached_at is None and t >= a.nozzle - 3 and (a.bed == 0 or b >= a.bed - 2):
                    reached_at = time.time()
                    log(f"  both at target after {el:.0f} s; holding {a.hold} s")
                if reached_at and time.time() - reached_at >= a.hold:
                    log("  hold complete - SUCCESS")
                    break
                if el > a.max_time:
                    log(f"  time limit {a.max_time} s reached")
                    result = 5
                    break
        except Stop as e:
            log(f"STOP: {e}")
            result = 3
        except KeyboardInterrupt:
            log("STOP: Ctrl-C")
            result = 130
        except Exception as e:
            log(f"STOP: unexpected {e!r}")
            result = 4
        finally:
            if heaters_on:
                for cmd in ("M104 S0", "M140 S0"):
                    for attempt in range(3):
                        try:
                            ser.write((cmd + "\n").encode("ascii"))
                            log(f"  >>> {cmd} (heater OFF, attempt {attempt + 1})")
                            time.sleep(0.5)
                            r = ser.read(ser.in_waiting or 1)
                            log(f"  <{cmd}> {r.decode('ascii', 'replace').strip()}")
                            if b"ok" in r.lower():
                                break
                        except Exception as e:
                            log(f"  ({cmd} failed: {e!r})")
                try:
                    for _ in range(5):
                        time.sleep(2)
                        r = send(ser, "M105", quiet=True)
                        log(f"  cooling: {r.strip()}")
                except Exception as e:
                    log(f"  (cooling readout failed: {e!r})")
    log(f"done, result {result}. HEATERS SENT OFF." if heaters_on else f"done, result {result}.")
    return result


if __name__ == "__main__":
    sys.exit(main())
