"""Careful moves of the bed and head. For jobs given to worker.submit().

Heights here are the gap between nozzle and bed in mm, as the app remembers
them. Every move is followed by M114, whose reply only comes once the move has
finished, and which shows that the printer agrees about where it is.
"""
import re

from .gate import Refused
from .link import LinkError, NotAnswering

SLOW = 150              # mm per minute: faster, the bed of one printer stuck at one spot
SIDEWAYS = 3000
HOMING_SECONDS = 90     # silence is no fault for so long, even with a heater on
WHOLE_WAY = 23          # seconds for the bed. All of it took 25.7 on one printer, 2.7 if already there
SIDE = 6                # seconds for the head, each way
MARGIN = 15             # seconds more, before the app gives up: then the hood is up, most likely
# Switching off clears the command, as the printer's USB chip loses its power too.
STILL_MOVES = ("Take your hands out before you close it, as the bed or the head may move at once. If you "
               "need to reach in, switch the printer off first.")
NO_ANSWER = f"The printer does not answer. Is the hood fully down? {STILL_MOVES}"
PLACE = re.compile(r"X:(-?\d+\.?\d*)\s*Y:(-?\d+\.?\d*)\s*Z:(-?\d+\.?\d*)")


def check_place(printer, timeout=3):
    """Raise unless the printer answers, has finished moving and is where the app thinks."""
    reply = " ".join(printer.link.ask("M114", timeout))
    found = PLACE.search(reply)
    state = printer.gate.state
    agrees = found and all(abs(float(said) - thought) <= 0.1
                           for axis, said, thought in zip("XYZ", found.groups(), state.position)
                           if axis in state.homed)
    if not agrees:
        printer.gate.forget_position()
        raise LinkError("The printer is not where the app thought it was, so nothing more will "
                        "move until the bed is sent to the bottom again.")


def gap(printer):
    state = printer.gate.state
    if "Z" not in state.homed:
        raise Refused("The app does not know where the bed is. Find the bed's position first.")
    return state.position[2] + state.offset[2]


def move_bed(printer, to):
    """Move the bed to this gap, slowly, and wait until it is there."""
    distance = abs(to - gap(printer))
    check_place(printer)                    # also proves the hood is down, before anything moves
    printer.link.ask("G90")
    _move(printer, f"G1 Z{to - printer.gate.state.offset[2]:.2f} F{SLOW}", distance / SLOW * 60)


def move_head(printer, x, y):
    check_place(printer)
    printer.link.ask("G90")
    _move(printer, f"G1 X{x:g} Y{y:g} F{SIDEWAYS}", 15)


def homing_seconds(axes):
    """How long to wait for the reply, which only comes once all of it is over.

    Always enough for the whole way: after a move that got stuck, the bed is not where the app
    and the printer believe.
    """
    return MARGIN + sum(WHOLE_WAY if axis == "Z" else SIDE for axis in axes.split())


def home(printer, axes="Z"):
    """Z is the bed, which goes down to its switch at the bottom.

    If the hood goes up just before the printer reads the command, nothing moves until it is
    closed again, and nothing but the time tells the app.
    """
    printer.link.ask("M114", 3)             # is the hood down?
    printer.expect_busy(HOMING_SECONDS)
    try:
        printer.link.ask(f"G28 {axes}", homing_seconds(axes))
    except NotAnswering as problem:
        printer.gate.forget_position()      # it counts as there once it is sent, but may still have to go
        raise NotAnswering(NO_ANSWER) from problem
    if "Z" in axes:
        printer.on_event("bed lowered", None)       # the printer has confirmed it, not only got it


def _move(printer, command, seconds):
    printer.expect_busy(seconds + 20)
    printer.link.ask(command)
    check_place(printer, seconds + 20)
