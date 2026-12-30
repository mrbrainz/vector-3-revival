"""The safety gate: decides whether a command may go to the printer.

Every command passes through here just before it is sent, wherever it came
from. Anything not clearly allowed is refused. The numbers are in limits.toml.

The gate also keeps track of where the nozzle and bed are, using only what has
been sent, so it can refuse moves that would push the bed into the nozzle.
"""
import re
import tomllib
from contextlib import contextmanager
from dataclasses import dataclass, replace
from pathlib import Path

from . import bed_height

LIMITS_FILE = Path(__file__).with_name("limits.toml")
# A slip of the keyboard in limits.toml must not get past these (from the manual).
MOST_NOZZLE, MOST_BED = 260, 100
HOMED_Z = 120.0         # what the firmware calls the bottom after G28
FIRMWARE_Z_CAP = 130.0  # published firmware: every move is capped at this Z

WORD = re.compile(r"([A-Z])([-+]?(?:\d+\.?\d*|\.\d+))?")
# Which letters each command may carry. Commands not listed are refused.
ALLOWED = {
    "G0": "XYZEF", "G1": "XYZEF", "G4": "PS", "G21": "", "G28": "XYZ",
    "G90": "", "G91": "", "G92": "XYZE",
    "M82": "", "M83": "", "M84": "S", "M104": "S", "M105": "", "M106": "SP",
    "M107": "", "M109": "S", "M110": "N", "M114": "", "M115": "", "M119": "",
    "M140": "S", "M190": "S",
}
WHY_NOT = {
    "G20": "Inches are not supported.",
    "M500": "It changes the printer's saved settings.",
    "M501": "It changes the printer's settings.",
    "M502": "It changes the printer's settings.",
    "M92": "It changes how far the motors move.",
    "M303": "It heats the nozzle by itself to tune it.",
}


# All that may still be sent after Stop, until the person says to carry on.
# These are also all that a printer gets which the app does not know. M115 only asks
# what it is.
AFTER_STOP = {"M104 S0", "M140 S0", "M84", "M105", "M107", "M110 N-1", "M115"}

# All that may be sent while a jam is being cleared: see _only_for_a_jam(). No M109: the printer
# listens to nothing while it waits for that.
FOR_A_JAM = {"G1", "G4", "G92", "M84", "M104", "M105", "M107", "M110", "M114", "M115", "M119", "M140"}

# What the Vector 3 answers to M115: every reply logged from one printer, and the
# V1_00 and V1_00a entries in the published guide. The limits and the moves are only
# known to be right for this. The newer V1_01 firmware was never tried.
KNOWN_FIRMWARE = [{"FIRMWARE_NAME": "rp3d.com", "PROTOCOL_VERSION": "1.0",
                   "MACHINE_TYPE": "rp3d", "EXTRUDER_COUNT": "1"}]
ABOUT = re.compile(r"([A-Z_]+):(.*?)(?=\s+[A-Z_]+:|\s*$)")
HEIGHT = re.compile(r"PrinterHeight:\s*(\d+(?:\.\d+)?)")     # the last line as it starts up

NOT_CHECKED = ("The app does not know yet what kind of printer this is. Until it does, it will "
               "not heat or move anything.")
NOT_KNOWN = ("This does not answer like a Vector 3 that the app knows{}, so the app will not heat "
             "or move anything. If it is the wrong device, press Disconnect and choose another. "
             "If it is your Vector 3, press Disconnect and connect again.")
OTHER_HEIGHT = ("This Vector 3 is set up for a height of {:g} mm, and the app only knows "
                "{:g} mm. It could push the bed into the nozzle, so it will not heat or move "
                "anything.")


NOT_MEASURED = ("The bed height has not been measured on this printer yet, so the bed could be much "
                "closer to the nozzle than the app thinks. Until then it stays at least {:g} mm away, "
                "by the app's guess. Do the paper test first.")


class Refused(Exception):
    """The gate will not let this command through."""


@dataclass(frozen=True)
class Material:
    name: str
    nozzle: float
    bed: float
    unlocked: bool


