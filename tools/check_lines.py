"""B14: does the printer check numbered lines, and ask again for a damaged one?

Cold: sends only temperature questions, and heaters and motors off at the end.

    .venv/bin/python tools/check_lines.py             the real printer
    .venv/bin/python tools/check_lines.py --pretend   the pretend one
"""
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from vector3 import ports
from vector3.gate import Gate
from vector3.link import LinkError, PrinterLink
from vector3.safety import Supervisor

LINES, DAMAGED = 8, 5

PLAN = f"""This sends, with no heat and no movement:
  M110 N-1         start counting lines
  M105             {LINES} times, as numbered lines 0 to {LINES - 1}. Reads the temperatures.
                   Line {DAMAGED} is damaged on purpose the first time, then sent again.
  M104 S0, M140 S0, M84   heaters and motors off, at the end
"""


def damage(core, number):
    """Spoil the checksum of this line, once, as it goes out."""
    write, done = core.printer.write, []

    def spoiled(data):
        if not done and data.startswith(b"N%d " % number):
            done.append(data)
            print("           (damaged on purpose)")
            data = re.sub(rb"\*(\d+)", lambda found: b"*%d" % (int(found[1]) ^ 1), data)
        return write(data)
    core.printer.write = spoiled
    return done


def check(port, log_dir):
    asked_again = []

    def heard(direction, text):
        if direction in ("sent", "received", "problem"):
            print(f"  {direction:9}{text.strip()}")
        if direction == "received" and text.startswith("Resend"):
            asked_again.append(text.strip())
    link = PrinterLink(log_dir=log_dir, gate=Gate())
    # Slow polling: between numbered lines the watchdog has nothing to ask.
    boss = Supervisor(port, link, poll=60, guard_args=["--quiet"])
    print("Connecting. The printer restarts, which takes about 15 seconds...")
    try:
        boss.connect()
        link.on_line = heard
        link.begin_print()
        spoiled = damage(link._core, DAMAGED)
        for _ in range(LINES):
            link.print_line("M105")
        link.end_print()
    finally:
        link.end_print()
        result = boss.close()
        print(f"Heaters off: {'yes' if result.heaters_off else 'NOT CONFIRMED. Use the power switch.'}")
    good = bool(spoiled) and asked_again == [f"Resend:{DAMAGED}"]
    print("PASSED: numbered lines were accepted, and the damaged one was asked for again."
          if good else f"NOT AS EXPECTED: the printer asked again for {asked_again or 'nothing'}.")
    return good


def main():
    print(PLAN)
    try:
        if "--pretend" in sys.argv:
            from vector3.fake_printer import FakePort
            with FakePort(speed=20) as fake:
                return 0 if check(fake.path, ROOT / "logs") else 1
        port = ports.look().port
        ports.check_may_connect(port)
        if input("Beside the printer, hood closed? Type yes to start: ").strip().lower() != "yes":
            print("Nothing was sent.")
            return 1
        return 0 if check(port, ROOT / "logs") else 1
    except LinkError as problem:
        print(f"STOPPED: {problem}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
