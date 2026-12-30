"""Loading and unloading filament, one small step at a time.

One card at a time. On the question after each push, the keys 1, 2 and 3 press the answers.

Heat is on only between pressing "Heat the nozzle" and the last step. Every way
out of that goes through _leave(), which turns it off and checks that it did.
If that fails, or the cable comes out, the app's own Stop takes over.
"""
import time
from functools import partial
from typing import NamedTuple

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (QCheckBox, QGroupBox, QLabel, QPushButton, QScrollArea,
                               QVBoxLayout)

from .. import link as L
from .. import notify, places, plastics, ports, proof, style
from ..cooling import MINUTES_WHEN_OFF, NOZZLE_COOL
from ..gate import Refused
from ..safety import too_warm
from ..worker import FIRST_READING, GUARD_GONE, NO_READING, about_guard, in_plain_words


class Melt(NamedTuple):
    """How one plastic is loaded and unloaded. The words and the work both take it from here."""
    plastic: str
    heat_to: int        # never above what limits.toml allows: the safety gate sees to that
    hot_enough: int     # to begin feeding
    coldest: int        # measured just before each feed, not just asked for
    seconds: int        # to get there, or the heat goes off
    takes: str
    again: str = ""     # what to do if the nozzle did not get hot enough


# Only what is in here can be loaded: unlocking a plastic in limits.toml is not enough.
MELTS = {each.plastic: each for each in (
    Melt("PLA", 190, 187, 180, 240, "about a minute and a half"),   # one real nozzle took about 90 s
    # Up there the sensor of one printer hops 4 or 5 at a time. That took 2.6 to 3.2 minutes, and set
    # any hotter the nozzle may not get there. The watchdog also counts 3 under the setting as hot.
    Melt("ABS", 225, 222, 220, 360, "about three minutes",
         "Try once more. If it happens again, this nozzle may not get hot enough for ABS."),
)}


FEED_MM = 5
FEED_SPEED = 60         # mm a minute: slow, so each feed takes about 5 seconds
MOST_FEEDS = 20         # 100 mm. A guess: the real distance is not measured yet
WAIT_SECONDS = 180      # hot, with nobody pressing anything
OFF_SECONDS = 15        # for the printer to confirm the heat is off
SETTLE_SECONDS = 0.5    # a second press in a hurry must not answer a question nobody has read
STALE_SECONDS = 3       # a click older than this no longer counts
DISK_SECONDS = 0.5      # at most, for the disk to have ABS before the first push

SLIPPING = ("If the feeder hums but the filament does not go in, push it in gently from outside the "
            "lid during the first few feeds. Keep the hood closed. If it goes the wrong way or "
            "still does not move, press \"Stop and turn the heat off\".")
NOT_PULLING = ("If the filament goes the wrong way, or does not move, press \"Stop and turn the "
               "heat off\".")
WHILE_COLD = f"Do this while the nozzle is cold, under {NOZZLE_COOL} °C:"
HOOD_DOWN = ", and keep the hood down until then"
STILL_HOT = "Not yet: the nozzle is still hot"
SENSOR_FIRST = (f"Switch the printer off and let it cool for at least {MINUTES_WHEN_OFF} minutes before you look at it. Do "
                "not heat it again until the sensor is fixed.")
BEFORE = {
    True: f"""{WHILE_COLD}
1. Lift the hood. Make sure there is a clear gap of a few centimetres under the nozzle, \
with nothing in it.
2. Cut the end of the filament at a slant, and straighten the last few centimetres with your \
fingers.
3. Push the filament through the guide in the lid until about 50 mm shows on the inside.
4. Push the end into the feeder on the print head, turning the filament as you push. It can \
stop early, before it reaches the wheel that drives it: keep turning and pushing gently until it \
goes in the whole way.
5. Close the hood fully, and keep it closed until the heat is off.""",
    False: f"""{WHILE_COLD}
1. Lift the hood. Make sure there is a clear gap of a few centimetres under the nozzle, \
with nothing in it.
2. Make sure the filament can slide back out through the guide in the lid without catching.
3. Close the hood fully, and keep it closed until the heat is off.

To change the reel, the nozzle has to cool in between, so it takes a while.""",
}
COOL_FIRST = (f"The nozzle stays hot for a while. Wait until it reads under {NOZZLE_COOL} °C before you "
              "lift the hood")
