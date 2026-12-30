"""Check a print file before printing. Only reads the file; never talks to the printer.

    result = check_file("cube.gcode", "PLA")
    result.ok          False if anything is refused: do not print it
    result.refusals    problems that must be fixed
    result.warnings    things to think about first
    result.summary     temperatures, size, time and filament

What is allowed, and how hot or far, is decided by gate.py and limits.toml.
"""
import math
import re
from array import array
from dataclasses import dataclass, field, replace

from . import bed_height
from .gate import FIRMWARE_Z_CAP, HOMED_Z, WORD, Gate, Limits, Refused, clean
from .mid_air import MidAir, is_support

CLEAR_OFF = 5.0         # mm the bed must drop before the head moves away at the end
SLOW_Z = 150            # mm per minute: fastest start move that gets past the sticky spot
BIG_Z_MOVE = 1.0        # mm: smaller moves are layer steps, not the start move
SMALL_WIPE = 5.0        # mm of sideways travel a slicer may use to wipe the nozzle
HEIGHT_MATCH = 0.005    # mm
GLASS_FROM = 5.0        # mm from the front, as in the bed of the slicer profile. A test compares them
MOST_SHOWN = 20
FAR_OUT = 3.0           # mm a wall may stick out over nothing. Prints that went well had 1.9 at
                        # most; in the door that was spoiled without supports it was 5.2
GRAMS_PER_CM3 = {"PLA": 1.24, "ABS": 1.04}
TOO_COLD = 10           # C under the most a plastic may be. PLA has its own numbers

TOO_HOT = re.compile(r"(\S+) C is too hot for (.*) C\.")      # as gate.py says it
NOTE = re.compile(r"\s*;\s*([A-Za-z][\w \[\]()]*?)\s*[=:]\s*(.*?)\s*$")
NOT_THE_MODEL = {"custom", "skirt/brim", "skirt", "brim"}
EXTRAS = {*NOT_THE_MODEL, "wipe tower", "prime-tower", "prime tower"}      # and supports
OUTSIDE_BRIMS = {"outer_only", "outer_and_inner"}


@dataclass(frozen=True)
class Finding:
    message: str
    line: int | None = None     # None: about the file as a whole
    command: str = ""

    def __str__(self):
        if self.line is None:
            return self.message
        return f"Line {self.line} ({self.command}): {self.message}"


@dataclass(frozen=True)
class Summary:
    nozzle_temps: tuple = ()            # every temperature set, in C, lowest first
    bed_temps: tuple = ()
    size: tuple | None = None           # X, Y, Z in mm
    size_is_model: bool = False         # False: size may include the brim and start line
    seconds: float | None = None        # printing time, without warming up
    time_is_rough: bool = False         # True: worked out here, not by the slicer
    filament_mm: float = 0.0
    filament_grams: float | None = None

    def lines(self):
        def temps(values):
            if not values:
                return "not heated"
            return f"{values[0]:g} C" if len(values) == 1 else f"{values[0]:g} to {values[-1]:g} C"
        if self.size:
            size = "{:.1f} x {:.1f} x {:.1f} mm (width, depth, height)".format(*self.size)
            if not self.size_is_model:
                size += ", including any brim and start line"
        else:
            size = "unknown"
        if self.seconds is None:
            time = "unknown"
        else:
            hours, minutes = divmod(max(1, round(self.seconds / 60)), 60)
            time = "about " + (f"{hours} h {minutes} min" if hours else f"{minutes} min")
            time += (" or longer (rough: the file does not say)" if self.time_is_rough else "")
            time += ", plus warming up"
        filament = f"{self.filament_mm / 1000:.2f} m"
        if self.filament_grams is not None:
            filament += f" (about {self.filament_grams:.0f} g)"
        return [f"Nozzle: {temps(self.nozzle_temps)}", f"Bed: {temps(self.bed_temps)}",
                f"Size: {size}", f"Time: {time}", f"Filament: {filament}"]


@dataclass(frozen=True, eq=False, repr=False)
class Part:
    """Every line that lays down plastic, in order, for the picture (preview.py)."""
    lines: array            # PER_LINE numbers for each: see _Walk._print
    width: float            # of the bed, mm from 0
    depth: float
    bed: float              # the height of the bed, as the lines count it

    PER_LINE = 8            # number in the file, from x y, to x y, z, wide, 1 if not the model

    def __len__(self):
        return len(self.lines) // self.PER_LINE


