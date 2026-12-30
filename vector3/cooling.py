"""After a print: has it cooled enough to lift the hood and take the part off?

Says it has only while believable, fresh readings show it. Anything else is "cannot tell".
And never on the word of one sensor alone: see Timed.
"""
import math
import time
from typing import NamedTuple

BED_COOL, NOZZLE_COOL = 30, 50      # C: both must read under this
IN_A_ROW = 3            # readings that must agree before it counts as cool
STALE = 10.0            # seconds without a reading before it no longer counts
WOBBLE = 1              # C it may creep back up without taking "cool" back
LOWEST_REAL, HIGHEST_REAL = 5, 320      # outside these the sensor is not being read
# How a nozzle cools with its heat off: towards ROOM, and after each so many seconds what it has
# above that is down to about a third. In the owner's logs of 15 to 29 December 2026 the slowest
# is 290 (191 C to under 50 in 548 s) and the quickest 255 (192 C, in 413 s), towards 25 and 15.
# So both have room to spare. Never measured: with the part fan on, or over a bed that stays hot.
SLOWLY, SLOW_ROOM = 340, 25
QUICKLY, QUICK_ROOM = 150, 15
# The same for the bed. Those logs have only beds of 50 C: under 45 after 4 to 6 minutes, and under
# 30 after 24 to 31. The shortest time is not until a part comes off by itself, but until the bed
# cannot be HOT: so it ends before a good sensor of a PLA print reads under BED_COOL.
BED_SLOWLY, BED_QUICKLY = 2400, 600
BED_NOT_HOT = 45
NEVER_TIMED = 70        # C: nobody has timed a bed as hot as this, as with ABS. Then until UNSURE,
UNSURE = 35             # which is clearly too long: 68 minutes from 80 C

WAITING, UNKNOWN, COOL = "waiting", "unknown", "cool"
CANNOT_TELL = "The app cannot tell how hot it is now"
CAN_COME_OFF = "The part can come off now"
HOOD = "Keep the hood down until then: the printer does not answer while it is up."
HOOD_UP = "The printer is not answering. Close the hood and it answers again."
LIFTED = "The printer is not answering. If you lifted the hood to take the part off, that is normal."
HANDS_OFF = "Treat the nozzle and the bed as hot."
TIMED = "On the one print we timed, the bed took 33 minutes. Yours may differ."

# For hands near a nozzle that was hot, wherever the app only says so in words: at least this long
# too, whatever its sensor reads. Longer than seconds_to_cool() of the hottest setting, 230 C.
HANDS_MINUTES = 12


def clock():
    """Seconds that also count while the Mac sleeps, which time.monotonic() does not."""
    return time.clock_gettime(time.CLOCK_MONOTONIC)


class Heat(NamedTuple):
    """What the app says, and whether the part can come off."""
    kind: str
    heading: str
    detail: str


def ago(seconds):
    minutes = int(seconds / 60)
    if minutes < 1:
        return "less than a minute ago"
    return f"{minutes} minute{'' if minutes == 1 else 's'} ago"


def in_minutes(seconds):
    minutes = max(1, math.ceil(seconds / 60))
    return "a minute" if minutes == 1 else f"{minutes} minutes"


class Sensor:
    """One temperature. `fall` and `rise` are the fastest it can really change, in C per
    minute, with room to spare; `slack` is how far one reading may be out."""

    def __init__(self, limit, slack, fall, rise):
        self.limit, self.slack, self.fall, self.rise = limit, slack, fall, rise
        self.degrees = None         # the last believable reading...
        self.at = None              # ...and when
        self.heard_at = None        # the last reading of any kind
        self.odd = False
        self.forget()

    def forget(self):
        """Nothing read so far says how hot it is NOW."""
        self.fresh, self.cool, self._in_a_row = False, False, 0

    def read(self, degrees, now):
        if degrees is None:         # no news, which is not a reading
            return
        if self.heard_at is not None and now - self.heard_at > STALE:
            self.forget()
        self.heard_at, self.fresh = now, True
        self.odd = not (LOWEST_REAL <= degrees <= HIGHEST_REAL and self._possible(degrees, now))
        if self.odd:
            self.cool, self._in_a_row = False, 0
            return
        self.degrees, self.at = degrees, now
        low = degrees < self.limit + (WOBBLE if self.cool else 0)
        self._in_a_row = self._in_a_row + 1 if low else 0
        self.cool = self._in_a_row >= IN_A_ROW

    def _possible(self, degrees, now):
        """A bed at 47 C cannot be at 22 C a second later: that is a bad sensor."""
        if self.degrees is None:
            return True
        minutes = (now - self.at) / 60
        return (self.degrees - self.slack - self.fall * minutes <= degrees
                <= self.degrees + self.slack + self.rise * minutes)

    def known(self, now):
        return self.fresh and not self.odd and now - self.heard_at <= STALE


