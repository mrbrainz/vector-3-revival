"""Where a print may pause, and whether the commands bring everything back as it was."""
import math
import re
from dataclasses import replace
from pathlib import Path

import pytest

from vector3 import pause as P
from vector3 import printjob
from vector3.gate import Gate, Limits, State

ROOT = Path(__file__).resolve().parent.parent
FILES = [ROOT / "printer" / "cube_20mm.gcode",
         *sorted((ROOT / "tests" / "fixtures").glob("*.gcode"))]
START = """M140 S50
M104 S190
M107
G21
G90
M82
G28
G92 Z134.1
M190 S50
M109 S190
G92 E0
G1 Z130 F150
G1 X10 Y15 F3000
G1 Z0.3 F150
G1 Y80 E5.3 F600
G92 E0
"""
END = "M104 S0\nM140 S0\nM107\nG91\nG1 E-2 F1800\nG1 Z5 F150\nG90\nG28 X Y\nM84\n"


def square(z, x=60, y=60, size=20, pull=1.5):
    """Two lines, each with a move to its start and the filament pulled back meanwhile."""
    out = [f"G1 E-{pull} F1800", f"G1 Z{z:g} F150"] if pull else [f"G1 Z{z:g} F150"]
    for side in y, y + size:
        out += [f"G1 X{x} Y{side} F3000", *(["G1 E0 F1800"] if pull else []), "G1 F900",
                f"G1 X{x + size} Y{side} E1.5", "G92 E0", *([f"G1 E-{pull} F1800"] if pull else [])]
    return "\n".join([*out, *(["G1 E0 F1800"] if pull else []), ""])


def tower(heights, **more):
    return "".join(square(z, **more) for z in heights)


LAYERS = [0.3, 0.5, 0.7, 0.9, 1.1]
BODY = tower(LAYERS)
RELATIVE = "M83\n" + "".join(
    f"G1 E-0.8 F1800\nG1 Z{z} F150\nG1 X50 Y50 F3000\nG1 E0.8 F1800\nG1 X80 Y50 E1.2 F900\n"
    f"G91\nG1 Y10 F3000\nG1 X-30 E1.23456 F1100\nG90\n" for z in LAYERS) + "M82\n"
RELATIVE_MOVES = "M83\nG91\n" + "".join(
    "G1 X-20 Y1.1 F2900\nG1 X20 E0.9 F700\nG1 X-20 Y-1.1 F2900\nG1 X20 E0.7\nG1 Z0.2 F150\n"
    for _ in range(9)) + "G90\nM82\n"
TEXTS = {
    "pulls back": START + BODY + END,
    "never pulls back": START + tower(LAYERS, pull=0) + END,
    "filament counted from the last place": START + RELATIVE + END,
    "all counted from the last place": START + "G1 X70 Y70 F3000\n" + RELATIVE_MOVES + END,
    "fan at half speed, 205 and 55": START + square(0.3) + "M106 S127.5\nM104 S205\nM140 S55\n"
    + tower(LAYERS[1:]) + END,
    "fan without a number": START + square(0.3) + "M106\n" + tower(LAYERS[1:]) + END,
    "height as the printer counts it": START.replace("G92 Z134.1\n", "").replace("Z0.3", "Z-13.8")
    + tower([z - 14.1 for z in LAYERS]) + END,
    "sides counted from elsewhere": START + "G92 X-30 Y5\n" + tower(LAYERS, x=0, y=30) + END,
    "one tall part and then another": START + tower([0.3, 10, 20, 30, 40, 50], x=20, y=20)
    + "G1 Z60 F150\nG1 X100 Y100 F3000\n" + tower([0.3, 0.5, 5], x=100, y=100) + END,
}


def steps_of(text):
    return printjob._steps(text.splitlines(), "PLA", Limits())


def places_of(text):
    steps = steps_of(text)
    return steps, P.find(steps, "PLA")


@pytest.fixture(params=[*TEXTS, *FILES], ids=lambda one: getattr(one, "stem", one))
def job(request):
    if isinstance(request.param, str):
        return places_of(TEXTS[request.param])
    loaded = printjob.load(request.param, "PLA")            # as the app reads a file
    if not loaded.check.ok:
        why = loaded.check.refusals[0].message.partition(". ")[0]
        assert request.param.name == "box_other_start.gcode", why      # any other must be printed
        pytest.skip(f"the app refuses this file, as it should: {why}")
    return loaded.steps, P.find(loaded.steps, "PLA")


