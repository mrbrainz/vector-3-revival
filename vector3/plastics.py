"""What the app says about a plastic, apart from how hot it may get (limits.toml).

    fumes("ABS")            shown where it is chosen and above every button that heats, or ""
    bed("ABS")              goes under it where it is chosen, or ""
    file_bed("ABS", 80)     above Print, if the file heats the bed to more than we advise, or ""
    too_cool("ABS", why)    what to try if a print ended because the nozzle stayed too cool, or ""
"""
import re

FUMES = {
    "ABS": ("ABS gives off fumes. Air the room, keep the hood closed and stay with the printer. If "
            "you see smoke or smell something sharp, use the printer's power switch."),
}
BED = {
    "ABS": ("Keep the bed at 60 °C or lower until you know what your bed plate is made of: an "
            "acrylic one can bend."),
}
BED_ADVISED = {"ABS": 60}           # words only: what is allowed is in limits.toml
FILE_BED = ("This file heats the bed to {hottest:g} °C. Until you know that your bed plate can take "
            "that, we advise {most} °C or lower, as the plate may bend. To change it, set the bed to "
            "{most} °C in your slicer, for the first layer too, and slice again.")
SLICE_AT = {"ABS": 225}             # cooler than the most it may be, and still hot enough
SLICE_AGAIN = ("What to try: slice the file again with the nozzle at {at} °C, if the reel of your "
               "{plastic} allows that.")
NOT_HOT_ENOUGH = "This nozzle may not get hot enough for {plastic}."
# The words of safety.py, with the hottest reading, and those of printjob.py, with the last one.
ONLY_GOT_TO = re.compile(r"The nozzle only got to (\d+) C, not to (\d+) C")
DID_NOT_STAY = re.compile(r"The nozzle did not reach (\d+) C and stay there"
                          r"(?:.*?reading was (\d+) C)?")


def fumes(plastic):
    return FUMES.get(plastic, "")


def bed(plastic):
    return BED.get(plastic, "")


def file_bed(plastic, hottest):
    """`hottest`: the most the file sets the bed to, anywhere in it."""
    most = BED_ADVISED.get(plastic)
    return FILE_BED.format(hottest=hottest, most=most) if most and hottest > most else ""


def too_cool(plastic, why):
    """Never names a heat that the nozzle did not reach, or that it was already set to."""
    at = SLICE_AT.get(plastic)
    if at is None:
        return ""
    if found := ONLY_GOT_TO.search(why):
        hottest, target = int(found[1]), int(found[2])
    elif found := DID_NOT_STAY.search(why):
        target = int(found[1])
        # Without having been this close, the heat watch would have stopped it long before.
        hottest = max(int(found[2] or 0), target - 3)
    else:
        return ""
    words = SLICE_AGAIN if hottest >= at < target else NOT_HOT_ENOUGH
    return words.format(at=at, plastic=plastic)