def seconds_to_cool(hottest, limit=NOZZLE_COOL):
    """After this long with no heat a nozzle is under `limit`, whatever its sensor says."""
    if hottest <= limit:
        return 0.0
    return SLOWLY * math.log((hottest - SLOW_ROOM) / (limit - SLOW_ROOM))


def seconds_until_not_hot(hottest):
    """After this long with no heat a bed is not hot any more, whatever its sensor says."""
    limit = UNSURE if hottest > NEVER_TIMED else BED_NOT_HOT
    if hottest <= limit:
        return 0.0
    return BED_SLOWLY * math.log((hottest - SLOW_ROOM) / (limit - SLOW_ROOM))


class Timed(Sensor):
    """A sensor that is not believed on its own: it can stick or slip out. `cool` also needs the
    time that this printer takes to cool. Give it every reading, also, and above all, while it
    is hot."""
    quickly = None              # as QUICKLY above

    def __init__(self, limit, slack, rise):
        super().__init__(limit, slack, None, rise)
        self.hottest = 0.0          # it may have been this hot: read, or only set
        self.off_since = None       # the first reading with no heat on

    def needs(self):
        """Seconds, from the hottest it was."""
        raise NotImplementedError

    def heat_ended(self):
        """Just now, or a moment ago: count from the next reading on."""
        self.off_since, self.cool = None, False

    def read(self, degrees, now, target=0):
        super().read(degrees, now)
        if degrees is None:
            return
        self.hottest = max(self.hottest, target, 0 if self.odd else degrees)
        if target > 0:
            self.off_since = None
        elif self.off_since is None:
            self.off_since = now
        self.cool = self.cool and self.seconds_left(now) <= 0

    def seconds_left(self, now):
        """Of the shortest time. All of it while the heat is on."""
        needs = self.needs()
        return needs if self.off_since is None else max(0.0, self.off_since + needs - now)

    def _possible(self, degrees, now):
        if self.degrees is None:
            return True
        seconds, above = now - self.at, max(0.0, self.degrees - QUICK_ROOM)
        lowest = self.degrees - above * (1 - math.exp(-seconds / self.quickly))
        return lowest - self.slack <= degrees <= self.degrees + self.slack + self.rise * seconds / 60


class Nozzle(Timed):
    quickly = QUICKLY

    def __init__(self, limit=NOZZLE_COOL):
        super().__init__(limit, slack=30, rise=300)     # the reading itself leaps by 22

    def needs(self):
        return seconds_to_cool(self.hottest, self.limit)


class Bed(Timed):
    quickly = BED_QUICKLY

    def __init__(self):
        super().__init__(BED_COOL, slack=5, rise=60)

    def needs(self):
        return seconds_until_not_hot(self.hottest)