FINISHED = {
    True: f"The filament is loaded and the heat is off. {COOL_FIRST}, then take away the loose "
          "plastic with tweezers, not your fingers.",
    False: f"The filament is out of the feeder and the heat is off. {COOL_FIRST}, then pull the "
           "filament out through the guide in the lid and put it back in its bag.",
}
POOR = {
    True: "The heat is off. Do not try a hotter nozzle: it will not fix this. "
          f"{COOL_FIRST}. Then take the filament out, cut the end at a slant again and push it "
          "fully into the feeder, turning it as you push. Check that it is not bent or worn, and "
          "can turn freely on its reel. {plastic} should flow easily at {heat_to} °C. If "
          "it still does not, the filament may not be {plastic}, or the nozzle may be blocked.",
    False: "The heat is off. Do not try a hotter nozzle, and do not pull hard. "
           f"{COOL_FIRST}. Then check that nothing is holding the filament.",
}


def not_yet(too_soon):
    """(heading, words) in place of steps that send hands to the nozzle. `too_soon`:
    too_soon_for_hands(HOOD_DOWN)."""
    if too_soon == FIRST_READING:
        return "Reading the temperature", f"{too_soon} This page then shows what to do next."
    if HOOD_DOWN in too_soon:
        return STILL_HOT, f"{too_soon} This page then shows what to do next."
    return "Not yet", f"{too_soon} Keep the hood down. Once it has cooled, this page shows what to do next."


class Run:
    """One loading or unloading. `over` is also read by the printer's thread."""

    def __init__(self, loading):
        self.loading = loading
        self.melt = None                # how it goes for the plastic it began with, whatever comes
        self.over = False
        self.feeds = 0
        self.pushed = 0                 # mm that the printer was told to push in, also if cut short
        self.real = False               # not in practice
        self.good = False               # the person saw that it worked
        self.poor = False               # or that it did not: it may be a jam
        self.name = "Loading" if loading else "Unloading"


def heat_work(run):
    def work(printer):
        chosen = printer.link.gate.material
        if not run.over and (chosen is None or chosen.name != run.melt.plastic):
            raise Refused("The plastic was changed, so nothing was heated.")
        if not run.over:
            # The printer starts with the nozzle fan on, which held one at 182 C.
            printer.link.ask("M107")
        if not run.over:
            printer.link.ask(f"M104 S{run.melt.heat_to}")
    return work


def feed_work(run, goes_in=lambda plastic: None):
    clicked = time.monotonic()

    def work(printer):
        link = printer.link
        if run.over:
            return
        if time.monotonic() - clicked > STALE_SECONDS:
            raise Refused("The printer was busy for too long after your click, so nothing was fed.")
        nozzle = link.temperatures().nozzle
        coldest = max(run.melt.coldest, link.gate.limits.min_nozzle_target)
        if nozzle < coldest:
            raise Refused(f"The nozzle is only at {nozzle} °C. It must be at least {coldest:g} °C "
                          "to move filament, so nothing was fed.")
        link.ask("G92 E0")      # count from here: then it is 5 mm whatever came before
        if run.over:
            return
        if run.loading:
            goes_in(run.melt.plastic)       # before it moves: if anything ends it, some may be in
            if run.over:                    # it may have waited for the disk
                return
            run.pushed += FEED_MM
        try:
            link.ask(f"G1 E{FEED_MM if run.loading else -FEED_MM} F{FEED_SPEED}")
        except Refused:                     # the safety gate did not let it through
            run.pushed = max(0, run.pushed - FEED_MM)
            raise
        # Moves are confirmed before they happen. This is confirmed after.
        link.ask("G4 P1", timeout=FEED_MM / FEED_SPEED * 60 + 8)
        link.ask("G92 E0")
    return work


