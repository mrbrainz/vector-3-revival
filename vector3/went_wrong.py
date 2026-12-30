"""What went wrong with a print: the problems, and what to try for each, in order.

    from . import went_wrong
    [each for each in went_wrong.PROBLEMS if each.first]    # shown first; the rest are "More"
    problem = went_wrong.find("strings")
    problem.steps[0]                # one at a time: the next only if this one did not help
    problem.still                   # after the last. `then` is the problem it leads to, or ""
    went_wrong.BEFORE, went_wrong.NONE_OF_THESE

- `why` goes after "Why:" and `still` after "Still no better:", so they begin with a small letter.
- Show `title`, `how`, `why`, then `known` (how well it is known, with `known_more` after it if
  there is any), and "Read more" if there is a `link`.
- `place` is where in the app the step is done, or places.JAM, "" if it is not: it can have a
  button there.
- `sets` is for the tests, not the page: what the step tells people to set, by its name in a
  slicer profile. "nozzle" and "bed" are temperatures. "nozzle_height" is a change in mm,
  higher above 0, and only ever done with the app's own buttons.
- Larry (UX) has read and approved the words. "Now" in them means the app's own slicer profile:
  a test fails if that changes. The setting names are those of PrusaSlicer 2.9.8.
"""
from dataclasses import dataclass, field

from .cooling import MINUTES_WHEN_OFF
from .places import JAM

SEEN = "Seen on one printer"                    # a good clue, not a promise
OTHERS = "Advice for other printers"            # from people who make slicers
COMMON = "Common tip"                           # no source, and not tested
PRUSA = "https://help.prusa3d.com/article/"
SIMPLIFY = "https://www.simplify3d.com/resources/print-quality-troubleshooting/"


@dataclass(frozen=True)
class Step:
    title: str
    how: str
    why: str
    known: str
    known_more: str = ""
    link: str = ""
    place: str = ""
    sets: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Problem:
    key: str
    name: str
    looks: str
    steps: tuple
    still: str
    then: str = ""
    first: bool = False


# Each is (bold words, the rest). Shown above every problem.
BEFORE = (
    ("Change one thing at a time.",
     "Slice again and print something small. If it did not help, put the setting back before you "
     "try the next one. That way you learn which one did it."),
    ("", "If PrusaSlicer asks to save the change, give it a new name. Then you can always go "
         "back."),
    ("", "Cannot see a setting? Choose Expert in the menu at the top right of PrusaSlicer."),
    ("Smoke, a burning smell or grinding? Switch the printer off at its power switch.",
     "This page is only for how a print looks."),
)

NONE_OF_THESE = Step(
    "Write down what you see in the print's note.",
    how="Then print something small, twice. If both go wrong in the same way, look at the preview "
        "in PrusaSlicer: the file may be the cause. If they differ, look at the spool, the tape "
        "and the bed height.",
    why="", known=COMMON)

