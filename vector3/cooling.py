"""After a print: has it cooled enough to lift the hood and take the part off?

Says it has only while believable, fresh readings show it. Anything else is "cannot tell".
"""
import time
from typing import NamedTuple

BED_COOL, NOZZLE_COOL = 30, 50      # C: both must read under this
IN_A_ROW = 3            # readings that must agree before it counts as cool
STALE = 10.0            # seconds without a reading before it no longer counts
WOBBLE = 1              # C it may creep back up without taking "cool" back
LOWEST_REAL, HIGHEST_REAL = 5, 320      # outside these the sensor is not being read

WAITING, UNKNOWN, COOL = "waiting", "unknown", "cool"
CANNOT_TELL = "The app cannot tell how hot it is now"
CAN_COME_OFF = "The part can come off now"
HOOD = "Keep the hood down until then: the printer does not answer while it is up."
HOOD_UP = "The printer is not answering. Close the hood and it answers again."
LIFTED = "The printer is not answering. If you lifted the hood to take the part off, that is normal."
HANDS_OFF = "Treat the nozzle and the bed as hot."
TIMED = "On the one print we timed, the bed took 33 minutes. Yours may differ."

# Only for a printer that is switched off, or a sensor that is broken: then there is no reading to
# go by. The hottest nozzle, 230 C, is under 50 well before this.
MINUTES_WHEN_OFF = 12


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

    def heard(self, now):
        """It has just said something, believable or not."""
        return self.fresh and now - self.heard_at <= STALE

    def known(self, now):
        return self.heard(now) and not self.odd


class Nozzle(Sensor):
    def __init__(self):
        super().__init__(NOZZLE_COOL, slack=30, fall=90, rise=300)      # the reading itself leaps by 22


class Cooling:
    """One print's bed and nozzle. Give it every reading from the start of the print on."""

    def __init__(self, name, port, plastic="PLA"):
        self.name, self.port = name, port
        self.timed = f" {TIMED}" if plastic == "PLA" else ""    # another starts from a hotter bed
        self.bed = Sensor(BED_COOL, slack=5, fall=4, rise=60)
        self.nozzle = Nozzle()
        self.announced = False      # the person has been told it can come off
        self._heating = ""

    def begin(self):
        """The print has ended. What was read before that does not count."""
        self.lost()

    def lost(self):
        self.bed.forget()
        self.nozzle.forget()

    def read(self, reading, now):
        self._heating = ("nozzle" if reading.nozzle_target > 0 else
                         "bed" if reading.bed_target > 0 else "")
        self.bed.read(reading.bed, now)
        self.nozzle.read(reading.nozzle, now)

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