@dataclass(frozen=True)
class FileCheck:
    summary: Summary = field(default_factory=Summary)
    refusals: tuple = ()
    warnings: tuple = ()
    hidden_refusals: int = 0    # further refusals left out to keep the list short
    # Only for the picture, so it is no part of the result: None if there is nothing to draw.
    part: Part | None = field(default=None, compare=False, repr=False)

    @property
    def ok(self):
        return not self.refusals

    def text(self):
        out = self.summary.lines()
        if self.refusals:
            out += ["", "Do not print this file. Fix the first problem first: "
                        "it may be causing the others."]
            out += [f"- {r}" for r in self.refusals]
            if self.hidden_refusals:
                out.append(f"- and {self.hidden_refusals} more.")
        if self.warnings:
            out += ["", "Check before printing:"] + [f"- {w}" for w in self.warnings]
        if not self.refusals and not self.warnings:
            out += ["", "No problems found."]
        return "\n".join(out)


def check_file(path, material, limits=None):
    """Check the print file at `path` for a material such as "PLA"."""
    try:
        # Read line by line as Printrun does, so line numbers and contents match.
        with open(path, encoding="utf-8", errors="replace") as file:
            lines = list(file)
    except OSError as error:
        return FileCheck(refusals=(Finding(f"The file could not be opened: {error.strerror}."),))
    if lines and lines[0].startswith("GCDE"):
        return FileCheck(refusals=(Finding(
            "This is a binary G-code file, which this printer cannot use. In PrusaSlicer, turn "
            "off 'Supports binary G-code' in the printer settings and export again."),))
    return check_lines(lines, material, limits)


def check_lines(lines, material, limits=None):
    """The same check on lines already read."""
    lines = list(lines)
    limits = limits or Limits()
    walk = _Walk(limits)
    for number, line in enumerate(lines, 1):
        walk.read(number, line)
    walk.finish()

    refusals, hidden = _gate_refusals(lines, material, limits)
    refusals = _or_choose_another(walk, refusals, material, limits)
    refusals = _other_plastic(walk, material, limits) + refusals + walk.refusals
    return FileCheck(walk.summary(material), tuple(refusals), tuple(walk.warnings), hidden,
                     walk.part())


def _other_plastic(walk, material, limits):
    """The file is for another plastic than the one chosen: say which of the two to change.

    A slicer may name the plastic in the file. If it names none that the app knows, the heat has
    to do: too hot is refused by the gate, and too cold for anything but PLA is refused here.
    """
    chosen = limits.materials.get(material)
    other = _named(walk, limits)
    if chosen is None or not chosen.unlocked:
        return []                       # refused already
    if other is not None and other is not chosen:
        change = f"If {other.name} is loaded, choose {other.name} on the Filament page. " \
            if other.unlocked else ""
        return [Finding(f"This file was sliced for {other.name}, but {chosen.name} is chosen. {change}"
                        f"If {chosen.name} is loaded, slice the file again for {chosen.name}.")]
    hottest, coldest = max(walk.temps["nozzle"], default=0), chosen.nozzle - TOO_COLD
    if chosen.name != "PLA" and 0 < hottest < coldest:
        return [Finding(f"This file heats the nozzle to {hottest:g} °C, which is too cold for "
                        f"{chosen.name}: it needs at least {coldest:g} °C. If PLA is loaded, choose PLA on "
                        f"the Filament page. If {chosen.name} is loaded, slice the file again for "
                        f"{chosen.name}.")]
    return []