class Limits:
    def __init__(self, path=None):
        data = tomllib.loads(Path(path or LIMITS_FILE).read_text(encoding="utf-8"))
        self.materials = {name: Material(name, **values)
                          for name, values in data["materials"].items()}
        for m in self.materials.values():
            if not (0 < m.nozzle <= MOST_NOZZLE and 0 < m.bed <= MOST_BED):
                raise ValueError(f"{m.name} limits in {path} are beyond what the printer's "
                                 f"manual allows ({MOST_NOZZLE}/{MOST_BED} C).")
        self.cutoff = data["cutoff"]
        self.watchdog = data["watchdog"]
        self.after_off = data["after_off"]
        self.hot = data.get("hot")      # rules for a nozzle set hotter than PLA ever is, or None
        self.jam = data.get("jam")      # rules for clearing a jam, or None: then it cannot be done
        if self.jam and not 0 < self.jam["nozzle"] <= MOST_NOZZLE:
            raise ValueError(f"The jam limit in {path or LIMITS_FILE} is beyond what the printer's "
                             f"manual allows ({MOST_NOZZLE} C).")
        self.min_nozzle_target = data["feeding"]["min_nozzle_target"]
        self.max_feed = data["feeding"]["max_per_command"]
        self.x_max = data["space"]["x_max"]
        self.y_max = data["space"]["y_max"]
        self.usual_z_bottom = self.z_bottom = data["space"]["z_bottom"]
        self.printer = ""               # whose height z_bottom is: see bed_height.use()
        self.measured = False           # z_bottom was measured on that printer
        if path is None:                # the printer's own limits: use the paper test's result
            bed_height.use(self)
        self.z_floor = data["space"]["z_floor"]
        self.z_unmeasured = data["space"]["z_unmeasured"]
        if not self.z_unmeasured >= 2 * bed_height.MOST_BELOW:
            raise ValueError(f"z_unmeasured in {path or LIMITS_FILE} is too small to be safe.")


@dataclass(frozen=True)
class State:
    """What the printer should believe, going by the commands sent so far."""
    position: tuple = (0.0, 0.0, 0.0, 0.0)      # X Y Z E, as the firmware counts
    offset: tuple = (0.0, 0.0, 0.0)             # true place = position + offset
    homed: frozenset = frozenset()
    relative: bool = False
    relative_e: bool = False
    nozzle_target: float = 0.0
    bed_target: float = 0.0
    too_high: bool = False      # the last height asked for was beyond reach
    fan: bool = True            # the part fan: the board turns it on by itself when it starts

    @property
    def heating(self):
        return self.nozzle_target > 0 or self.bed_target > 0


def clean(line):
    """Strip comments and extra spaces from a print-file line. None if nothing is left."""
    line = re.sub(r"\([^)]*\)", " ", line.partition(";")[0])
    return " ".join(line.split()) or None


