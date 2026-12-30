"""What the Print page says about a file and a print. Only words: nothing here decides
whether a file may be printed, or when."""
import re
from itertools import takewhile

from . import filament_left, printjob

LONG_WORD = re.compile(r"\S{16,}")
NO_BRIM = "This file has no brim"               # how filecheck.py begins these two warnings
MAYBE_NO_BRIM = "Could not tell whether this file has a brim"
NO_PICTURE = "No preview for this file."
STILL = "You can still print it."
ESTIMATE = ("This shows what the app has sent, not what the printer has really done. Look at the real "
            "print too.")
READ_THEM = "I have read the warnings and want to print it anyway"


def breakable(text):
    """Lets a long word, such as a file name, go on to the next line anywhere."""
    return LONG_WORD.sub(lambda found: "\u200b".join(found[0]), text)


def short(name, most=40):
    """A long file name with its middle left out, for inside a sentence."""
    return name if len(name) <= most else f"{name[:most - 15]}…{name[-14:]}"


def time_left(seconds, sure=True):
    """An estimate, so never more exact than it deserves. Not sure: it is likely to take longer,
    so it is rounded down, to promise nothing."""
    if seconds is None:
        return ""
    minutes = seconds / 60
    if minutes < 1:
        return "Less than a minute left" if sure else "A few minutes left"
    whole = round if sure else int
    minutes = whole(minutes) if minutes < 20 else 5 * whole(minutes / 5)
    hours, rest = divmod(minutes, 60)
    words = " ".join(filter(None, (f"{hours} h" if hours else "", f"{rest} min" if rest else "")))
    return f"{'About' if sure else 'At least'} {words} left"


def in_the_list(left):
    """The same time, as short as the list of places needs it."""
    if left.startswith("Less"):
        return "Under 1 min left"
    if left.startswith("At least "):        # the plus goes with the last number
        return re.sub(r"(\d+)(\D*)$", r"\1+\2", left.removeprefix("At least "))
    return left.removeprefix("About ")


def raising_left(seconds):
    return (f"It comes up slowly, so that it does not stick. About {max(1, round((seconds or 0) / 10))}0 "
            "seconds to go.")


def first_heating(steps):
    """What is waited for before the first plastic: [(part, how hot)], in order. Waits for
    the same part straight after each other are one, up to the last temperature."""
    found = []
    for step in takewhile(lambda step: not step.feeds, steps):
        if step.waits:
            if found and found[-1][0] == step.waits:
                found.pop()
            found.append((step.waits, step.target))
    return found


def warming(heating):
    """`heating`: what is being waited for now, then what is still to come. Never says that
    printing starts next while anything is still to be waited for."""
    (part, target), *rest = heating
    now = f"Warming up the {part} to {target:g} °C."
    if not rest:
        return f"{now} Then printing starts."
    if len(rest) == 1:
        return f"{now} Then the {rest[0][0]} heats up, and printing starts."
    return f"{now} There is more to warm up after that, and then printing starts."


TOO_HIGH = {
    filament_left.DIED: "This may be too high. The app stopped during a print and could not count all of it. "
                        "Look at the spool and correct the amount.",
    filament_left.NOT_COUNTED: "This may be too high. The last print or loading could not be counted. Look at "
                               "the spool and correct the amount.",
}
NOT_KNOWN_LEFT = "The app does not know how much filament is left. Look at the spool first."


def weight(grams):
    return "under 1 g" if grams < 1 else f"about {grams:.0f} g"


def metres(mm):
    return f"{'Under 0.1' if mm < 100 else f'About {mm / 1000:.1f}'} m."


def enough_left(left, mm):
    """Is there enough filament for this print? (what to say about that, how sure it is that there is not)"""
    answer = filament_left.enough(left, mm)
    if answer == filament_left.CANNOT_TELL:
        return NOT_KNOWN_LEFT, answer
    if answer == filament_left.ENOUGH:
        return "", answer
    needs = filament_left.grams(mm, left.plastic)
    rest = ("nothing should be left" if not left.grams else
            "that is about all that should be left" if weight(needs) == weight(left.grams) else
            f"{weight(left.grams)} should be left")
    amounts = f"This print needs {weight(needs)}, and {rest}."
    if answer == filament_left.NOT_ENOUGH:
        return f"There is probably not enough filament. {amounts} A print that runs out cannot be carried on.", answer
    if filament_left.enough(left._replace(too_high=""), mm) == filament_left.ENOUGH:
        return (f"Look at the spool first. This print needs {weight(needs)}. The app counted {weight(left.grams)} left, "
                "but that may be too high."), answer
    return f"There may not be enough filament. {amounts}", answer