class Machine:
    """A second opinion: where a real printer's nozzle would be, worked out without gate.py."""

    def __init__(self):
        self.counted, self.real = dict.fromkeys("XYZE", 0.0), dict.fromkeys("XYZE", 0.0)
        self.relative = self.relative_e = False
        self.fan = self.nozzle = self.bed = 0.0
        self.speed, self.held, self.top = 1500.0, False, 0.0
        self.moves = []             # (real place before, real place after, seconds)
        self.homings = []           # the same for the sides, without the seconds

    def everything(self):
        return [*self.counted.values(), *(self.real[axis] for axis in "XYZ"), self.relative,
                self.relative_e, self.fan, self.nozzle, self.bed, self.speed, self.held]

    def do(self, command):
        name, *words = command.split(" ")
        values = {word[0]: float(word[1:]) if word[1:] else None for word in words}
        if name in ("G0", "G1"):
            self.speed = values.pop("F", self.speed)
            before = dict(self.real)
            for axis, value in values.items():
                by = value if self.relative or axis == "E" and self.relative_e \
                    else value - self.counted[axis]
                self.counted[axis] += by
                self.real[axis] += by
            over = max(0.0, self.counted["Z"] - 130)        # the firmware's own cap
            self.counted["Z"], self.real["Z"] = self.counted["Z"] - over, self.real["Z"] - over
            if set(values) & set("XYZ"):
                assert self.held, "moved without knowing where it is"
            length = math.dist([before[a] for a in "XYZ"], [self.real[a] for a in "XYZ"])
            self.moves.append((before, dict(self.real), 60 * length / self.speed))
        elif name == "G28":
            for axis in [axis for axis in "XYZ" if axis in (values or "XYZ")]:
                before = dict(self.real)
                self.counted[axis], self.real[axis] = (120, 134.1) if axis == "Z" else (0, 0)
                if axis != "Z":
                    self.homings.append((before, dict(self.real)))
            self.held = True
        elif name == "G92":
            self.counted.update(values)
        elif name in ("G90", "G91"):
            self.relative = name == "G91"
        elif name in ("M82", "M83"):
            self.relative_e = name == "M83"
        elif name in ("M106", "M107"):
            self.fan = values.get("S", 255.0) if name == "M106" else 0.0
        elif name == "M104":
            self.nozzle = values["S"]
        elif name == "M140":
            self.bed = values["S"]
        elif name == "M84":
            self.held = False
        else:
            assert name in ("G4", "G21"), command