class Gate:
    def __init__(self, limits=None):
        self.limits = limits or Limits()
        self.material = None
        self.state = State()
        self.stopped = False        # set by Stop; survives a restart of the board
        self.trial = None           # lower limits during the Stop test, by "nozzle" and "bed"
        self.jam = False            # a jam is being cleared: Supervisor.begin_jam()
        # Why the printer may not heat or move, "" once it is known to be a Vector 3.
        # link.py fills it in before it opens a port. A gate that only checks a print
        # file has no printer to know.
        self.unknown = ""
        # A bed is really going to move. Its height may only be a guess: see _closest().
        self.moves_a_bed = False
        self._close_up = None       # how close it may come all the same: see close_up()

    def distrust(self):
        """A port is about to be opened: anything could be at the other end."""
        self.unknown = NOT_CHECKED
        self.moves_a_bed = True

    @contextmanager
    def close_up(self, lowest):
        """Let the bed up to this gap although its height is not measured. Only for a small
        step that a person has just said there is room for, and for practice prints."""
        self._close_up = lowest
        try:
            yield
        finally:
            self._close_up = None

    def meet(self, height, reply):
        """Decide whether this is a known Vector 3.

        `height` is the last line it said as it started up and `reply` the lines of
        its answer to M115. Anything missing or odd means it is not.
        """
        about = [dict(ABOUT.findall(line)) for line in reply if "FIRMWARE_NAME:" in line]
        size = HEIGHT.fullmatch(height)
        if len(about) != 1 or not size or not any(
                known.items() <= about[0].items() for known in KNOWN_FIRMWARE):
            name = about[0].get("FIRMWARE_NAME", "")[:40] if about else ""
            self.unknown = NOT_KNOWN.format(f' (it calls itself "{name}")' if name else "")
        elif float(size[1]) != HOMED_Z:
            # It counts from this number after homing, and so does everything here.
            self.unknown = OTHER_HEIGHT.format(float(size[1]), HOMED_Z)
        else:
            self.unknown = ""

    def choose_material(self, name):
        material = self.limits.materials.get(name)
        if material is None:
            raise Refused(f"Unknown material: {name}")
        if not material.unlocked:
            raise Refused(f"{name} is locked: this app has not been tested that hot.")
        if self.state.nozzle_target > material.nozzle or self.state.bed_target > material.bed:
            raise Refused(f"Turn the heat down before switching to {name}.")
        self.material = material

    def reset(self):
        """The board restarted: heaters off, position unknown."""
        self.state = State()
        self.jam = False

    def forget_position(self):
        """Something went wrong mid-move. Homing is needed before moving again."""
        self.state = replace(self.state, homed=frozenset())

    def check(self, command):
        """Raise Refused if the command is not safe. Changes nothing."""
        self._next(command)

    def sending(self, command):
        """Check the command and, as it is about to be sent, keep track of it."""
        was_hot = self.state.nozzle_target > 0
        self.state = self._next(command)
        if was_hot and self.state.nozzle_target <= 0:
            self.jam = False            # good for one heating, however it ends

    def check_lines(self, lines, most=20):
        """Check a whole print file from a freshly started printer.

        Returns [(line number, text, reason)] for the first `most` problems.
        """
        trial = Gate(self.limits)
        trial.material = self.material
        problems = []
        for number, line in enumerate(lines, 1):
            command = clean(line)
            if command is None:
                continue
            try:
                trial.sending(command)
            except Refused as reason:
                problems.append((number, command, str(reason)))
                if len(problems) >= most:
                    break
        return problems

    # ---- inside ----------------------------------------------------------
    def _next(self, command):
        if self.stopped and command not in AFTER_STOP:
            raise Refused("Stopped. Nothing more is sent until you choose to carry on.")
        if self.unknown and command not in AFTER_STOP:
            raise Refused(self.unknown)
        name, values = self._parse(command)
        s = self.state
        if self.jam:
            self._only_for_a_jam(name, values)
        if name in ("G0", "G1"):
            return self._move(values)
        if name in ("M104", "M109", "M140", "M190"):
            return self._heat(name, values)
        if name == "G28":
            return self._home(values)
        if name == "G92":
            return self._renumber(values)
        if name in ("G90", "G91"):
            return replace(s, relative=name == "G91")
        if name in ("M82", "M83"):
            return replace(s, relative_e=name == "M83")
        if name == "M84" and "S" not in values:
            # Nothing holds the head or bed still any more.
            return replace(s, homed=frozenset())
        if name == "G4" and (values.get("S") or 0) + (values.get("P") or 0) / 1000 > 60:
            raise Refused("Pauses over a minute are refused: Stop could not cut in.")
        if name in ("M106", "M107"):
            speed = values.get("S", 255) if name == "M106" else 0
            if not 0 <= speed <= 255:
                raise Refused("Fan speed must be between 0 and 255.")
            return replace(s, fan=speed > 0)
        if name == "M110" and values.get("N") != -1:
            raise Refused("Only Printrun's own line-number reset is allowed.")
        return s

    @staticmethod
    def _only_for_a_jam(name, values):
        """While a jam is being cleared only the nozzle heats and only the filament moves."""
        if (name not in FOR_A_JAM or name in ("G1", "G92") and not values.keys() <= {"E", "F"}
                or name == "M140" and values.get("S") != 0):
            raise Refused("While a jam is being cleared, the app only heats the nozzle and moves "
                          "the filament.")

    @staticmethod
    def _parse(command):
        words = command.split(" ")
        name = words[0]
        if name not in ALLOWED:
            raise Refused(f"{name or 'An empty command'} is not allowed. {WHY_NOT.get(name, '')}".strip())
        values = {}
        for word in words[1:]:
            if bed_height.UNFILLED in word:
                raise Refused(bed_height.UNFINISHED)
            found = WORD.fullmatch(word)
            if not found or found[1] not in ALLOWED[name]:
                raise Refused(f"Did not understand {word!r} in {command!r}.")
            if found[1] in values:
                raise Refused(f"{found[1]} appears twice in {command!r}.")
            if found[2] is None and name != "G28":
                raise Refused(f"{found[1]} has no number in {command!r}.")
            values[found[1]] = float(found[2]) if found[2] else None
        return name, values

    def _heat(self, name, values):
        target = values.get("S")
        if target is None:
            raise Refused(f"{name} needs a temperature.")
        part = "nozzle" if name in ("M104", "M109") else "bed"
        if target < 0:
            raise Refused("A temperature cannot be below zero.")
        if target > 0:
            if self.material is None:
                raise Refused("Choose a material before heating.")
            most = getattr(self.material, part)
            if self.jam:                # only ever the nozzle: see _only_for_a_jam()
                most = self.limits.jam["nozzle"]
                if target > most:
                    raise Refused(f"{target:g} C is too hot: to clear a jam, the nozzle limit is "
                                  f"{most:g} C.")
                if self.state.fan:
                    raise Refused("Turn the part fan off before heating to clear a jam.")
            if target > most:
                raise Refused(f"{target:g} C is too hot for {self.material.name}: "
                              f"the {part} limit is {most:g} C.")
            if self.trial is not None and target > self.trial[part]:
                raise Refused(f"The Stop test may not heat the {part} to more than "
                              f"{self.trial[part]:g} C.")
        return replace(self.state, **{f"{part}_target": target})

    def _home(self, values):
        s = self.state
        position, offset = list(s.position), list(s.offset)
        axes = [a for a in "XYZ" if a in values] or list("XYZ")
        for axis in axes:
            at = "XYZ".index(axis)
            position[at] = HOMED_Z if axis == "Z" else 0.0
            offset[at] = self.limits.z_bottom - HOMED_Z if axis == "Z" else 0.0
        return replace(s, position=tuple(position), offset=tuple(offset),
                       homed=s.homed | frozenset(axes),
                       too_high=s.too_high and "Z" not in axes)

    def _renumber(self, values):
        """G92 moves nothing: it only changes how the firmware counts."""
        s = self.state
        position, offset = list(s.position), list(s.offset)
        for axis, value in values.items():
            at = "XYZE".index(axis)
            if at < 3:
                offset[at] += position[at] - value
            position[at] = value
        return replace(s, position=tuple(position), offset=tuple(offset))

    def _closest(self):
        """The smallest gap the bed may be raised to, as far as the height is known."""
        lim = self.limits
        if lim.measured or not self.moves_a_bed:
            return lim.z_floor
        if self._close_up is not None:
            return max(lim.z_floor, self._close_up - 0.01)      # moves are rounded to 0.01
        return lim.z_unmeasured

    def _move(self, values):
        s, lim = self.state, self.limits
        if values.get("F") is not None and values["F"] <= 0:
            raise Refused("Speed must be above zero.")
        target = list(s.position)
        for at, axis in enumerate("XYZE"):
            if axis in values:
                relative = s.relative or (axis == "E" and s.relative_e)
                target[at] = values[axis] + (s.position[at] if relative else 0.0)
        fed = target[3] - s.position[3]
        # Start and end moves may ask for more height than there is: the bed just
        # stops early. Printing there would put every further layer at one height.
        reach = FIRMWARE_Z_CAP
        if "Z" in s.homed:
            reach = min(reach, lim.z_bottom - s.offset[2])
        beyond = target[2] > reach + 0.001
        too_high = beyond if "Z" in values else s.too_high
        if fed > 0 and (beyond or too_high) and target[:2] != list(s.position[:2]):
            raise Refused("The print is too tall: the bed cannot go down this far.")
        # The firmware caps Z on EVERY move. If the height was renumbered above
        # the cap, even a sideways move raises the bed, so cap before checking.
        target[2] = min(target[2], FIRMWARE_Z_CAP)

        for at, axis, most in ((0, "X", lim.x_max), (1, "Y", lim.y_max)):
            if target[at] == s.position[at]:
                continue
            if axis not in s.homed:
                raise Refused(f"Home the printer before moving {axis}.")
            if not -0.01 <= target[at] + s.offset[at] <= most + 0.01:
                raise Refused(f"{axis} would go off the bed ({target[at] + s.offset[at]:g} mm; "
                              f"the bed is 0 to {most:g}).")
        if target[2] < s.position[2]:
            if "Z" not in s.homed:
                raise Refused("Home the printer before raising the bed.")
            gap = target[2] + s.offset[2]
            if gap < lim.z_floor - 0.001:
                raise Refused(f"That would push the bed {lim.z_floor - gap:.2f} mm "
                              "into the nozzle.")
            if gap < self._closest() - 0.001:
                raise Refused(NOT_MEASURED.format(lim.z_unmeasured))
        if fed > 0 and s.nozzle_target < lim.min_nozzle_target:
            raise Refused(f"The nozzle must be set to at least {lim.min_nozzle_target:g} C "
                          "before feeding filament.")
        if abs(fed) > lim.max_feed:
            raise Refused(f"{abs(fed):g} mm of filament in one go is too much "
                          f"(limit {lim.max_feed:g}).")

        # The bottom switch ends a downward move early.
        if "Z" in s.homed:
            target[2] = min(target[2], lim.z_bottom - s.offset[2])
        return replace(s, position=tuple(target), too_high=too_high)