def facts(summary):
    """Size, time and filament, in one line."""
    found = []
    if summary.size:
        found.append(" x ".join(f"{mm:.0f}" if mm >= 10 else f"{mm:.1f}" for mm in summary.size)
                     + (" mm." if summary.size_is_model else " mm, with brim and start line."))
    if summary.seconds is not None:
        hours, minutes = divmod(max(1, round(summary.seconds / 60)), 60)
        found.append("About " + (f"{hours} h {minutes} min" if hours else f"{minutes} min")
                     + (" or longer" if summary.time_is_rough else "") + ", plus warming up.")
    if summary.filament_grams is not None:
        grams = summary.filament_grams
        found.append(("Under 1" if grams < 1 else f"About {grams:.0f}") + " g of filament.")
    return " ".join(found)


def problems(check):
    """Everything that was found, always shown. The line numbers are in details()."""
    def listed(findings):
        return [f"- {message}" for message in dict.fromkeys(each.message for each in findings)]
    out = listed(check.refusals)
    if len(out) + check.hidden_refusals > 1:
        out.insert(0, "Fix the first problem first: it may be causing the others.")
    if check.hidden_refusals:
        out.append(f"- and {check.hidden_refusals} more.")
    if check.warnings:
        out += ([""] if out else []) + listed(check.warnings)
    return breakable("\n".join(out))


def details(name, check):
    return breakable("\n".join([f"File: {name}", *check.summary.lines(),
                                *(str(each) for each in (*check.refusals, *check.warnings)
                                  if each.line is not None)]))


def anyway(warnings):
    """The words beside the tick box: what the person accepts, if that is one plain thing."""
    if len(warnings) == 1:
        if warnings[0].message.startswith(NO_BRIM):
            return "Print without a brim"
        if warnings[0].message.startswith(MAYBE_NO_BRIM):
            return "Print it, even if there is no brim"
    return READ_THEM


def what_happened(reason):
    """In the words for a page. safety.py says "Stopped by you."."""
    return "You pressed STOP." if reason.startswith("Stopped by you") else reason


LOWER_FIRST = "Lower the bed first"


def lower_first(stopped):
    """What to do before the part comes off, if the bed is still up. `stopped`: Carry on is
    needed before the app moves anything."""
    return (f"{'First press Carry on. ' if stopped else ''}The nozzle may be touching the print. Keep the hood "
            "closed, open Bed and press \"Bed to bottom\". Then lift the hood and ease the part off.")


MAY_TOUCH = ("The nozzle may be touching the print. Ease the part off carefully, and do not push it "
             "against the nozzle.")


def how_it_ended(ending, cooled=False, connected=True, off_late=False, watch="", lower=False):
    """What the page says under the heading of a print that was cancelled, stopped or failed.
    Made from what is known, so that it leaves out what no longer holds. Not sure where the
    bed is counts as not lowered. `off_late`: the heat could only be turned off afterwards.
    `watch`: said in place of that, if a heater had stayed on by itself.
    `lower`: the bed has to go down first, so nothing here asks for the part."""
    first = what_happened(ending.reason)
    heat = ("The heaters may still be on." if not ending.heaters_off else
            watch if watch else "" if cooled else
            f"The heaters are off{' now' if off_late else ''}. The nozzle and bed stay hot for a while.")
    if ending.complete:
        bed = "The part was already finished. The app was only moving the bed."
    else:
        bed = "The bed has been lowered to the bottom." if ending.bed == printjob.LOWERED else ""
    if ending.bed != printjob.LOWERED and (ending.plastic or ending.bed != printjob.NOT_MOVED):
        how = "moved" if ending.bed == printjob.NOT_MOVED else "lowered"
        bed = f"{bed} The bed was not {how}, so the nozzle may be touching the print.".strip()
    cable = "" if connected else ("Connecting again restarts the printer, and it then no longer knows "
                                  "where the nozzle is.")
    if not ending.plastic:
        then = "Nothing was printed. Check that the bed is empty, then print again from the beginning."
    elif ending.complete:
        then = ""
    elif lower:
        then = "This print cannot be continued."
    else:
        then = ("This print cannot be continued. "
                + ("Take" if cooled else "Let everything cool, take")
                + " the plastic off the bed, then print again from the beginning.")
    return "\n".join(filter(None, (first, heat, " ".join(filter(None, (bed, cable))), then)))