def some(spots, most=60):
    return [*spots[::max(1, len(spots) // most)], spots[-1]]


def whole(spot, places):
    """Everything that is sent in one pause, as (part, command)."""
    parts = [("pause", P.pause(spot, places)), *[("out", P.pull_out())] * 3,
             ("cool", P.cool_down()), ("off", P.let_go()), ("back", P.come_back(spot, places)),
             ("warm", P.warm_up(spot)), *[("in", P.push_in())] * 4,
             ("carry on", P.carry_on(spot, places))]
    return [(part, command) for part, commands in parts for command in commands]


def test_everything_is_as_before_the_pause(job):
    steps, places = job
    assert places.spots
    wanted = {spot.at: spot for spot in some(places.spots)}
    gate, machine = Gate(Limits()), Machine()
    gate.choose_material("PLA")
    seconds = out = most_out = 0.0      # out: mm of filament
    for at, step in enumerate(steps):
        if at in wanted:
            spot, was = wanted[at], machine.everything()
            assert spot.state == gate.state and spot.seconds == pytest.approx(seconds)
            paused = Gate(Limits())
            paused.material, paused.state = gate.material, gate.state
            pushed = 0.0
            for part, command in whole(spot, places):
                paused.sending(command)                     # raises if the gate refuses it
                before = machine.real["E"]
                assert len(command) <= printjob.LONGEST
                machine.do(command)
                pushed += machine.real["E"] - before if part == "carry on" else 0
                if command == "M84":        # by hand, and nobody can tell how far
                    machine.real.update(X=33.0, Y=44.0, Z=77.0)
            assert machine.everything() == pytest.approx(was, abs=0.001)
            assert P.FEED_MM - pushed == pytest.approx(most_out - out, abs=0.001)
            assert P.is_back(paused.state, spot)
            assert step.feeds
        if step.command:
            gate.sending(step.command)
            before = machine.real["E"]
            machine.do(step.command)
            out += machine.real["E"] - before
            most_out = max(most_out, out)
        seconds += step.seconds


def test_the_head_stays_clear_of_what_is_printed(job):
    steps, places = job
    machine, wanted = Machine(), {spot.at: spot for spot in some(places.spots, 20)}
    top = 0.0
    for at, step in enumerate(steps):
        if at in wanted:
            spot, machine.moves = wanted[at], []
            assert spot.top == pytest.approx(top) and machine.real["Z"] - spot.gap < 0.001
            for _part, command in whole(spot, places):
                machine.do(command)
            for before, after, seconds in machine.moves:
                assert seconds <= 10.1                  # it answers nothing meanwhile
                if (before["X"], before["Y"]) != (after["X"], after["Y"]):
                    assert before["Z"] == after["Z"] >= top + 9.99
            parked = [after for before, after, _seconds in machine.moves
                      if before["E"] != after["E"] and (after["X"], after["Y"]) == places.park]
            assert len(parked) >= 8 and min(place["Z"] for place in parked) >= 24.99
        if step.command:
            before = dict(machine.real)
            machine.do(step.command)
            if step.feeds and (before["X"], before["Y"]) != (machine.real["X"], machine.real["Y"]):
                top = max(top, machine.real["Z"])


def test_hands_are_only_near_a_cold_printer(job):
    _steps, places = job
    spot = places.spots[0]
    machine = Machine()
    machine.held, machine.bed, machine.nozzle = True, 50, 190
    for part, command in whole(spot, places):
        machine.do(command)
        if part == "cool":
            assert (machine.nozzle, machine.bed) == (0, 50)
        if part == "off":
            last = machine.nozzle, machine.bed, machine.fan, machine.held
        if part == "back":
            assert machine.nozzle == 0 and "E" not in command
            assert machine.bed == spot.state.bed_target
    assert last == (0, 0, 0, False)


def test_the_very_commands():
    """Written out, for the owner to read. Changing one needs the owner's yes: see B60."""
    _steps, places = places_of(TEXTS["fan at half speed, 205 and 55"])
    spot = places.spots[1]
    assert P.pause(spot, places) == (
        "G90", "G1 Z20.5 F150", "G1 Z40.5 F150", "G1 X130 Y130 F3000", "M107", "M82")
    assert P.pull_out() == ("G92 E0", "G1 E-5 F60", "G4 P1", "G92 E0")
    assert P.cool_down() == ("M104 S0", "M106 S255")
    assert P.let_go() == ("M107", "M140 S0", "M84")
    assert P.come_back(spot, places) == (
        "M140 S55", "G28 Z", "G28 X Y", "G92 Z134.1", "G1 Z130 F150", "G1 X130 Y130 F3000",
        "G1 Z109 F150", "G1 Z88 F150", "G1 Z67 F150", "G1 Z46 F150", "G1 Z25 F150")
    assert P.warm_up(spot) == ("M104 S205",)
    assert P.push_in() == ("G92 E0", "G1 E5 F60", "G4 P1", "G92 E0")
    assert P.carry_on(spot, places) == (
        "G92 E0", "G1 E5 F60", "G4 P1", "G92 E0", "G1 E-1.5 F1800", "G1 X60 Y80 F3000",
        "G1 Z0.5 F150", "M106 S127.5", "G92 E-1.5", "M82", "G90", "G1 F3000")


# ---- where --------------------------------------------------------------------
def test_a_nozzle_that_is_still_lifted_is_not_a_higher_layer():
    """Some slicers push the filament back first and lower the nozzle after that."""
    lifted = "".join(f"G1 E-1.5 F1800\nG1 Z{z + 0.4:g} F150\nG1 X{x} Y50 F3000\nG1 E0 F1800\n"
                     f"G1 Z{z:g} F150\nG1 X{x} Y80 E1.5 F900\nG92 E0\n"
                     for z in LAYERS for x in (50, 55, 60))
    steps, places = places_of(START + lifted + END)
    assert len(places.spots) == 12
    assert {steps[spot.at].command for spot in places.spots} == {"G1 E0 F1800"}
    assert [steps[spot.at + 1].command for spot in places.spots[::3]] == [
        "G1 Z0.5 F150", "G1 Z0.7 F150", "G1 Z0.9 F150", "G1 Z1.1 F150"]


def test_only_from_the_second_layer_to_the_last_plastic():
    steps, places = places_of(TEXTS["pulls back"])
    assert [round(spot.gap, 3) for spot in places.spots] == [0.5, 0.5, 0.7, 0.7, 0.9, 0.9, 1.1, 1.1]
    for spot in places.spots:
        assert steps[spot.at].command == "G1 E0 F1800"      # it begins the line
        assert re.fullmatch(r"G1 X60 Y\d+ F3000", steps[spot.at - 1].command)
    first, last = places.spots[0].at, places.spots[-1].at
    assert places.after(0) == places.after(first) == places.spots[0]
    assert places.after(first + 1) == places.spots[1] and places.after(last + 1) is None
    assert places.why_not(0) == places.why_not(first - 1) == P.TOO_EARLY
    assert places.why_not(first) == places.why_not(last) == ""
    assert places.why_not(last + 1) == places.why_not(len(steps)) == P.NO_MORE


def test_the_first_layer_of_a_second_part_is_a_first_layer_too():
    _steps, places = places_of(TEXTS["one tall part and then another"])
    assert [round(spot.gap, 3) for spot in places.spots][-4:] == [0.5, 0.5, 5, 5]
    assert {spot.top for spot in places.spots[-4:]} == {50}


@pytest.mark.parametrize("body", [square(0.3), "G1 X50 Y50 E3 F600\nG1 X70 Y50 Z40 E9\n", ""],
                         ids=["one layer", "one long line", "nothing"])
def test_a_print_with_no_place_to_pause(body):
    steps, places = places_of(START + body + END)
    assert places.spots == () and places.after(0) is None
    assert places.why_not(0) == places.why_not(len(steps)) == P.NO_MORE


def test_a_line_printed_at_the_end_with_no_part_after_it_is_no_place():
    steps, places = places_of(START + BODY + "G1 X5 Y5 F3000\nG1 E3 F300\n" + END)
    assert places.spots == places_of(TEXTS["pulls back"])[1].spots


def test_too_tall_to_make_room():
    steps, places = places_of(START + tower([0.3, 50, 104.9, 105.1, 110]) + END)
    assert max(spot.gap for spot in places.spots) == 104.9
    tallest = places.spots[-1]
    assert P.pause(tallest, places)[1:3] == ("G1 Z117.45 F150", "G1 Z130 F150")
    assert places.why_not(tallest.at) == ""
    assert places.why_not(tallest.at + 1) == P.TOO_TALL
    assert places.why_not(len(steps)) == P.NO_MORE


def test_the_tallest_part_counts_and_not_the_one_being_printed():
    text = START + tower([0.3, 50, 110], x=20, y=20) + "G1 Z120 F150\nG1 X100 Y100 F3000\n" \
        + tower([0.3, 0.5, 5], x=100, y=100) + END
    steps, places = places_of(text)
    assert [round(spot.gap) for spot in places.spots] == [50, 50]
    assert places.why_not(places.spots[-1].at + 1) == P.TOO_TALL


def test_not_where_the_file_has_pulled_out_the_filament():
    odd = square(0.5).replace("G1 E-1.5 F1800", "G1 E-25 F1800", 1)
    _steps, places = places_of(START + square(0.3) + odd + square(0.7) + END)
    assert [round(spot.gap, 3) for spot in places.spots] == [0.5, 0.7, 0.7]


# ---- the parking place ----------------------------------------------------------
def nearest(steps, corner, after):
    """How near the head comes to a corner while it is low, from this step on, and how near the
    part is. Looked at every quarter of a millimetre, homing at the end included."""
    machine, passes, part, began, over = Machine(), math.inf, math.inf, False, False
    for at, step in enumerate(steps):
        machine.moves, machine.homings = [], []
        if step.command:
            machine.do(step.command)
        for start, end, *_seconds in [*machine.moves, *machine.homings]:
            length = math.dist((start["X"], start["Y"]), (end["X"], end["Y"]))
            low = at >= after and min(start["Z"], end["Z"]) < P.LOW
            over = over or began and length > 0 and not step.feeds      # the line at the start
            plastic = step.feeds and length > 0
            began = began or plastic
            if low or plastic and over:
                count = 1 + int(4 * length)
                near = min(math.dist(corner, [start[a] + (end[a] - start[a]) * n / count
                                              for a in "XY"]) for n in range(count + 1))
                passes = min(passes, near) if low else passes
                part = min(part, near) if plastic and over else part
    return passes, part


@pytest.mark.parametrize("text", [
    *TEXTS.values(), *(START + tower(LAYERS, x=x, y=y) + END for x, y in
                       [(100, 100), (20, 100), (20, 20), (100, 20), (115, 115)])],
    ids=[*TEXTS, "back right", "back left", "front left", "front right", "far back right"])
def test_the_corner_with_the_most_room_for_the_pile(text):
    steps, places = places_of(text)
    rooms = {corner: min(nearest(steps, corner, places.spots[0].at)) for corner in P.CORNERS}
    assert places.room == pytest.approx(rooms[places.park], abs=0.1)
    assert places.room >= max(rooms.values()) - 0.1
    for spot in places.spots:
        passes, part = nearest(steps, places.park, spot.at)
        assert places.pile_in_the_way(spot) == (passes < P.PILE or part < P.BESIDE)


def test_the_pile_never_falls_on_a_tall_part():
    """No place to pause is low here, but the part stands in one of the corners."""
    _steps, places = places_of(START + tower([0.3, 60, 80], x=5, y=115) + END)
    assert places.park == (130, 20) and places.room > 100
    assert not any(places.pile_in_the_way(spot) for spot in places.spots)
    corners = [(5, 115), (115, 115), (115, 5), (5, 5)]
    _steps, full = places_of(START + "".join(square(z, *corner) for z in [0.3, 60, 80]
                                             for corner in corners) + END)
    assert full.room < P.BESIDE and all(full.pile_in_the_way(spot) for spot in full.spots)


def test_homing_at_the_end_counts():
    """It used to park at (10, 20) here, and G28 X Y then passed 10 mm from the pile."""
    _steps, places = places_of(START + tower(LAYERS, x=100, y=100) + END)
    assert places.park == (130, 20) and places.room == pytest.approx(math.hypot(10, 80))
    assert not any(places.pile_in_the_way(spot) for spot in places.spots)


def test_a_move_without_printing_counts():
    """The plastic is 34 mm away or more, but between two lines the head passes at 24 mm."""
    def line(z, a, b):
        return (f"G1 Z{z:g} F150\nG1 X{a[0]} Y{a[1]} F3000\nG1 X{b[0]} Y{b[1]} E2 F900\nG92 E0\n")
    ends = [((60, 130), (44, 130)), ((10, 96), (10, 80)), ((125, 30), (130, 25)),
            ((125, 125), (130, 130)), ((12, 24), (30, 24))]
    _steps, places = places_of(START + "".join(line(z, *way) for z in LAYERS for way in ends) + END)
    assert places.room < P.PILE and places.pile_in_the_way(places.spots[0])


def test_when_the_pile_is_in_the_way():
    big = [part for z in [0.3, 10, 19.9, 20.1, 30] for part in
           (square(z, x, y, 10) for x in (24, 106) for y in (14, 106))]
    _steps, places = places_of(START + "".join(big) + END)
    assert P.BESIDE < places.room < P.PILE
    said = [(spot.gap, places.pile_in_the_way(spot)) for spot in places.spots]
    assert all(near for gap, near in said if gap < 19)
    assert not any(near for gap, near in said if gap > 20)
    # High up, but the next part starts at the bottom again, at the same corner.
    both = tower([0.3, 30, 40], x=65, y=65) + "".join(big[:8])      # to 10 mm high
    _steps, places = places_of(START + both + END)
    assert all(places.pile_in_the_way(spot) for spot in places.spots if spot.gap >= 30)


# ---- the way back ----------------------------------------------------------------
@pytest.mark.parametrize("change", [
    dict(position=(60, 60, 0.51, 0)), dict(position=(60.01, 60, 0.5, 0)), dict(offset=(0, 0, 0.01)),
    dict(position=(60, 60, 0.5, 0.1)), dict(homed=frozenset("XY")), dict(relative=True),
    dict(relative_e=True), dict(nozzle_target=195.0), dict(bed_target=0.0), dict(too_high=True)])
def test_anything_that_differs_is_noticed(change):
    state = State(position=(60, 60, 0.5, 0), homed=frozenset("XYZ"), nozzle_target=190.0,
                  bed_target=50.0)
    spot = P.Spot(5, 1.0, state, 0, 900, 0, 0.5)
    assert P.is_back(state, spot) and P.is_back(replace(state, position=(60, 60, 0.5004, 0)), spot)
    assert not P.is_back(replace(state, **change), spot)


def test_another_bed_height():
    limits = Limits()
    limits.z_bottom = 131.234
    text = TEXTS["pulls back"].replace("134.1", "131.23")
    steps = printjob._steps(text.splitlines(), "PLA", limits)
    places = P.find(steps, "PLA", limits)
    spot, gate = places.spots[2], Gate(limits)
    gate.choose_material("PLA")
    gate.state = spot.state
    for _part, command in whole(spot, places):
        gate.sending(command)
    assert "G92 Z131.234" in P.come_back(spot, places) and P.is_back(gate.state, spot)


def test_it_cannot_reach_a_printer():
    source = Path(P.__file__).read_text()
    assert re.findall(r"^(?:from|import) .*", source, re.M) == [
        "import math", "from bisect import bisect_left",
        "from dataclasses import dataclass, field, replace", "from typing import NamedTuple",
        "from .gate import FIRMWARE_Z_CAP, Gate, Limits, State"]
