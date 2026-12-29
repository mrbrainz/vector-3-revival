"""What the Print page says about a file and a print. Only words: nothing here decides
whether a file may be printed, or when."""
import re
from itertools import takewhile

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