class FilamentPanel(QGroupBox):
    _finished = Signal(str, object, object)     # step, Run, Future
    job_changed = Signal()              # another step: look at `hot` again
    used = Signal(str, float)           # plastic and mm: once for each loading on a real printer
    jam_wanted = Signal()               # to the page for clearing a jam
    loaded = Signal()                   # plastic came out smoothly, and the heat is off

    CHOOSE, PREPARE, HEATING, READY, FEEDING, ASK, COOLING, ENDED = (
        "choose", "prepare", "heating", "ready", "feeding", "ask", "cooling", "ended")
    HOT = (HEATING, READY, FEEDING, ASK)

    def __init__(self, worker):
        super().__init__("Filament")
        self._worker = worker
        self.run = None
        self._claim = None                  # on the printer, from heating to heat off
        self.step = self.CHOOSE
        self._busy = ""
        self._material = ""
        self._nozzle = None                 # the last reading
        self._deadline = None
        self._ending = ("", "")             # what to say once the heat is off
        self._by_stop = self._waited = self._told = self._following = False
        self._since = 0.0                   # when the answers last became active
        self.keys_off = False               # the window is asking something else

        self._choice = None                 # of the plastic: see take_in()

        self.heading = style.role(QLabel(), "subheading")
        self.words = QLabel()
        self.note = QLabel()
        self.time_left = style.role(QLabel(), "strong")
        self.so_far = QLabel()              # how much has moved
        self.fumes = style.role(QLabel(), "strong")     # just above the button that heats
        self.checked = QCheckBox("I have done all of this, and I will stay with the printer.")
        self.checked.toggled.connect(self._refresh)
        layout = QVBoxLayout(self)
        for label in (self.heading, self.words, self.note, self.time_left, self.so_far,
                      self.fumes):
            label.setWordWrap(True)
            label.setTextFormat(Qt.TextFormat.PlainText)
        # The time left comes before anything that can be longer or shorter, so it stays in one spot.
        for widget in (self.heading, self.time_left, self.words, self.fumes, self.checked,
                       self.so_far):
            layout.addWidget(widget)

        def button(pressed):
            made = QPushButton()
            made.setAutoDefault(False)
            made.clicked.connect(lambda: pressed())
            layout.addWidget(made, 0, Qt.AlignmentFlag.AlignLeft)
            return made
        self.load = button(lambda: self._prepare(True))
        self.unload = button(lambda: self._prepare(False))
        self.heat = button(self._heat)
        self.feed = button(self._feed)
        self.good = button(self._good)
        self.poor = button(self._poor)
        self.leave = button(self._leave_early)
        self.jam = button(self.jam_wanted.emit)
        self.back = button(self._back)
        self.buttons = (self.load, self.unload, self.heat, self.feed, self.good, self.poor,
                        self.leave, self.jam, self.back)
        layout.addWidget(self.note)
        self.keys = []
        for number, answer in enumerate((self.feed, self.good, self.poor), 1):
            style.role(answer, "answer")
            # Not in a field where somebody types, nor with another key, in another place or
            # another window: Qt sees to that. Holding a key down counts once.
            key = QShortcut(QKeySequence(str(number)), self, autoRepeat=False)
            key.activated.connect(lambda answer=answer: self._key(answer))
            self.keys.append(key)
        self.load.setText("Load filament")
        self.unload.setText("Unload filament")
        self.jam.setText(places.JAM)
        style.role(self.heat, "main")

        self._finished.connect(self._job_finished, Qt.ConnectionType.QueuedConnection)
        worker.reading.connect(self._show_reading)
        worker.state_changed.connect(self._show_state)
        worker.busy_changed.connect(self._show_busy)
        worker.material_changed.connect(self._show_material)
        worker.claimed.connect(self._refresh)
        worker.press_first_changed.connect(self._refresh)
        worker.stopping.connect(self._stopping)
        worker.stopped.connect(self._stopped)
        worker.restarted.connect(self._stopping)
        self._look_again = QTimer(self, interval=1000)   # no readings come with the cable out
        self._look_again.timeout.connect(self._refresh)
        self._clock = QTimer(self, interval=200)
        self._clock.timeout.connect(self._tick)
        self._refresh()

    def take_in(self, material):
        """The choice of plastic is part of this page: on top until there is one, then last."""
        self._choice = material
        self._place_choice()

    def _place_choice(self):
        if self._choice is not None:
            self.layout().removeWidget(self._choice)
            self.layout().insertWidget(-1 if self._material else 0, self._choice)
            self._refresh()

    @property
    def settled(self):
        """Whether an answer counts yet. Stopping always does."""
        return time.monotonic() - self._since >= SETTLE_SECONDS

    def _key(self, answer):
        """Exactly what a click on that button does, but only on the question."""
        if (self.step == self.ASK and self.settled and not self.keys_off
                and not self._worker.link.gate.stopped):
            answer.click()

    # ---- the steps, in order ---------------------------------------------
    def _prepare(self, loading):
        if self.step == self.CHOOSE:
            self.run = Run(loading)
            self.checked.setChecked(False)
            # For the nozzle to cool, then a notification says so, once; and with the steps in sight.
            self._waited = self._told = self._following = False
            self._go(self.PREPARE)

    def _heat(self):
        if self.step == self.PREPARE and self.checked.isChecked() and not self._why_not():
            self._claim = self._worker.claim("The filament change")
            if self._claim is None:
                return
            self.run.melt = MELTS[self._material]
            self.run.real = ports.is_real(self._worker.supervisor.port)
            self._go(self.HEATING, self.run.melt.seconds)
            self._submit(heat_work(self.run), "Heating the nozzle")

    def _feed(self):
        """One click, one feed: until it has finished, further clicks do nothing."""
        if (self.step in (self.READY, self.ASK) and not self._busy and self.settled
                and time.monotonic() < self._deadline):     # else the heat is about to go off
            self._go(self.FEEDING, WAIT_SECONDS)
            goes_in = partial(self._worker.plastic_goes_in, wait=DISK_SECONDS)
            self._submit(feed_work(self.run, goes_in), "Moving filament")

    def _good(self):
        if self.step == self.ASK:
            self.run.good = True
            self._leave(f"{self.run.name} finished", FINISHED[self.run.loading])

    def _poor(self):
        if self.step == self.ASK:
            self.run.poor = True
            self._leave(f"{self.run.name} stopped",
                        POOR[self.run.loading].format_map(self.run.melt._asdict()))

    def _leave_early(self):
        if self.step in self.HOT:
            self._leave(f"{self.run.name} stopped", f"You stopped it. The heat is off. {COOL_FIRST}.")

    def _back(self):
        if self.step in (self.PREPARE, self.ENDED):
            self.run = None
            self._go(self.CHOOSE)

    def _leave(self, heading, words):
        """The one way out of the hot steps: heat off, then say how it went."""
        self._is_over()
        self._ending = heading, words
        self._go(self.COOLING, OFF_SECONDS)
        self._watch(self._claim.heat_off())     # let in even if the claim has ended
        self._claim.release()               # once that is done

    # ---- when things go wrong, or somebody walks away ----------------------
    def _job_finished(self, step, run, future):
        if run is not self.run or step != self.step:
            return                      # it belongs to something already left
        if future.cancelled():
            self._handed_over()         # dropped by Stop or closing, which turn the heat off
            return
        problem = future.exception()
        if step == self.COOLING:
            if problem:
                self._stop_instead("The printer did not confirm that the heat is off.")
            else:
                self._go(self.ENDED)
                if run.good and run.loading:
                    self.loaded.emit()
        elif problem:
            self._leave(f"{run.name} stopped",
                        f"{in_plain_words(problem)} The heat is off. {COOL_FIRST}.")
        elif step == self.FEEDING:
            run.feeds += 1
            self._go(self.ASK, WAIT_SECONDS)

    def _tick(self):
        if self._deadline is None:
            return
        if time.monotonic() < self._deadline:
            self._show_time_left()
        elif self.step == self.COOLING:
            self._stop_instead("The printer did not confirm that the heat is off.")
        elif self.step == self.HEATING:
            got = "" if self._nozzle is None else f": it only got to {self._nozzle} °C"
            self._leave(f"{self.run.name} stopped", f"The nozzle took too long to heat up{got}. "
                        f"The heat is off. {COOL_FIRST}. {self.run.melt.again}".strip())
        else:
            self._leave(f"{self.run.name} stopped", "Nobody pressed anything for a while, so the "
                        f"app turned the heat off. {COOL_FIRST}.")

    def _is_over(self):
        was_over, self.run.over = self.run.over, True       # nothing more is pushed in from here on
        if not was_over and self.run.real and self.run.pushed:
            self.used.emit(self.run.melt.plastic, self.run.pushed)

    def _stop_instead(self, reason):
        self._handed_over()
        self._worker.stop_printer(reason)

    def _handed_over(self):
        """Stop, or closing the app, is turning the heat off."""
        self._is_over()
        self._claim.release()
        self._by_stop = True
        self._ending = (f"{self.run.name} stopped", "The app is turning the heat off. The message "
                        "at the top of the window says when it is done."
                        + (f" {GUARD_GONE}" if self._worker.guard_gone else ""))
        self._go(self.ENDED)

    @property
    def under_way(self):
        return self.step not in (self.CHOOSE, self.ENDED)

    @property
    def hot(self):
        """Leaving now would end the job: hideEvent turns the heat off."""
        return self.step in self.HOT

    def hideEvent(self, event):
        super().hideEvent(event)
        if not event.spontaneous():     # really hidden, not just minimised
            self._leave_early()

    # ---- news from the worker ----------------------------------------------
    def _show_reading(self, reading):
        self._nozzle = reading.nozzle
        if self.step in (self.READY, self.FEEDING, self.ASK) \
                and self._worker.link.gate.state.nozzle_target != self.run.melt.heat_to:
            self._leave(f"{self.run.name} stopped", "Something else in the app changed the nozzle's "
                        f"heat, so it has been turned off. {COOL_FIRST}.")
        elif self.step == self.HEATING:
            if self._worker.link.gate.state.nozzle_target == self.run.melt.heat_to \
                    and reading.nozzle >= self.run.melt.hot_enough and not self._busy:
                self._go(self.READY, WAIT_SECONDS)
            else:
                self._refresh(nozzle=reading.nozzle)
        elif self.step in (self.CHOOSE, self.PREPARE):
            self._refresh()

    def _show_state(self, state):
        if state in (L.DISCONNECTED, L.STARTING, L.NOT_ANSWERING):
            self._nozzle = None
        if state == L.DISCONNECTED and self.step in (*self.HOT, self.COOLING):
            # Not left to the watchdog: if "heat off" was lost on the way, the
            # app would believe it had worked.
            self._stop_instead("Lost the connection to the printer.")
        self._refresh()

    def _show_busy(self, doing):
        self._busy = doing
        self._refresh()

    def _show_material(self, name):
        another = name != self._material    # it also comes when the same one is clicked again
        if bool(name) != bool(self._material):
            self._material = name
            self._place_choice()
        self._material = name
        if another and self.step == self.PREPARE:
            self.checked.setChecked(False)      # the card may say something else now
        if self.step in self.HOT and name != self.run.melt.plastic:
            self._leave(f"{self.run.name} stopped",
                        f"The plastic was changed. The heat is off. {COOL_FIRST}.")
        self._refresh()

    def _stopping(self, _):
        if self.step in (*self.HOT, self.COOLING):
            self._handed_over()

    def _stopped(self, result):
        if self.step == self.ENDED and self._by_stop:
            self._ending = self._ending[0], f"{about_guard(result.message)} {self._what_now(result)}".strip()
            # What ended it stays. Until the heat is known to be off, later news counts too.
            self._by_stop = not result.heaters_off
        self._refresh()

    def _what_now(self, result):
        """What to do about the reason, if this page knows more than the watchdog that gave it."""
        if "while it was heating" in result.reason:
            return SENSOR_FIRST
        cool = "nozzle only got to" in result.reason and result.heaters_off
        return self.run.melt.again if cool and self.run and self.run.melt else ""

    # ---- inside --------------------------------------------------------------
    def _submit(self, work, doing):
        self._watch(self._claim.submit(work, doing))

    def _watch(self, future):
        step, run = self.step, self.run
        future.add_done_callback(
            lambda future: self._tell_finished(step, run, future))

    def _tell_finished(self, step, run, future):
        try:
            self._finished.emit(step, run, future)
        except RuntimeError:
            pass                        # the window is already gone

    def _go(self, step, seconds=None):
        if step in (self.CHOOSE, self.COOLING):
            self._by_stop = False
        if self.isVisible() and self.isAncestorOf(self.window().focusWidget()):
            # So that Space presses nothing by accident. Not self: a box passes it to a button.
            self.heading.setFocus()
        self.step, self._since = step, time.monotonic()
        self._deadline = time.monotonic() + seconds if seconds else None
        self._clock.start() if seconds else self._clock.stop()
        self._refresh()
        if step != self.CHOOSE:
            QTimer.singleShot(0, self, self._scroll_into_view)
        self.job_changed.emit()

    def _scroll_into_view(self):
        if not self.isVisible():
            return                      # another place is showing: leave it where it is
        area = self.parentWidget()
        while area is not None and not isinstance(area, QScrollArea):
            area = area.parentWidget()
        if area is not None:
            area.ensureWidgetVisible(self)

    def _why_not(self, too_soon=None):
        """Why heating cannot start now, or "". `too_soon`: _too_soon(), if just asked."""
        link = self._worker.link
        if link.state == L.DISCONNECTED:
            return "Connect to a printer first."
        if link.state != L.READY:
            return "Wait until the printer is ready."
        if self._worker.guard_gone:
            return GUARD_GONE
        if link.gate.stopped:
            return self._worker.press_first
        if self._worker.in_the_way():
            return self._worker.in_the_way()
        locked = proof.why_not_heat(self._worker.supervisor.port, self._worker.limits)
        if locked:
            return locked
        if not self._material:
            return "Choose the plastic first."
        if self._material not in MELTS:
            return f"This app cannot load {self._material} yet."
        if self._busy:
            return "Wait until the printer has finished what it is doing."
        if link.gate.state.heating:
            return "A heater is already on for something else. Finish that first, or press STOP."
        if self.step != self.PREPARE:
            return ""
        return (self._too_soon() if too_soon is None else too_soon) or too_warm(self._nozzle)

    def _too_soon(self):
        """Before the steps that begin with "Lift the hood"."""
        if self.step != self.PREPARE:
            return ""
        why = self._worker.too_soon_for_hands(HOOD_DOWN)
        if (why in (FIRST_READING, NO_READING) and self._following
                and self._worker.link.state in (L.READY, L.NOT_ANSWERING)):
            return ""       # it was cold and nothing has heated it: the hood is up, as the steps say
        self._following = not why
        return why

    def _show_time_left(self):
        left = max(0, int(self._deadline - time.monotonic() + 0.99)) if self._deadline else 0
        clock = f"{left // 60}:{left % 60:02}"
        self.time_left.setVisible(self.step in self.HOT)
        self.time_left.setText(
            f"If it is not hot enough in {clock}, the heat goes off by itself."
            if self.step == self.HEATING else
            f"The heat goes off by itself in {clock}.")

    def _refresh(self, *_, nozzle=None):
        step, loading = self.step, self.run is None or self.run.loading
        too_soon = self._too_soon()
        if bool(too_soon) != self._look_again.isActive():
            self._look_again.start() if too_soon else self._look_again.stop()
        why_not = self._why_not(too_soon) if step in (self.CHOOSE, self.PREPARE) else ""
        left = MOST_FEEDS - self.run.feeds if self.run else MOST_FEEDS
        note, so_far, fumes, shown = "", "", "", []
        going = self.run.melt if self.run and self.run.melt else MELTS.get(self._material)
        if step == self.CHOOSE:
            heading = "Load or unload"
            words = places.not_said_yet(why_not) or (self._choice and self._choice.to_do) or (
                "The app heats the nozzle, moves the filament a little at a time, then turns "
                "the heat off.")
            shown = [self.load, self.unload, self.jam]
        elif step == self.PREPARE:
            heading = "Before loading" if loading else "Before unloading"
            words, note = BEFORE[loading], places.not_said_yet(why_not)
            if too_soon:
                heading, words = not_yet(too_soon)
                note = "" if why_not == too_soon else note
                self._waited = self._waited or too_soon not in (FIRST_READING, NO_READING)   # that is no waiting to cool
            elif self._waited and not self._told and not why_not:
                self._told = True
                notify.tell("The nozzle has cooled",
                            f"You can {'load' if loading else 'unload'} filament now.")
            fumes = plastics.fumes(self._material)
            shown = [self.heat, self.back]
        elif step == self.HEATING:
            heading = f"Heating the nozzle to {going.heat_to} °C"
            words = f"This usually takes {going.takes}. Keep the hood closed."
            if nozzle is None and self.words.text().startswith(words):
                words = self.words.text()       # keep showing the last reading
            elif nozzle is not None:
                words += f" It is at {nozzle} °C."
            shown = [self.leave]
        elif step == self.READY:
            heading = "The nozzle is hot"
            words = (f"The button pushes in about {FEED_MM} mm of filament, slowly. Keep the hood "
                     "closed and watch the nozzle." if loading else
                     f"The button pulls back about {FEED_MM} mm of filament, slowly. Keep the "
                     "hood closed.")
            note = SLIPPING if loading else NOT_PULLING
            shown = [self.feed, self.leave]
        elif step in (self.FEEDING, self.ASK):
            # The same words and buttons while it moves, so that nothing jumps about.
            words = ("Look for a smooth, steady line. Nothing may come at first." if loading
                     else "Pull it gently where it leaves the lid. It is free if it slides easily.")
            if step == self.FEEDING:
                heading = "Pushing filament in" if loading else "Pulling filament back"
                so_far = f"About {FEED_MM} mm. This takes a few seconds."
            else:
                heading = "Is plastic coming out?" if loading else "Is the filament free?"
                so_far = f"{self.run.feeds * FEED_MM} mm so far."
                if left <= 0:
                    so_far += " That is the most the app will do in one go."
            note = SLIPPING if loading else NOT_PULLING
            shown = [self.feed, self.good, self.poor, self.leave]
        elif step == self.COOLING:
            heading = "Turning the heat off"
            words = "Waiting for the printer to confirm it."
        else:
            heading, words = self._ending
            words = self._worker.as_it_is_now(words, "the app stopped here")
            shown = [self.jam, self.back] if self.run.poor else [self.back]

        self.heading.setText(heading)
        self.words.setText(words)
        self.note.setText(note)
        self.note.setVisible(bool(note))
        self.fumes.setText(fumes)
        self.fumes.setVisible(bool(fumes))
        if going:
            self.heat.setText(f"Heat the nozzle to {going.heat_to} °C")
        self.so_far.setText(so_far)
        self.so_far.setVisible(bool(so_far))
        if self._choice is not None:
            self._choice.setVisible(step == self.CHOOSE)
        self.checked.setVisible(step == self.PREPARE and not too_soon)
        self._show_time_left()
        for button in self.buttons:
            button.setVisible(button in shown)
        self.load.setEnabled(not why_not)
        self.unload.setEnabled(not why_not)
        self.jam.setEnabled(not self._worker.in_the_way())
        self.heat.setEnabled(not why_not and self.checked.isChecked())
        can_feed = step in (self.READY, self.ASK) and not self._busy and left > 0
        if can_feed and not self.feed.isEnabled():
            self._since = time.monotonic()
        self.feed.setEnabled(can_feed)
        self.good.setEnabled(step == self.ASK)
        self.poor.setEnabled(step == self.ASK)
        first = step == self.READY
        # Yellow for the one next step. On the question none is, so that no answer is suggested.
        role = "main" if first else "answer"
        if self.feed.property("role") != role:
            style.role(self.feed, role)
            self.feed.style().unpolish(self.feed)
            self.feed.style().polish(self.feed)
        if loading:
            self.feed.setText(f"Push in {FEED_MM} mm" if first else
                              f"1   Not yet: push in {FEED_MM} mm more")
            self.good.setText("2   Yes, smoothly: finish")
            self.poor.setText("3   Badly, or it clicks or curls: stop")
        else:
            self.feed.setText(f"Pull back {FEED_MM} mm" if first else
                              f"1   Not yet: pull back {FEED_MM} mm more")
            self.good.setText("2   Yes, it is free: finish")
            self.poor.setText("3   It is stuck or clicking: stop")
        self.leave.setText("Stop and turn the heat off")
        self.back.setText("Back" if step == self.PREPARE else "OK")


PANEL, ORDER, PLACE = FilamentPanel, 50, places.FILAMENT
