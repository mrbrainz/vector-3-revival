"""Puts the app's settings straight into PrusaSlicer, with no importing.

    from . import slicer_presets as presets
    # The finished one, which holds the person's own bed height. None if it is not there.
    profile = bed_height.PROFILE.read_text(encoding="utf-8")
    presets.status(folder, profile)         # MISSING, OUT_OF_DATE, CHANGED or UP_TO_DATE
    backup = presets.write(folder, profile)             # None if nothing had to be kept
    names = presets.old_copies(folder)                  # show these, and ask first
    backup = presets.move_old(folder, names)
    presets.put_back(folder, backup)

- `folder` is PrusaSlicer's settings folder. It is always given, never guessed here, so that no
  test can reach a person's own. PrusaSlicer shows it under Help, Show Configuration Folder.
- Without a measured bed height there is no preset: status() and write() then raise, with words
  that send the person to the paper test. No height is ever filled in here. After a new paper
  test the presets are OUT_OF_DATE.
- CHANGED: the person has saved their own settings under one of our names. write() keeps theirs
  in the backup, but ask before calling it. The other three states need no question.
- A preset of the person's own can have our name in other letters, such as "vector 3". The Mac
  takes the two for the same file. Everything here then says that the name is in the way, and
  leaves theirs alone.
- All of them raise SlicerProblem, with words fit to show. All but status() and old_copies() do
  so if PrusaSlicer is open, as it could write its own copy over ours when it closes.
- PrusaSlicer sees the presets the next time it is opened. The person then chooses the printer
  "Vector 3" there, once: which one is chosen is PrusaSlicer's own setting, and left alone.

Three files are written: printer/Vector 3.ini, print/Vector 3.ini and filament/Vector 3 PLA.ini.
Each is written whole or not at all. Nothing is deleted: what has to make way goes to a folder of
its own in "Vector 3 backup", beside them, and only our own untouched presets are replaced
without one. Nothing else in the folder is ever changed.
"""
import datetime as dt
import hashlib
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from .bed_height import G92, MEASURE_FIRST, UNFILLED, HeightProblem, check
from .chosen import write as _write
from .gate import LIMITS_FILE, Limits

MISSING, OUT_OF_DATE, CHANGED, UP_TO_DATE = "missing", "out of date", "changed", "up to date"
PRINTER, PRINT, FILAMENT = "printer", "print", "filament"       # PrusaSlicer's own folder names
NAMES = {FILAMENT: "Vector 3 PLA", PRINT: "Vector 3", PRINTER: "Vector 3"}
OLD_NAMES = ("Vector Three", "vector3_prusaslicer", "vector3_prusaslicer_draft")
BACKUPS = "Vector 3 backup"

# Which preset each setting belongs to, as in PrusaSlicer 2.9.8. It drops a setting that is in
# the wrong one without a word, so one that is not here is refused: add it when the template
# gets a new one. "retract_" and "machine_max_" are the printer's, whatever comes after.
KINDS = {
    PRINTER: """printer_technology gcode_flavor bed_shape max_print_height nozzle_diameter z_offset
        use_relative_e_distances start_gcode end_gcode before_layer_gcode layer_gcode
        between_objects_gcode machine_limits_usage printer_notes thumbnails binary_gcode
        autoemit_temperature_commands variable_layer_height deretract_speed wipe""",
    PRINT: """layer_height first_layer_height perimeters top_solid_layers bottom_solid_layers
        fill_density fill_pattern perimeter_speed external_perimeter_speed small_perimeter_speed
        infill_speed solid_infill_speed top_solid_infill_speed support_material_speed bridge_speed
        gap_fill_speed travel_speed first_layer_speed brim_width brim_type skirts skirt_distance
        elefant_foot_compensation support_material support_material_auto
        support_material_contact_distance support_material_xy_spacing seam_position
        output_filename_format gcode_comments notes""",
    FILAMENT: """filament_diameter filament_type filament_density filament_notes filament_colour
        filament_max_volumetric_speed extrusion_multiplier temperature first_layer_temperature
        bed_temperature first_layer_bed_temperature cooling fan_always_on min_fan_speed
        max_fan_speed bridge_fan_speed disable_fan_first_layers full_fan_speed_layer
        fan_below_layer_time slowdown_below_layer_time min_print_speed start_filament_gcode
        end_filament_gcode""",
}
KINDS = {setting: kind for kind, settings in KINDS.items() for setting in settings.split()}

MARK = "# Made by the Vector 3 app, and made again when needed. Sum: "
OURS = re.compile(re.escape(MARK).encode() + rb"([0-9a-f]{16})\n")
NOT_FOUND = ("PrusaSlicer's settings were not found. Install PrusaSlicer, open it once and close "
             "it. Then try again.")
