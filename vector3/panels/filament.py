"""Loading and unloading filament, one small step at a time.

Heat is on only between pressing "Heat the nozzle" and the last step. Every way
out of that goes through _leave(), which turns it off and checks that it did.
If that fails, or the cable comes out, the app's own Stop takes over.
"""
import time

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (QCheckBox, QGroupBox, QLabel, QPushButton, QScrollArea,
                               QVBoxLayout)

from .. import link as L
from .. import places, proof, style
from ..gate import Refused
from ..safety import too_warm
from ..worker import GUARD_GONE, about_guard, in_plain_words

PLASTIC = "PLA"         # 190 C is too cool for anything else
HEAT_TO = 190
HOT_ENOUGH = HEAT_TO - 3    # the watchdog calls this "reached" too
COLDEST_FEED = 180      # measured just before each feed, not just asked for
FEED_MM = 5
FEED_SPEED = 60         # mm a minute: slow, so each feed takes about 5 seconds
MOST_FEEDS = 20         # 100 mm. A guess: the real distance is not measured yet
HEATING_SECONDS = 240   # one real nozzle took about 90
WAIT_SECONDS = 180      # hot, with nobody pressing anything
OFF_SECONDS = 15        # for the printer to confirm the heat is off
STALE_SECONDS = 3       # a click older than this no longer counts

SLIPPING = ("If the feeder hums but the filament does not go in, push it in gently from outside the "
            "lid during the first few feeds. Keep the hood closed. If it goes the wrong way or "
            "still does not move, press \"Stop and turn the heat off\".")
NOT_PULLING = ("If the filament goes the wrong way, or does not move, press \"Stop and turn the "
               "heat off\".")
BEFORE = {
    True: """Do this while the nozzle is cold:
1. Lift the hood. Make sure there is a clear gap of a few centimetres under the nozzle, \
with nothing in it.
2. Cut the end of the filament at a slant, and straighten the last few centimetres with your \
fingers.
3. Push the filament through the guide in the lid until about 50 mm shows on the inside.
4. Push the end into the feeder on the print head, turning the filament as you push. It can \
stop early, before it reaches the wheel that drives it: keep turning and pushing gently until it \
goes in the whole way.
5. Close the hood fully, and keep it closed until the heat is off.""",
    False: """Do this while the nozzle is cold:
1. Lift the hood. Make sure there is a clear gap of a few centimetres under the nozzle, \
with nothing in it.
2. Make sure the filament can slide back out through the guide in the lid without catching.
3. Close the hood fully, and keep it closed until the heat is off.""",
}
COOL_FIRST = "The nozzle stays hot for a while. Wait until it reads under 50 °C before you lift the hood"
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
          "can turn freely on its reel. PLA should flow easily at 190 °C. If "
          "it still does not, the filament may not be PLA, or the nozzle may be blocked.",
    False: "The heat is off. Do not try a hotter nozzle, and do not pull hard. "
           f"{COOL_FIRST}. Then check that nothing is holding the filament.",
}


class Run:
    """One loading or unloading. `over` is also read by the printer's thread."""

    def __init__(self, loading):
        self.loading = loading
        self.over = False
        self.feeds = 0
        self.good = False               # the person saw that it worked
        self.name = "Loading" if loading else "Unloading"


def heat_work(run):
    def work(printer):
        if not run.over:
            # The printer starts with the nozzle fan on, which held one at 182 C.
            printer.link.ask("M107")
        if not run.over:
            printer.link.ask(f"M104 S{HEAT_TO}")
    return work