def _or_choose_another(walk, refusals, material, limits):
    """Too hot for the plastic chosen, and the file does not say which it is for: it may be for a
    hotter one. Only the words of the gate's first such refusal change: it stays refused."""
    chosen = limits.materials.get(material)
    hotter = [each for each in limits.materials.values()
              if chosen and each.unlocked and each.nozzle > chosen.nozzle]
    if not hotter or _named(walk, limits):
        return refusals
    hottest = max(walk.temps["nozzle"], default=0)
    out, advice = [], " ".join(
        [f"If {each.name} is loaded, choose {each.name} on the Filament page." for each in hotter
         if each.nozzle - TOO_COLD <= hottest <= each.nozzle     # else that one refuses it too
         and max(walk.temps["bed"], default=0) <= each.bed]
        + [f"If {material} is loaded, slice the file again for {material}."])
    for each in refusals:
        if found := TOO_HOT.fullmatch(each.message):
            words = f"{found[1]} °C is too hot for {found[2]} °C."
            each = replace(each, message=f"{words} {advice}".strip())
            advice = ""
        out.append(each)
    return out


def _named(walk, limits):
    """The plastic that the slicer wrote in the file, if the app knows it."""
    named = walk.notes.get("filament_type", "").split(";")[0].strip().strip('"').upper()
    return next((each for name, each in limits.materials.items() if name.upper() == named), None)


def _gate_refusals(lines, material, limits):
    gate = Gate(limits)
    try:
        gate.choose_material(material)
    except Refused as reason:
        return [Finding(str(reason))], 0
    # One mistake can trip the gate on every later line, so say each thing once.
    found = {}
    for number, command, reason in gate.check_lines(lines, most=len(lines) + 1):
        found.setdefault(reason, Finding(reason, number, command))
    found = list(found.values())
    return found[:MOST_SHOWN], max(0, len(found) - MOST_SHOWN)