class Cooling:
    """One print's bed and nozzle. Give it every reading from the start of the print on."""

    def __init__(self, name, port, plastic="PLA"):
        self.name, self.port = name, port
        self.timed = f" {TIMED}" if plastic == "PLA" else ""    # another starts from a hotter bed
        self.bed = Bed()
        self.nozzle = Nozzle()
        self.announced = False      # the person has been told it can come off
        self._heating = ""

    def begin(self):
        """The print has ended. What was read before that does not count."""
        self.lost()
        self.bed.heat_ended()
        self.nozzle.heat_ended()

    def lost(self):
        self.bed.forget()
        self.nozzle.forget()

    def read(self, reading, now):
        self._heating = ("nozzle" if reading.nozzle_target > 0 else
                         "bed" if reading.bed_target > 0 else "")
        self.bed.read(reading.bed, now, reading.bed_target)
        self.nozzle.read(reading.nozzle, now, reading.nozzle_target)

    def say(self, now, trouble="", busy=""):
        """`trouble`: why no reading can be had now; HOOD_UP if it does not answer. `busy`: something else has the printer."""
        bed, nozzle = self.bed, self.nozzle
        if trouble:
            self.lost()             # needs new readings once it is over
            if trouble == HOOD_UP and self.announced:       # told to lift it, so do not alarm
                return Heat(UNKNOWN, CANNOT_TELL, f"{LIFTED}{self._last(now)}")
            return Heat(UNKNOWN, CANNOT_TELL, f"{HANDS_OFF} {trouble}{self._last(now)}")
        for name, sensor in ("bed", bed), ("nozzle", nozzle):
            if not sensor.known(now):
                why = (f"The {name} reading does not look right." if sensor.odd and sensor.fresh
                       else f"There is no new {name} reading.")
                return Heat(UNKNOWN, CANNOT_TELL, f"{why} {HANDS_OFF}{self._last(now)}")
        if self._heating:
            return Heat(WAITING, f"Not yet: the {self._heating} is being heated",
                        "Keep the hood down and leave the part where it is.")
        if busy:
            return Heat(WAITING, "Not yet: the printer is busy", busy)
        if bed.cool and nozzle.cool:
            return Heat(COOL, CAN_COME_OFF, f"The bed is at {bed.degrees} °C and the nozzle at "
                        f"{nozzle.degrees} °C. Lift the hood and ease the part off. The printer stops "
                        "answering while the hood is up: that is normal.")
        if bed.degrees < BED_COOL and (left := bed.seconds_left(now)) > 0:
            why = ("nobody has timed this printer's bed from this hot yet. To be safe, wait"
                   if bed.hottest > NEVER_TIMED else
                   "this printer's bed cannot cool that fast. So wait")
            return Heat(WAITING, "Not yet: the bed needs more time",
                        f"It reads {bed.degrees} °C already, but a sensor can be wrong, and {why} "
                        f"about {in_minutes(left)} more. {HOOD}")
        left = nozzle.seconds_left(now)
        if (bed.cool or bed.degrees < BED_COOL) and nozzle.degrees < NOZZLE_COOL and left > 0:
            return Heat(WAITING, "Not yet: the nozzle needs more time",
                        f"It reads {nozzle.degrees} °C already, but a sensor can be wrong, and this "
                        f"printer's nozzle needs about {in_minutes(seconds_to_cool(nozzle.hottest))} "
                        f"to cool. So wait about {in_minutes(left)} more. {HOOD}")
        if bed.degrees < BED_COOL and nozzle.degrees < NOZZLE_COOL:
            return Heat(WAITING, "Nearly: checking once more",
                        f"The bed reads {bed.degrees} °C and the nozzle {nozzle.degrees} °C. {HOOD}")
        if bed.cool:
            return Heat(WAITING, f"Not yet: the nozzle is at {nozzle.degrees} °C",
                        f"The bed is cool enough, at {bed.degrees} °C. Wait until the nozzle is under "
                        f"{NOZZLE_COOL} °C before you lift the hood. {HOOD}")
        return Heat(WAITING, f"Not yet: the bed is at {bed.degrees} °C",
                    f"The part can come off when the bed is under {BED_COOL} °C and the nozzle, now at "
                    f"{nozzle.degrees} °C, is under {NOZZLE_COOL} °C. {HOOD}{self.timed}")

    def _last(self, now):
        seen = [f"{name} {sensor.degrees} °C, {ago(now - sensor.at)}"
                for name, sensor in (("bed", self.bed), ("nozzle", self.nozzle))
                if sensor.degrees is not None]
        return f" Last good readings: {'; '.join(seen)}." if seen else ""