PROBLEMS = (
    Problem("stick", "It did not stick", first=True,
        looks="Lines curl up or get dragged along, or the part comes loose.",
        steps=(
            Step("Turn on a brim.",
                 how="Print Settings, Skirt and brim, Brim width: 5 mm. If it is already 5 mm, "
                     "go to the next step.",
                 why="a brim is a thin border that gives the part more to hold on with.",
                 known=OTHERS,
                 link=PRUSA + "skirt-and-brim_133969",
                 sets={"brim_width": (5,)}),
            Step("Put on fresh tape.",
                 how="Let everything cool first. Lay flat strips side by side, not overlapping. "
                     "Then do the paper test again.",
                 why="worn or greasy tape holds less, and new tape changes the bed height.",
                 known=COMMON,
                 place="Bed"),
            Step("Set the nozzle 0.1 mm lower.",
                 how="In the app: Bed, then Fine-tune after a print. No need to slice again. If "
                     "the button is grey, do the paper test again.",
                 why="lines laid from too high are not pressed onto the tape. On one printer, "
                     "0.1 mm too high was enough for a corner to come loose. Take only this one "
                     "small step: too low can scratch the tape.",
                 known=SEEN,
                 link=PRUSA + "first-layer-issues_1804",
                 place="Bed",
                 sets={"nozzle_height": (-0.1,)}),
            Step("Make the bed a little warmer.",
                 how="Filament Settings, Filament, Bed: 55 °C in both boxes (now 50). Never "
                     "above 60.",
                 why="plastic shrinks as it cools, and a warmer bed slows that down.",
                 known=OTHERS,
                 link=PRUSA + "first-layer-issues_1804",
                 sets={"bed": (55,)}),),
        still="level the bed, then do the paper test."),
    Problem("mid_air", "It printed in mid-air", first=True,
        looks="Loops and loose threads underneath, where the part hangs over nothing.",
        steps=(
            Step("Turn on supports.",
                 how="On PrusaSlicer's main page, at the right, set Supports to \"Everywhere\". "
                     "Slice, then look for them in the preview. If they are already there, go "
                     "to the next step.",
                 why="the printer cannot lay plastic on air, and supports are props that it "
                     "prints first. \"For support enforcers only\" makes none unless you paint "
                     "them on.",
                 known=SEEN),
            Step("Turn the part over.",
                 how="Lay it on another side, so that less of it hangs. Slice, and look at the "
                     "preview again.",
                 why="the best support is one you do not need.",
                 known=COMMON),),
        still="if the supports themselves came loose, go to \"It did not stick\".",
        then="stick"),
    Problem("bottom", "The bottom is squashed or hard to read", first=True,
        looks="Letters or grooves underneath are filled in, or the bottom edge bulges out.",
        steps=(
            Step("Set the nozzle 0.1 mm higher.",
                 how="In the app: Bed, then Fine-tune after a print. No need to slice again.",
                 why="too close, and the plastic is pressed sideways into the small details. "
                     "Watch the first layer: if a corner comes loose, go back.",
                 known=SEEN,
                 place="Bed",
                 sets={"nozzle_height": (0.1,)}),
            Step("Shrink the first layer a little.",
                 how="Print Settings, Advanced, Elephant foot compensation: 0.2 mm. If it is "
                     "already 0.2, go to the next step.",
                 why="the first layer always spreads a bit, and this makes room for it.",
                 known=OTHERS,
                 link=PRUSA + "elephant-foot-compensation_114487",
                 sets={"elefant_foot_compensation": (0.2,)}),
            Step("Put the letters somewhere else.",
                 how="In the model, move them to the top or a side, or make them bigger and "
                     "deeper.",
                 why="small letters underneath may never be clear. On one printer they stayed "
                     "hard to read at the best height, and see-through plastic hid them more.",
                 known=SEEN),),
        still="this may be as good as it gets underneath. We do not know."),
    Problem("strings", "Fine strings", first=True,
        looks="Thin hairs between parts, like a cobweb. A few are ordinary, and pull off once "
              "the part is cold.",
        steps=(
            Step("Pull the plastic back a little more.",
                 how="Printer Settings, Extruder 1, Retraction length: 2 mm (now 1.5). Do not "
                     "go above 2.",
                 why="before each jump the feeder pulls the plastic back so that it does not "
                     "drip. Pulling back too far can cause a jam.",
                 known=OTHERS,
                 link=PRUSA + "stringing-and-oozing_1805",
                 sets={"retract_length": (2,)}),
            Step("Try another spool of PLA.",
                 how="Keep spools in a closed bag. Do not dry one in a kitchen oven: it is hard "
                     "to keep one cool enough.",
                 why="plastic takes up water from the air, and damp plastic strings.",
                 known=OTHERS,
                 link=PRUSA + "drying-filament_332086"),
            Step("Print a little cooler.",
                 how="Filament Settings, Filament, Nozzle: 185 °C in both boxes (now 190). If "
                     "gaps appear or the feeder clicks, go back to 190.",
                 why="cooler plastic drips less. But the printer's manual says it needs 190 for "
                     "PLA, so go no lower than 185.",
                 known=OTHERS,
                 link=PRUSA + "stringing-and-oozing_1805",
                 sets={"nozzle": (185,)}),),
        still="go back to 190 °C, and trim the hairs off once the part is cold."),
    Problem("gaps", "Gaps or thin lines in the walls", first=True,
        looks="Walls with holes in them, or lines that do not touch.",
        steps=(
            Step("Look at the spool.",
                 how="Is there enough left? Does it turn freely, with no knot? If it does, go "
                     "to the next step.",
                 why="the feeder can only push what it gets.",
                 known=SEEN),
            Step("Print a little hotter.",
                 how="Filament Settings, Filament, Nozzle: 195 °C in both boxes (now 190). If "
                     "that helps but not enough, try 200. Never above 210.",
                 why="hotter plastic flows more easily.",
                 known=OTHERS,
                 link=PRUSA + "under-extrusion_2007",
                 sets={"nozzle": (195, 200)}),
            Step("Feed a little more plastic.",
                 how="Filament Settings, Filament, Extrusion multiplier: 1.02 (usually 1).",
                 why="this pushes 2% more plastic into every line.",
                 known=OTHERS,
                 link=PRUSA + "extrusion-multiplier-calibration_2257",
                 sets={"extrusion_multiplier": (1.02,)}),),
        still="go to \"Nothing came out, or it stopped partway\". The nozzle may be partly "
              "blocked.",
        then="nothing"),
    Problem("nothing", "Nothing came out, or it stopped partway", first=True,
        looks="The head moves, but no plastic comes out, or the print ends in thin air.",
        steps=(
            Step("Look at the spool.",
                 how="Is it empty, knotted or stuck? If it is fine, go to the next step.",
                 why="the feeder can only push what it gets. On one printer, a spool that ran "
                     "low ended in a jam.",
                 known=SEEN),
            Step("See if plastic comes out.",
                 how="In the app: Filament, then Load filament. Watch for a smooth, steady "
                     "line.",
                 why="a smooth line means plastic can flow now. Slice the file again, look at "
                     "the preview, and stay to watch the start of the next print.",
                 known=COMMON,
                 place="Filament"),
            Step("If nothing comes out, stop: it may be a jam.",
                 how="Turn the heat off. Do not pull hard, and do not push or heat it more to force it "
                     "by yourself. In the app: Filament, then Clear a jam. It takes you through it.",
                 why="on one printer, a new piece pushed in behind the old one jammed, and "
                     "pulling snapped the filament inside the head.",
                 known=SEEN,
                 place=JAM),),
        still="if the app could not clear the jam either, turn the heat off and stop there, as more "
              "tries can make it worse. Ask somebody who knows 3D printers."),
    Problem("corners", "The corners lift", first=False,
        looks="The middle holds, but the corners curl up from the bed.",
        steps=(
            Step("Make the brim wider.",
                 how="Print Settings, Skirt and brim, Brim width: 8 mm (now 5). If it is "
                     "already 8 mm, go to the next step.",
                 why="corners pull hardest as they cool, and a wider border holds them down.",
                 known=OTHERS, known_more="The 8 mm is our choice.",
                 link=PRUSA + "warping_2011",
                 sets={"brim_width": (8,)}),
            Step("Make the bed a little warmer.",
                 how="Filament Settings, Filament, Bed: 55 °C in both boxes (now 50). Never "
                     "above 60.",
                 why="the bottom shrinks less while it stays warm.",
                 known=OTHERS, known_more="The 55 is our choice.",
                 link=SIMPLIFY + "not-sticking-to-the-bed/",
                 sets={"bed": (55,)}),
            Step("Keep the fan off a little longer.",
                 how="Filament Settings, Cooling. Disable fan for the first: 3 layers (now 1). "
                     "Full fan speed at layer: 5 (now 3).",
                 why="the fan cools the bottom quickly, and that makes it shrink.",
                 known=OTHERS,
                 link=SIMPLIFY + "not-sticking-to-the-bed/",
                 sets={"disable_fan_first_layers": (3,), "full_fan_speed_layer": (5,)}),),
        still="go to \"It did not stick\".",
        then="stick"),
    Problem("top", "Holes in the top", first=False,
        looks="The flat top has gaps, or you can see the pattern inside.",
        steps=(
            Step("Print one more solid layer on top.",
                 how="Print Settings, Layers and perimeters, Horizontal shells, Solid layers, "
                     "Top: one more than now.",
                 why="the first top layers sag into the hollow inside, and the next ones cover "
                     "that.",
                 known=OTHERS,
                 link=SIMPLIFY + "gaps-in-top-layers/"),
            Step("Fill the inside more.",
                 how="Print Settings, Infill, Fill density: 10 more than now, such as 30% "
                     "instead of 20%.",
                 why="the top then has more to rest on.",
                 known=OTHERS,
                 link=SIMPLIFY + "gaps-in-top-layers/"),),
        still="go to \"Gaps or thin lines in the walls\".",
        then="gaps"),
    Problem("tips", "Small tips look melted", first=False,
        looks="Chimneys, points and thin towers are soft, rough or bent.",
        steps=(
            Step("Give each layer more time.",
                 how="Filament Settings, Cooling, Slow down if layer print time is below: 15 "
                     "seconds (now 10). If it is already 15, go to the next step.",
                 why="the next layer lands before the last one is hard. On one printer, a "
                     "chimney came out much cleaner after this went up to 10.",
                 known=SEEN,
                 link=SIMPLIFY + "overheating/",
                 sets={"slowdown_below_layer_time": (15,)}),
            Step("Print two at once.",
                 how="Add a second copy, a few centimetres away. It may leave some strings "
                     "between them.",
                 why="each one cools while the nozzle is at the other.",
                 known=OTHERS,
                 link=SIMPLIFY + "overheating/"),
            Step("Print a little cooler.",
                 how="Filament Settings, Filament, Nozzle: 185 °C in both boxes (now 190). If "
                     "gaps appear, go back to 190.",
                 why="cooler plastic sets sooner.",
                 known=OTHERS,
                 link=SIMPLIFY + "overheating/",
                 sets={"nozzle": (185,)}),),
        still="make the thin part thicker in the model."),
    Problem("supports", "The supports will not come off", first=False,
        looks="The props under an overhang are stuck to the part.",
        steps=(
            Step("Leave a gap above the supports.",
                 how="Print Settings, Support material, Top contact Z distance: 0.2 mm. If it "
                     "is already 0.2, go to the next step.",
                 why="at 0 the support is printed right against the part, and they join. With a "
                     "gap, the underside may look rougher.",
                 known=COMMON,
                 known_more="Prusa suggests a little less, 0.10 to 0.15 mm for our layers.",
                 link=PRUSA + "support-material_1698",
                 sets={"support_material_contact_distance": (0.2,)}),
            Step("Leave more room at the sides.",
                 how="Print Settings, Support material, XY separation between an object and its "
                     "support: 100%.",
                 why="supports that do not touch the walls come away more easily.",
                 known=OTHERS, known_more="The 100% is our choice.",
                 link=PRUSA + "support-material_1698"),
            Step("Turn the part over.",
                 how="Lay it on another side and look at the preview.",
                 why="the best support is one you do not need.",
                 known=COMMON),),
        still="leave them on rather than risk your fingers or the part."),
    Problem("shifted", "The layers have shifted", first=False,
        looks="From one height up, everything has moved sideways.",
        steps=(
            Step("Look for something in the way.",
                 how=f"Switch the printer off and let it cool for at least {MINUTES_WHEN_OFF} minutes. Look "
                     "for bits of plastic on the rods and belts, and a lifted corner the nozzle "
                     "may have hit.",
                 why="the printer does not notice when it is held up, so it carries on in the "
                     "wrong place.",
                 known=OTHERS,
                 link=PRUSA + "layer-shifting_2020"),
            Step("Print more slowly.",
                 how="Print Settings, Speed, Travel: 40 mm/s (now 50).",
                 why="slower moves are less likely to slip.",
                 known=OTHERS, known_more="The 40 is our choice.",
                 link=PRUSA + "layer-shifting_2020",
                 sets={"travel_speed": (40,)}),),
        still="a belt may be loose. We do not know yet how to tighten one on this printer."),
)


def find(key):
    """The Problem with this key."""
    return next(problem for problem in PROBLEMS if problem.key == key)