class _Walk:
    """Follows the file from start to finish, measuring and looking for old settings.

    Unlike the gate it carries on past bad lines, so a refused file can still be
    described. It must never be used to decide that a command is safe.
    """

    def __init__(self, limits):
        self.z_bottom, self.measured = limits.z_bottom, limits.measured
        self.bed_size = limits.x_max, limits.y_max
        self.lines = array("f")                 # for the picture: see Part
        self.refusals, self.warnings = [], []
        self.notes = {}                         # slicer settings found in comments
        self.kind, self.kinds = None, set()     # ";TYPE:" markers: what is being printed
        self.width = 0.0                        # ";WIDTH:" markers: how wide the line is
        self.thick = 0.0                        # ";HEIGHT:" markers: how thick it is
        self.mid_air = MidAir()
        self.number, self.command = None, ""
        # As in the gate: true place = position + offset.
        self.position, self.offset = dict.fromkeys("XYZE", 0.0), dict.fromkeys("XYZE", 0.0)
        self.z_homed = self.relative = self.relative_e = False
        self.speed = None
        self.temps = {"nozzle": set(), "bed": set()}
        self.seconds = self.fed = self.most_fed = 0.0
        self.everything, self.model = _Box(), _Box()
        self.printing = False
        self.z_set_at = None        # (line, command, value) that last set the bed height
        self.count = None           # the offset of Z at the first plastic
        self.height_warned = self.start_warned = self.hidden_warned = self.count_warned = False
        self.end_warning = None     # problem with the moves since the last printing move
        self.cleared = False
        self.wiped = 0.0
        self.first_layer = None     # its height
        self.front = None           # the line nearest to the front on it: (Y, line, command)

    def read(self, number, line):
        self._note(line)
        command = clean(line)
        if command is None:
            return
        self.number, self.command = number, command
        name, *words = command.split(" ")
        values = {}
        for word in words:
            found = WORD.fullmatch(word)
            if found:
                values[found[1]] = float(found[2]) if found[2] else None
        if name in ("G0", "G1"):
            self._move({k: v for k, v in values.items() if v is not None})
        elif name == "G28":
            self._home([a for a in "XYZ" if a in values] or list("XYZ"))
        elif name == "G92":
            self._renumber(values)
        elif name in ("G90", "G91"):
            self.relative = name == "G91"
        elif name in ("M82", "M83"):
            self.relative_e = name == "M83"
        elif name == "G4":
            self.seconds += (values.get("S") or 0) + (values.get("P") or 0) / 1000
        elif name in ("M104", "M109", "M140", "M190") and values.get("S"):
            self.temps["nozzle" if name in ("M104", "M109") else "bed"].add(values["S"])

    def finish(self):
        if not self.printing:
            self.refusals.append(Finding("There is nothing to print in this file. "
                                         "Choose a .gcode file exported from the slicer."))
            return
        if self.end_warning is None and not self.cleared:
            self._end_problem("The file ends without lowering the bed")
        if self.end_warning:
            self.warnings.append(self.end_warning)
        self._check_glass()
        self._check_brim()
        self._check_supports()

    def summary(self, material):
        box = self.model if self.model.used else self.everything
        seconds, rough = _slicer_seconds(self.notes), False
        if seconds is None and self.printing:
            seconds, rough = self.seconds, True
        grams = None
        if material in GRAMS_PER_CM3:
            across = _number(self.notes.get("filament_diameter")) or 1.75
            grams = math.pi * (across / 2) ** 2 * self.most_fed / 1000 * GRAMS_PER_CM3[material]
        return Summary(tuple(sorted(self.temps["nozzle"])), tuple(sorted(self.temps["bed"])),
                       box.size() if box.used else None, self.model.used,
                       seconds, rough, self.most_fed, grams)

    def part(self):
        return Part(self.lines, *self.bed_size, self.mid_air.bed) if self.lines else None

    # ---- inside ----------------------------------------------------------
    def _warn(self, message, at=None):
        number, command = at or (self.number, self.command)
        self.warnings.append(Finding(message, number, command))

    def _note(self, line):
        found = NOTE.match(line)
        if not found:
            return
        key, value = found[1].lower(), found[2]
        if key == "type":
            self.kind = value.lower()
        elif key == "width":
            self.width = _number(value) or 0.0
        elif key == "height":
            self.thick = _number(value) or 0.0
        else:
            self.notes[key] = value

    def _true(self, axis):
        return self.position[axis] + self.offset[axis]

    def _home(self, axes):
        if "X" in axes or "Y" in axes:
            self._leaving_part()
        for axis in axes:
            self.position[axis] = HOMED_Z if axis == "Z" else 0.0
            self.offset[axis] = self.z_bottom - HOMED_Z if axis == "Z" else 0.0
        if "Z" in axes:
            self.z_homed = self.cleared = True
            self.z_set_at = self.number, self.command, None

    def _renumber(self, values):
        for axis, value in values.items():
            if axis in self.position and value is not None:
                self.offset[axis] += self.position[axis] - value
                self.position[axis] = value
                if axis == "Z":
                    self.z_set_at = self.number, self.command, value
                    self.height_warned = False

    def _move(self, values):
        self.speed = values.get("F", self.speed)
        before = {axis: self._true(axis) for axis in "XYZ"}
        fed = 0.0
        for axis in "XYZE":
            if axis not in values:
                continue
            relative = self.relative or (axis == "E" and self.relative_e)
            target = values[axis] + (self.position[axis] if relative else 0.0)
            if axis == "E":
                fed = target - self.position["E"]
            self.position[axis] = target
        # The printer silently stops at its top count and at the bottom switch.
        highest = min(FIRMWARE_Z_CAP, self.z_bottom - self.offset["Z"])
        self.position["Z"] = min(self.position["Z"], highest)

        dx, dy, dz = (self._true(axis) - before[axis] for axis in "XYZ")
        sideways = math.hypot(dx, dy)
        self.fed += fed
        self.most_fed = max(self.most_fed, self.fed)
        if self.speed and self.speed > 0:
            self.seconds += (math.hypot(sideways, dz) or abs(fed)) * 60 / self.speed

        if not self.printing and "Z" in values and dz < -BIG_Z_MOVE:
            self._check_start_speed()
        if not self.printing and "Z" not in values and dz < -HEIGHT_MATCH:
            self._check_hidden_move(-dz)
        if sideways and fed > 0:
            self._print(before)
        elif self.printing:
            if self._true("Z") >= self.everything.high[2] + CLEAR_OFF - 0.01:
                self.cleared = True
            if sideways and fed >= 0:       # a wipe pulls filament back as it moves
                self.wiped += sideways
                if self.wiped > SMALL_WIPE:
                    self._leaving_part()

    def _print(self, before):
        self.printing = True
        self.end_warning, self.cleared, self.wiped = None, False, 0.0
        self.kinds.add(self.kind)
        boxes = [self.everything]
        if self.kind is not None and self.kind not in NOT_THE_MODEL:
            boxes.append(self.model)
        z = self._true("Z")
        for box in boxes:
            box.add(before["X"], before["Y"], z, self.width / 2)
            box.add(self._true("X"), self._true("Y"), z, self.width / 2)
        self.lines.extend((self.number, before["X"], before["Y"], self._true("X"), self._true("Y"),
                           z, self.width, self.kind in EXTRAS or is_support(self.kind)))
        if self.kind != "custom":               # the start line
            self.mid_air.line((before["X"], before["Y"]), (self._true("X"), self._true("Y")),
                              z, self.thick, self.kind)
            if self.kind is not None:           # else this may be the start line too
                self._look_at_front(min(before["Y"], self._true("Y")), z)
        self._check_height()

    def _look_at_front(self, y, z):
        if self.first_layer is None:
            self.first_layer = z
        if z <= self.first_layer + HEIGHT_MATCH and (self.front is None or y < self.front[0]):
            self.front = y, self.number, self.command

    def _check_height(self):
        off = self.offset["Z"]
        if self.count is None:
            self.count = off
        elif not self.measured and self.z_homed and self.z_set_at[2] is not None:
            return self._check_count(off)
        if self.height_warned or not self.z_homed or abs(off) <= HEIGHT_MATCH:
            return
        self.height_warned = True
        number, command, value = self.z_set_at
        if not self.measured:
            self._warn_unmeasured(off, value, (number, command))
        elif value is None:
            self._warn(f"The file does not set the measured bed height ({self.z_bottom:g} mm) after "
                       f"homing, so the nozzle would be {abs(off):.2f} mm too far from the bed. "
                       "Slice it again with the current printer profile.", (number, command))
        else:
            side = "far from" if off > 0 else "close to"
            self._warn(f"The bed height in this file is out of date: it says {value:g} mm here, but the "
                       f"latest measurement makes it {value + off:g} mm. The nozzle would be "
                       f"{abs(off):.2f} mm too {side} the bed. Slice it again with the current "
                       "printer profile.", (number, command))

    def _check_count(self, off):
        """Strange whatever the height of the bed is, so this needs no measurement."""
        if self.count_warned or abs(off - self.count) <= HEIGHT_MATCH:
            return
        self.count_warned = True
        self._warn("This file changes its height count in the middle of the print, so the nozzle "
                   "could end up too close to the bed or too far from it. Slice it again with the "
                   "current printer profile.", self.z_set_at[:2])

    def _warn_unmeasured(self, off, value, where):
        """There is only a guess to go by, so say nothing if the file's height is possible too."""
        if value is None:
            self._warn(f"The file does not set the bed height after homing, so the nozzle would be "
                       f"about {abs(off):.0f} mm too far from the bed. Slice it again with the "
                       "current printer profile.", where)
            return
        try:
            bed_height.check(self.z_bottom - off, self.z_bottom)
        except bed_height.HeightProblem:
            side = "far from" if off > 0 else "close to"
            self._warn(f"The bed height in this file ({value:g} mm) cannot be right for a Vector 3: "
                       f"the nozzle would be about {abs(off):.0f} mm too {side} the bed. Slice it "
                       "again with the current printer profile.", where)

    def _check_start_speed(self):
        if self.start_warned or (self.speed is not None and self.speed <= SLOW_Z):
            return
        self.start_warned = True
        speed = "has no speed set" if self.speed is None else f"is too fast (F{self.speed:g})"
        self._warn(f"The move that brings the bed up to the nozzle {speed}. The bed can stick "
                   f"on the way and end up at the wrong height. It should be F{SLOW_Z}: slice it "
                   "again with the current printer profile.")

    def _check_hidden_move(self, rise):
        """The height was set above the printer's top count, so it corrects it on this move."""
        if self.hidden_warned or (self.speed is not None and self.speed <= SLOW_Z):
            return
        self.hidden_warned = True
        speed = "with no speed set" if self.speed is None else f"too fast (F{self.speed:g})"
        self._warn(f"This move would also bring the bed up {rise:.1f} mm, {speed}, because the printer "
                   f"cannot count above {FIRMWARE_Z_CAP:g} mm. The bed should only come up at "
                   f"F{SLOW_Z}. Slice it again with the current printer profile.")

    def _leaving_part(self):
        if self.printing and not self.cleared and self.end_warning is None:
            self._end_problem("The head moves away at the end before the bed is lowered")

    def _end_problem(self, what):
        self.end_warning = Finding(f"{what} {CLEAR_OFF:g} mm, so the nozzle could drag across the "
                                   "finished print. Slice it again with the current printer profile.",
                                   self.number, self.command)

    def _check_glass(self):
        """Only the first layer: higher up a part may well lean over the front."""
        if self.front and self.front[0] < GLASS_FROM - 0.01:
            self._warn(f"This file prints on the first {GLASS_FROM:g} mm at the front of the bed, where there is "
                       "no glass to stick to. In the slicer, move the part further back, until "
                       "everything around it is on the glass too, and slice again.", self.front[1:])

    def _check_brim(self):
        width, kind = _number(self.notes.get("brim_width")), self.notes.get("brim_type")
        advice = "A 5 mm brim (a thin flat border) helps the print stick to the bed."
        marked = self.kinds & {"skirt/brim", "brim"}
        if "brim" in self.kinds or (marked and width and (kind is None or kind in OUTSIDE_BRIMS)):
            return
        unmarked = self.kinds == {None}
        if unmarked and width and (kind is None or kind in OUTSIDE_BRIMS):
            return
        if (width is None and (marked or unmarked or "skirt" in self.kinds)) or kind == "auto_brim":
            message = f"Could not tell whether this file has a brim. {advice} Check in the slicer."
        else:
            message = f"This file has no brim around the part. {advice} Turn it on in the slicer and slice again."
        self.warnings.append(Finding(message))

    def _check_supports(self):
        has_some = any(is_support(kind) for kind in self.kinds)
        turned_on = self.notes.get("support_material") == "1"
        by_hand_only = turned_on and self.notes.get("support_material_auto") == "0"
        # Here PrusaSlicer looked for places that need supports, and made none.
        already_everywhere = (turned_on and self.notes.get("support_material_auto") == "1"
                              and self.notes.get("support_material_buildplate_only") != "1")
        if by_hand_only and not has_some:
            self.warnings.append(Finding(
                'This file has no supports. If any of the part hangs out over nothing, set Supports '
                'to "Everywhere" in PrusaSlicer, then slice again. "For support enforcers only" '
                'makes them just where you have painted them on the part.'))
        hanging = [piece for piece in self.mid_air.finish() if piece.reach >= FAR_OUT]
        if hanging:
            if has_some:
                advice = "Look at that height in PrusaSlicer's preview: it may need more supports."
            elif by_hand_only:
                advice = "Supports would hold it."
            elif already_everywhere:
                advice = ("Supports are on, but there are none under it. Look at that height in "
                          "PrusaSlicer's preview. You may need to turn the part over, or paint "
                          "supports on there.")
            else:
                advice = 'In PrusaSlicer, set Supports to "Everywhere", then slice again.'
            self.warnings.append(Finding(
                f"Part of this print starts in mid-air, about {hanging[0].up:.1f} mm up, "
                f"with nothing under it to hold it up. It may droop or come loose. {advice}"))


class _Box:
    """The space taken up by what is printed."""

    def __init__(self):
        self.low, self.high, self.used = [math.inf] * 3, [-math.inf] * 3, False

    def add(self, x, y, z, edge):
        self.used = True
        self.low = [min(a, b) for a, b in zip(self.low, (x - edge, y - edge, 0.0))]
        self.high = [max(a, b) for a, b in zip(self.high, (x + edge, y + edge, z))]

    def size(self):
        return tuple(high - low for low, high in zip(self.low, self.high))


def _number(text):
    found = re.match(r"\d+\.?\d*|\.\d+", text or "")
    return float(found[0]) if found else None


def _slicer_seconds(notes):
    """Printing time as written by PrusaSlicer ("1h 2m 3s") or Cura (seconds)."""
    text = notes.get("estimated printing time (normal mode)") or notes.get("estimated printing time")
    parts = re.findall(r"(\d+)\s*([dhms])", text or "")
    if parts:
        return float(sum(int(n) * {"d": 86400, "h": 3600, "m": 60, "s": 1}[unit] for n, unit in parts))
    return _number(notes.get("time"))