CLOSE_IT = "Close PrusaSlicer first, then try again. While it is open it can undo this."
CANNOT_TELL = ("The app could not tell whether PrusaSlicer is open, so nothing was changed. Close "
               "PrusaSlicer, then try again.")


class SlicerProblem(ValueError):
    """It could not be done, in plain words."""


def contents(profile):
    """What each preset file should hold, as {kind: bytes}."""
    heights = G92.findall(profile or "")
    if not profile or UNFILLED in profile or len(heights) != 1:
        raise SlicerProblem(MEASURE_FIRST)
    try:
        check(float(heights[0][1]), Limits(LIMITS_FILE).usual_z_bottom)
    except HeightProblem as problem:
        raise SlicerProblem(f"{problem} Do the paper test again.") from problem
    except ValueError as problem:                   # such as 1.2.3
        raise SlicerProblem(MEASURE_FIRST) from problem
    settings = {}
    for line in profile.splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        name, is_one, value = line.partition(" = ")
        name = name.strip()
        if not is_one or name in settings or not _kind(name):
            raise SlicerProblem("The app's own slicer settings have a line it cannot use, so "
                                f"nothing was changed: {line[:60]}")
        settings[name] = value
    made = {}
    for kind in NAMES:
        lines = [f"{name} = {value}\n" for name, value in settings.items() if _kind(name) == kind]
        if not lines:
            raise SlicerProblem(f"The app's own slicer settings have nothing for the {kind}, so "
                                "nothing was changed.")
        if kind != PRINTER:             # so that they are only offered with this printer
            lines.append(f'compatible_printers = "{NAMES[PRINTER]}"\n')
        body = "".join(sorted(lines)).encode()
        made[kind] = f"{MARK}{_sum(body)}\n".encode() + body
    return made


def status(folder, profile):
    """How our presets in there are, taken together."""
    folder, wanted = _found(folder), contents(profile)
    states = {_state(_file(folder, kind), wanted[kind]) for kind in NAMES}
    return next(each for each in (CHANGED, MISSING, OUT_OF_DATE, UP_TO_DATE) if each in states)


def write(folder, profile):
    """Write what is missing or not up to date. Returns the backup, if something had to go."""
    folder, wanted = _found(folder), contents(profile)
    _must_be_closed()
    states = {kind: _state(_file(folder, kind), wanted[kind]) for kind in NAMES}
    backup = None
    try:
        changed = [kind for kind in NAMES if states[kind] == CHANGED]
        if changed:
            backup = _new_backup(folder)
            for kind in changed:                    # all of them safe before any is replaced
                _copy(_file(folder, kind), backup / kind / _file(folder, kind).name)
        for kind in NAMES:                          # the printer last: the others belong to it
            if states[kind] != UP_TO_DATE:
                _write(_file(folder, kind), wanted[kind].decode())
    except OSError as problem:
        raise _could_not(problem) from problem
    return backup


def old_copies(folder):
    """The names of presets left from before, such as an imported vector3_prusaslicer."""
    folder = _found(folder)
    return tuple(name for name in OLD_NAMES if any(
        _is_there(folder / kind / f"{name}.ini") for kind in NAMES))


def move_old(folder, names):
    """Move these out of PrusaSlicer's sight. Returns the backup, or None if there were none."""
    folder = _found(folder)
    if not set(names) <= set(OLD_NAMES):
        raise SlicerProblem("Only old Vector 3 copies can be moved.")
    _must_be_closed()
    files = [file for kind in NAMES for name in OLD_NAMES if name in names
             if _is_there(file := folder / kind / f"{name}.ini")]
    if not files:
        return None
    moved = []
    try:
        backup = _new_backup(folder)
        for file in files:
            to = backup / file.parent.name / file.name
            to.parent.mkdir(exist_ok=True)
            os.rename(file, to)
            moved.append((file, to))
    except OSError as problem:
        try:
            for file, to in moved:                  # all or none
                os.rename(to, file)
        except OSError:
            raise SlicerProblem(
                f"Only some of the old copies could be moved ({problem.strerror}). Nothing was "
                f"lost. The ones that were moved are in {backup}") from problem
        raise _could_not(problem) from problem
    return backup