def feed_work(run):
    clicked = time.monotonic()

    def work(printer):
        link = printer.link
        if run.over:
            return
        if time.monotonic() - clicked > STALE_SECONDS:
            raise Refused("The printer was busy for too long after your click, so nothing was fed.")
        nozzle = link.temperatures().nozzle
        coldest = max(COLDEST_FEED, link.gate.limits.min_nozzle_target)
        if nozzle < coldest:
            raise Refused(f"The nozzle is only at {nozzle} °C. It must be at least {coldest:g} °C "
                          "to move filament, so nothing was fed.")
        link.ask("G92 E0")      # count from here: then it is 5 mm whatever came before
        if run.over:
            return
        link.ask(f"G1 E{FEED_MM if run.loading else -FEED_MM} F{FEED_SPEED}")
        # Moves are confirmed before they happen. This is confirmed after.
        link.ask("G4 P1", timeout=FEED_MM / FEED_SPEED * 60 + 8)
        link.ask("G92 E0")
    return work


class FilamentPanel(QGroupBox):
    _finished = Signal(str, object, object)     # step, Run, Future
    job_changed = Signal()              # another step: look at `hot` again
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
        self._by_stop = False

        self.heading = style.role(QLabel(), "subheading")
        self.words = QLabel()
        self.note = QLabel()
        self.time_left = QLabel()
        self.checked = QCheckBox("I have done all of this, and I will stay with the printer.")
        self.checked.toggled.connect(self._refresh)
        layout = QVBoxLayout(self)
        for label in (self.heading, self.words, self.note, self.time_left):
            label.setWordWrap(True)
            label.setTextFormat(Qt.TextFormat.PlainText)
        for widget in (self.heading, self.words, self.note, self.checked, self.time_left):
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
        self.good = button(self._good)
        self.feed = button(self._feed)
        self.poor = button(self._poor)
        self.leave = button(self._leave_early)
        self.back = button(self._back)
        self.buttons = (self.load, self.unload, self.heat, self.good, self.feed, self.poor,
                        self.leave, self.back)
        self.load.setText("Load filament")
        self.unload.setText("Unload filament")
        style.role(self.heat, "main")
        self.heat.setText(f"Heat the nozzle to {HEAT_TO} °C")

        self._finished.connect(self._job_finished, Qt.ConnectionType.QueuedConnection)
        worker.reading.connect(self._show_reading)
        worker.state_changed.connect(self._show_state)
        worker.busy_changed.connect(self._show_busy)
        worker.material_changed.connect(self._show_material)
        worker.claimed.connect(self._refresh)
        worker.stopping.connect(self._stopping)
        worker.stopped.connect(self._stopped)
        worker.restarted.connect(self._stopping)
        self._clock = QTimer(self, interval=200)
        self._clock.timeout.connect(self._tick)
        self._refresh()

    # ---- the steps, in order ---------------------------------------------
    def _prepare(self, loading):
        if self.step == self.CHOOSE:
            self.run = Run(loading)
            self.checked.setChecked(False)
            self._go(self.PREPARE)

    def _heat(self):
        if self.step == self.PREPARE and self.checked.isChecked() and not self._why_not():
            self._claim = self._worker.claim("The filament change")
            if self._claim is None:
                return
            self._go(self.HEATING, HEATING_SECONDS)
            self._submit(heat_work(self.run), "Heating the nozzle")

    def _feed(self):
        """One click, one feed: until it has finished, further clicks do nothing."""
        if self.step in (self.READY, self.ASK) and not self._busy:
            self._go(self.FEEDING, WAIT_SECONDS)
            self._submit(feed_work(self.run), "Moving filament")

    def _good(self):
        if self.step == self.ASK:
            self.run.good = True
            self._leave(f"{self.run.name} finished", FINISHED[self.run.loading])

    def _poor(self):
        if self.step == self.ASK:
            self._leave(f"{self.run.name} stopped", POOR[self.run.loading])

    def _leave_early(self):
        if self.step in self.HOT:
            self._leave(f"{self.run.name} stopped", f"You stopped it. The heat is off. {COOL_FIRST}.")

    def _back(self):
        if self.step in (self.PREPARE, self.ENDED):
            self.run = None
            self._go(self.CHOOSE)

    def _leave(self, heading, words):
        """The one way out of the hot steps: heat off, then say how it went."""
        self.run.over = True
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
            self._leave(f"{self.run.name} stopped", "The nozzle took too long to heat up. The heat "
                        f"is off. {COOL_FIRST}.")
        else:
            self._leave(f"{self.run.name} stopped", "Nobody pressed anything for a while, so the "
                        f"app turned the heat off. {COOL_FIRST}.")

    def _stop_instead(self, reason):
        self._handed_over()
        self._worker.stop_printer(reason)

    def _handed_over(self):
        """Stop, or closing the app, is turning the heat off."""
        self.run.over = True
        self._claim.release()
        self._by_stop = True
        self._ending = (f"{self.run.name} stopped", "The app is turning the heat off. The message "
                        "at the top of the window says when it is done."
                        + (f" {GUARD_GONE}" if self._worker.guard_gone else ""))
        self._go(self.ENDED)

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
                and self._worker.link.gate.state.nozzle_target != HEAT_TO:
            self._leave(f"{self.run.name} stopped", "Something else in the app changed the nozzle's "
                        f"heat, so it has been turned off. {COOL_FIRST}.")
        elif self.step == self.HEATING:
            if self._worker.link.gate.state.nozzle_target == HEAT_TO \
                    and reading.nozzle >= HOT_ENOUGH and not self._busy:
                self._go(self.READY, WAIT_SECONDS)
            else:
                self._refresh(nozzle=reading.nozzle)
        elif self.step in (self.CHOOSE, self.PREPARE):
            self._refresh()

    def _show_state(self, state):
        if state in (L.DISCONNECTED, L.STARTING):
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
        self._material = name
        if name != PLASTIC and self.step in self.HOT:
            self._leave(f"{self.run.name} stopped",
                        f"The material was changed. The heat is off. {COOL_FIRST}.")
        self._refresh()

    def _stopping(self, _):
        if self.step in (*self.HOT, self.COOLING):
            self._handed_over()

    def _stopped(self, result):
        if self.step == self.ENDED and self._by_stop:
            self._ending = self._ending[0], about_guard(result.message)
            # What ended it stays. Until the heat is known to be off, later news counts too.
            self._by_stop = not result.heaters_off
        self._refresh()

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
        self.step = step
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

    def _why_not(self):
        """Why heating cannot start now, or ""."""
        link = self._worker.link
        if link.state == L.DISCONNECTED:
            return "Connect to a printer first."
        if link.state != L.READY:
            return "Wait until the printer is ready."
        if self._worker.guard_gone:
            return GUARD_GONE
        if link.gate.stopped:
            return "Press Carry on at the top of the window first."
        if self._worker.in_the_way():
            return self._worker.in_the_way()
        locked = proof.why_not_heat(self._worker.supervisor.port, self._worker.limits)
        if locked:
            return locked
        if self._material != PLASTIC:
            return f"Choose {PLASTIC} under Material first. Only {PLASTIC} can be loaded for now."
        if self._busy:
            return "Wait until the printer has finished what it is doing."
        if link.gate.state.heating:
            return "A heater is already on for something else. Finish that first, or press STOP."
        return too_warm(self._nozzle) if self.step == self.PREPARE else ""

    def _show_time_left(self):
        left = max(0, int(self._deadline - time.monotonic() + 0.99)) if self._deadline else 0
        clock = f"{left // 60}:{left % 60:02}"
        self.time_left.setVisible(self.step in self.HOT)
        self.time_left.setText(
            f"If it is not hot enough in {clock}, the heat goes off by itself."
            if self.step == self.HEATING else
            f"The heat goes off by itself in {clock} if you do not press anything.")

    def _refresh(self, *_, nozzle=None):
        step, loading = self.step, self.run is None or self.run.loading
        why_not = self._why_not() if step in (self.CHOOSE, self.PREPARE) else ""
        left = MOST_FEEDS - self.run.feeds if self.run else MOST_FEEDS
        note, shown = "", []
        if step == self.CHOOSE:
            heading = "Load or unload"
            words = places.not_said_yet(why_not) or ("The app heats the nozzle, moves the filament a little at a time, "
                                "then turns the heat off.")
            shown = [self.load, self.unload]
        elif step == self.PREPARE:
            heading = "Before loading" if loading else "Before unloading"
            words, note = BEFORE[loading], places.not_said_yet(why_not)
            shown = [self.heat, self.back]
        elif step == self.HEATING:
            heading = f"Heating the nozzle to {HEAT_TO} °C"
            words = "This usually takes about a minute and a half. Keep the hood closed."
            if nozzle is None and self.words.text().startswith(words):
                words = self.words.text()       # keep showing the last reading
            elif nozzle is not None:
                words += f" It is at {nozzle} °C."
            shown = [self.leave]
        elif step == self.READY:
            heading = "The nozzle is hot"
            words = (f"Press the button to push in about {FEED_MM} mm of filament. Keep the hood "
                     "closed and watch the nozzle." if loading else
                     f"Press the button to pull back about {FEED_MM} mm of filament. Keep the "
                     "hood closed.")
            note = SLIPPING if loading else NOT_PULLING
            shown = [self.feed, self.leave]
        elif step == self.FEEDING:
            heading = "Pushing filament in" if loading else "Pulling filament back"
            words = f"About {FEED_MM} mm, slowly. This takes a few seconds."
            note = SLIPPING if loading else NOT_PULLING
            # The same buttons, greyed out, so that they do not jump about.
            shown = ([self.good, self.feed, self.poor, self.leave] if self.run.feeds else
                     [self.feed, self.leave])
        elif step == self.ASK:
            heading = "Is plastic coming out?" if loading else "Is the filament free?"
            words = ("It should come out of the nozzle in a smooth, steady line. Nothing may come "
                     "out at first." if loading else
                     "Pull it gently where it leaves the lid. It is free if it slides easily.")
            words += f" Asked to move so far: {self.run.feeds * FEED_MM} mm."
            if left <= 0:
                words += " That is the most the app will do in one go."
            note = SLIPPING if loading else NOT_PULLING
            shown = [self.good, self.feed, self.poor, self.leave]
        elif step == self.COOLING:
            heading = "Turning the heat off"
            words = "Waiting for the printer to confirm it."
        else:
            heading, words = self._ending
            words = self._worker.as_it_is_now(words, "the app stopped here")
            shown = [self.back]

        self.heading.setText(heading)
        self.words.setText(words)
        self.note.setText(note)
        self.note.setVisible(bool(note))
        self.checked.setVisible(step == self.PREPARE)
        self._show_time_left()
        for button in self.buttons:
            button.setVisible(button in shown)
        self.load.setEnabled(not why_not)
        self.unload.setEnabled(not why_not)
        self.heat.setEnabled(not why_not and self.checked.isChecked())
        self.feed.setEnabled(step in (self.READY, self.ASK) and not self._busy and left > 0)
        self.good.setEnabled(step == self.ASK)
        self.poor.setEnabled(step == self.ASK)
        first = not (self.run and self.run.feeds)
        if loading:
            self.good.setText("Yes, smoothly: finish")
            self.feed.setText(f"Push in {FEED_MM} mm" if first else
                              f"Not yet: push in {FEED_MM} mm more")
            self.poor.setText("Only a little, or it clicks or curls: stop")
        else:
            self.good.setText("Yes, it is free: finish")
            self.feed.setText(f"Pull back {FEED_MM} mm" if first else
                              f"Not yet: pull back {FEED_MM} mm more")
            self.poor.setText("It is stuck or clicking: stop")
        self.leave.setText("Stop and turn the heat off")
        self.back.setText("Back" if step == self.PREPARE else "OK")


PANEL, ORDER, PLACE = FilamentPanel, 50, places.FILAMENT