def put_back(folder, backup):
    """Undo write() or move_old(). What is there now goes to a backup of its own, which is
    returned if there was any."""
    folder, backup = _found(folder), Path(backup)
    files = [file for kind in NAMES for file in sorted((backup / kind).glob("*.ini"))]
    if backup.parent != folder / BACKUPS or not files:
        raise SlicerProblem("There is nothing in that backup to put back.")
    _must_be_closed()
    places = [(file, folder / file.parent.name / file.name) for file in files]
    there = {place for _, place in places if _is_there(place)}
    for _, place in places:
        if place not in there:
            _must_be_free(place)
    newer = None
    try:
        for file, place in places:
            if place in there:
                newer = newer or _new_backup(folder)
                _copy(place, newer / file.parent.name / file.name)
        for file, place in places:
            place.parent.mkdir(exist_ok=True)
            os.replace(file, place)
    except OSError as problem:
        raise _could_not(problem) from problem
    return newer


def is_open():
    """Whether PrusaSlicer is running."""
    try:
        said = subprocess.run(["/bin/ps", "-axo", "comm="], capture_output=True, text=True,
                              errors="replace", timeout=10, check=True).stdout
    except (OSError, subprocess.SubprocessError) as problem:
        raise SlicerProblem(CANNOT_TELL) from problem
    return any(line.strip().rpartition("/")[2] == "PrusaSlicer" for line in said.splitlines())


# ---- inside --------------------------------------------------------------------------
def _must_be_closed():
    if is_open():
        raise SlicerProblem(CLOSE_IT)


def _found(folder):
    # PrusaSlicer writes this file the first time it is closed.
    folder = Path(folder)
    if not (folder / "PrusaSlicer.ini").is_file():
        raise SlicerProblem(NOT_FOUND)
    return folder


def _file(folder, kind):
    return folder / kind / f"{NAMES[kind]}.ini"


def _kind(setting):
    if setting.startswith(("retract_", "machine_max_")):
        return PRINTER
    return KINDS.get(setting)


def _is_there(file):
    """Whether it is there under exactly this name. The Mac itself does not mind other letters."""
    try:
        return file.name in os.listdir(file.parent)
    except (FileNotFoundError, NotADirectoryError):
        return False
    except OSError as problem:
        raise _could_not_read(file.parent, problem) from problem


def _must_be_free(file):
    """For a file that is not there under this name: the Mac may take another for it."""
    if os.path.lexists(file):
        other = next((name for name in os.listdir(file.parent)
                      if name.casefold() == file.name.casefold()), file.name)
        raise SlicerProblem(
            f'PrusaSlicer has a {file.parent.name} preset called "{other.removesuffix(".ini")}". '
            f'That name is in the way: the Mac cannot keep it beside "{file.stem}". Give it '
            "another name in PrusaSlicer, close PrusaSlicer, then try again. Nothing was changed.")


def _state(file, wanted):
    if not _is_there(file):
        _must_be_free(file)
    try:
        there = file.read_bytes()
    except FileNotFoundError:
        # A link that leads nowhere is somebody's, and must not be lost.
        return CHANGED if file.is_symlink() else MISSING
    except OSError as problem:
        raise _could_not_read(file, problem) from problem
    if there == wanted:
        return UP_TO_DATE
    ours = OURS.match(there)
    return OUT_OF_DATE if ours and ours[1].decode() == _sum(there[ours.end():]) else CHANGED


def _sum(body):
    return hashlib.sha256(body).hexdigest()[:16]


def _new_backup(folder):
    """A new, empty folder with the time in its name."""
    name, number = f"{dt.datetime.now():%Y-%m-%d %H.%M.%S}", 1
    (folder / BACKUPS).mkdir(exist_ok=True)
    while True:
        try:
            made = folder / BACKUPS / (name if number == 1 else f"{name} {number}")
            made.mkdir()
            return made
        except FileExistsError:
            number += 1


def _copy(file, to):
    """All or nothing, and on the disk before this returns."""
    to.parent.mkdir(exist_ok=True)
    if file.is_symlink():
        os.symlink(os.readlink(file), to)
        return
    handle, temporary = tempfile.mkstemp(dir=to.parent, prefix=f".{to.name}.")
    try:
        with open(handle, "wb") as copy, open(file, "rb") as original:
            shutil.copyfileobj(original, copy)
            copy.flush()
            os.fsync(copy.fileno())
        shutil.copystat(file, temporary)
        os.replace(temporary, to)
    except BaseException:
        os.unlink(temporary)
        raise


def _could_not_read(file, problem):
    return SlicerProblem(f"The app could not read PrusaSlicer's presets: {file} "
                         f"({problem.strerror}). Nothing was changed.")


def _could_not(problem):
    return SlicerProblem(f"PrusaSlicer's settings could not be changed ({problem.strerror}). "
                         "Nothing was lost. Check that the disk is not full and the folder is not "
                         "read-only, then try again.")
