"""Clear a jam: one card at a time, instead of the Filament card. The job itself is JamJob.

First the questions that need no heat (BEFORE), then what the job is doing. While it is hot, leaving
the page ends the job and turns the heat off.

The gate wants a plastic: the one that pushes, which need not be the one that is stuck. It is only lent
for the job. Afterwards the app chooses one only if the person named it, and never ABS by itself: that
would allow more heat than the owner said yes to for a jam. ABS that may be in the nozzle is remembered,
so the Filament page asks before PLA.
"""
import time

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QCheckBox, QGroupBox, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout

from .. import link as L
from .. import notify, places, plastics, ports, style
from ..jam import COLD, PUSH_MM, SETTLE_SECONDS, TEST_FEEDS, TEST_MM, TESTS, JamJob
from ..safety import REHEAT_BELOW, Stopped
from ..worker import GUARD_GONE, about_guard
from .filament import COOL_FIRST, FIRST_READING, HOOD_DOWN, MELTS, NO_READING, SENSOR_FIRST, not_yet

J = JamJob
PLA, ABS, UNKNOWN = "PLA", "ABS", "unknown"

# The cards before the heat
START, REEL, REEL_FIRST, STUCK, COLD_FIRST, BEHIND, FRESH, CHECK = BEFORE = (
    "start", "reel", "reel first", "stuck", "cold first", "behind", "fresh", "check")
HANDS = COLD_FIRST, BEHIND, FRESH, CHECK        # they send hands under the hood, so the nozzle must have cooled
BACK = {REEL: START, REEL_FIRST: REEL, STUCK: REEL, COLD_FIRST: STUCK, BEHIND: COLD_FIRST, FRESH: BEHIND}

HEADINGS = {
    START: "Do not pull the filament",
    REEL: "Is it really a jam?",
    REEL_FIRST: "Put the reel right first",
    STUCK: "Which plastic is stuck?",
    COLD_FIRST: "Look at the feeder while it is cold",
    BEHIND: "Does filament still stick out above the feeder?",
    FRESH: "Push a fresh piece in behind it",
    CHECK: "Before the heat",
}
WORDS = {
    START: ("It can snap inside the print head. The app pushes the stuck piece out instead, a little at a "
            "time. This takes about 20 minutes, and you stay with the printer.{cool}\n\n"
            "The nozzle is set to {nozzle:g} °C, never higher, also for PLA. It stays that hot for "
            "{minutes:g} minutes at the most, then the heat goes off by itself."),
    REEL: ("Look at the reel. If it is empty, knotted or cannot turn, the feeder gets no filament, and that "
           "looks just like a jam."),
    REEL_FIRST: ("Free the filament, or put on another reel. Then use Load filament on this page. If still "
                 "nothing comes out, come back here."),
    STUCK: "The label on the reel says it. If you do not know, the app does as if it is ABS.",
    COLD_FIRST: ("Lift the hood. There is a screw with a spring on top of the feeder. If you have turned it, "
                 "turn it back to where it was. If you never touched it, leave it as it is."),
    BEHIND: "Look just above the feeder on the print head. Do not pull at it.",
    FRESH: ("Cut the end at a slant and push it into the feeder, turning it as you push, until it stops against "
            "the stuck piece. It is going to push that piece out.\n\nWhich plastic is the fresh piece?"),
}
CONNECT = "Connect to a printer first, so that the app can see how hot the nozzle is."
COOL = f"The nozzle is still hot, so it has to cool first, until it is under {COLD} °C."
READY_FOR_HEAT = """1. Make sure there is a clear gap of a few centimetres under the nozzle, with nothing in it.
2. Close the hood fully, and keep it closed until the heat is off.
3. Open a window, and keep pets, birds above all, out of the room."""
OLD_FUMES = ("Old plastic can give off fumes at this heat. If you see smoke or smell something sharp, use the "
             "printer's power switch.")
LATER = "The stuck piece is out. Only the last test is still to do, to see that the nozzle is clear."
STAY = "I have done all of this, and I will stay with the printer."
HUMS = ("If the feeder hums or clicks but the filament does not move, push it in gently from outside the lid. "
        "Keep the hood closed, and never pull.")
OFF = f"The heat is off. {COOL_FIRST}"
ENDS = {        # outcome: (heading, words)
    J.CLEARED: ("The jam is cleared", f"The filament is loaded, and plastic comes out smoothly. {OFF}, then take "
                "away the loose plastic with tweezers, not your fingers."),
    J.NOTHING_CAME: ("Nothing came out", "The app stopped, because more pushing would only grind the filament "
                     f"away. {OFF}."),
    J.NOT_CLEAN: ("It did not get clean", f"Plastic comes out, but old plastic is still in the nozzle. {OFF}."),
    J.POOR: ("The nozzle is not clear yet", f"Something is still in the way in the nozzle. {OFF}."),
    J.LEFT: ("You stopped it", f"{OFF}."),
    J.UNUSED: ("The app stopped", f"Nobody pressed anything for a while, so the app turned the heat off. {COOL_FIRST}."),
    J.TIME_UP: ("The time is up", "The nozzle may not stay this hot for longer, so the app turned the heat off. "
                f"{COOL_FIRST}."),
    J.TOO_SLOW: ("The nozzle did not get hot enough", f"It took too long to heat up. {OFF}."),
    J.PROBLEM: ("The app stopped", f"{{why}} {OFF}."),
}
BY_STOP = "The app is turning the heat off. The message at the top of the window says when it is done."
RESTARTED = "The printer restarted by itself."
WAS_OFF = "The heat was already off."
TEST_LEFT = "The stuck piece is out. Only the last test is still to do."
TRY_LEFT = "You can try once more when the nozzle is cold."
NOT_SURE = ("You were not sure which plastic it was, so no plastic is chosen now. Look at the label on the reel and "
            "choose it on this page.")
SAY_YES = (f"If you choose {PLA}, the app asks whether the {ABS} is out: answer \"Yes\", as what came out last was "
           "the plastic from this reel.")
MAY_BE_ABS = f"It may have been {ABS}, so no plastic is chosen now."
CLEAR_FIRST = "Do not print yet: first clear the nozzle."
SOMEBODY = "Do not print until somebody has cleared the nozzle."        # when the app will not try again
NO_LABEL = "If there is no label, do not print with this reel."
FOUR = "After four pushes."
ABS_STAYS = f"There may still be {ABS} in the nozzle, so {ABS} is now the plastic chosen in the app."


class JamPanel(QGroupBox):
    alone = Signal(bool)                # this card shows, instead of the Filament card
    job_changed = Signal()              # another step: look at `hot` again
    used = Signal(str, float)           # plastic and mm: once for each push on a real printer

    def __init__(self, worker):
        super().__init__(places.JAM)
        self._worker = worker
        self.job = JamJob(worker, self)     # one for as long as the app runs: it counts the tries
        self.card = ""                      # one of BEFORE, or "" while the job says what shows
        self.stuck = self.plastic = ""      # what is stuck, and what pushes it out
        self.fresh = False                  # a new piece pushes, not the reel that got stuck
        self._before = ""                   # the plastic chosen before this page changed it
        self._testing = False               # CHECK is for a last test done later
        self._real = False                  # not in practice, which uses nothing
        self._pushed = 0                    # how many there had been when this one began
        self._shown = None                  # what is on the screen now
        self._since = 0.0                   # since when
        self._question = J.DID_IT_COME      # what a push is followed by
        self._only_pla = False              # nothing else is in the nozzle, as far as the app knows
        self._wanted = ""                   # to be chosen once the job has ended, or ""
        self._waited = self._told = False   # the nozzle has to cool, and a notification said when it had
        self._following = False             # the steps under the hood are in sight
        self._look_again = QTimer(self, interval=1000)  # no readings come with the cable out
        self._look_again.timeout.connect(self._refresh)
        self._stop_words = BY_STOP
        self._reason = ""                   # what stopped the job first. Later stops only say more of the heat
        self._heat_is_off = False           # known, after that
        self.keys_off = False               # the window is asking something else

        self.heading = style.role(QLabel(), "subheading")
        self.time_left = style.role(QLabel(), "strong")
        self.words, self.note, self.so_far = QLabel(), QLabel(), QLabel()
        self.fumes = style.role(QLabel(), "strong")
        self.checked = QCheckBox(STAY)
        self.checked.toggled.connect(self._refresh)
        layout = QVBoxLayout(self)
        # The time left comes before anything that can be longer or shorter, so it stays in one spot.
        for widget in (self.heading, self.time_left, self.words, self.fumes, self.checked, self.so_far):
            layout.addWidget(widget)
        for label in (self.heading, self.time_left, self.words, self.note, self.so_far, self.fumes):
            label.setWordWrap(True)
            label.setTextFormat(Qt.TextFormat.PlainText)
        self.buttons, self._does = [], {}
        for _ in range(4):                  # what they say and do differs from card to card
            button = QPushButton()
            button.setAutoDefault(False)
            button.clicked.connect(lambda _=False, button=button: self._press(button))
            self.buttons.append(button)
            row = QHBoxLayout()
            row.addWidget(button)
            layout.addLayout(row)
            if len(self.buttons) == 2:
                self.beside = QLabel(FOUR)      # why that one is grey
                row.addWidget(self.beside)
            row.addStretch(1)
        layout.addWidget(self.note)
        self.keys = []
        for number in range(3):
            key = QShortcut(QKeySequence(str(number + 1)), self, autoRepeat=False)
            key.activated.connect(lambda number=number: self._key(number))
            self.keys.append(key)

        self.job.changed.connect(self._refresh)
        worker.claimed.connect(self._refresh)
        worker.press_first_changed.connect(self._refresh)
        worker.material_changed.connect(self._show_material)
        worker.state_changed.connect(self._show_state)
        worker.reading.connect(lambda _: self._worker._lent or self._worker.in_the_way() or self._choose_wanted())
        worker.reading.connect(self._show_reading)
        worker.stopped.connect(self._stopped)
        worker.restarted.connect(lambda _: self._stopped(Stopped(RESTARTED, True, "restarted")))
        self.hide()

    # ---- coming and going -------------------------------------------------------
    @property
    def hot(self):
        """Leaving now would end the job: hideEvent turns the heat off."""
        return self.job.hot

    def open(self):
        """Instead of the Filament card. What is going on, or how it ended, is not lost."""
        if not self.card and self.job.step == J.IDLE:
            self.card = START
        self._show()

    def _show(self):
        self.alone.emit(True)
        self.show()
        self._refresh()

    def put_away(self):
        """The Filament card again, unless the job has the printer."""
        if self.job.going_on:
            return
        self._take_back()
        self.card = START if self.job.step == J.ENDED and self.job.what_next != "test" else ""
        had_keys = self.isAncestorOf(self.window().focusWidget())
        self.hide()
        self.alone.emit(False)
        if had_keys:
            self.window().filament.heading.setFocus()       # so that Space presses nothing

    def hideEvent(self, event):
        super().hideEvent(event)
        if not event.spontaneous():     # really hidden, not just minimised
            self.job.leave()
            if self.card == CHECK:      # by the time they are back, it may not be so any more
                self._take_back()
                self._go("" if self._testing else COLD_FIRST)

    def _go(self, card):
        self.card = card
        self.checked.setChecked(False)
        self._refresh()

    # ---- the plastic that pushes ------------------------------------------------
    @property
    def _chosen(self):
        material = self._worker.link.gate.material
        return material.name if material else ""

    @property
    def _abs(self):
        """Whether the app may use it at all: limits.toml says so."""
        material = self._worker.limits.materials.get(ABS)
        return bool(material and material.unlocked)

    def _pushes(self, plastic):
        """To the last card, with that plastic chosen. It says itself if it cannot start."""
        self.plastic, self._before, self._testing = plastic, self._chosen, False
        self._borrow()
        self._go(CHECK)

    def _borrow(self):
        self._wanted = ""
        self._worker.submit(lambda _: self._worker.lend_material(self.plastic, instead=True), "Changing material")

    def _take_back(self):
        """Nothing was heated, so the choice is again what it was."""
        if self.card == CHECK:
            self._worker.take_back_material()
            self._wanted = self._before
            self._choose_wanted()

    def _choose_wanted(self):
        """Until it is so: a Stop or a lost cable drops what was asked. Not only if another one is chosen
        now, as what was lent may be taken back a moment later."""
        if self._wanted:
            self._worker.choose_material(self._wanted)

    @property
    def _pla_is_last(self):
        """ABS does not flow at the heat of the last test for PLA. So once that went well, there is none in
        the way, but only if the person said that what pushed is PLA."""
        return (self.job.outcome == J.CLEARED and self.plastic == PLA and (self.fresh or self.stuck == PLA))

    def _what_stays_chosen(self):
        """After the job. Only what the person named, and not PLA while there may be ABS in the nozzle."""
        if self._pla_is_last:
            return PLA
        if self.stuck == UNKNOWN:
            return ""
        if self.job.outcome == J.CLEARED:
            return self.plastic
        return ABS if self.stuck == ABS else PLA if self._only_pla else ""

    # ---- what is pressed -------------------------------------------------------
    def _press(self, button):
        """The second half of a double click must not answer the next card, which nobody has read.
        While it is hot the job sees to that itself, and stopping always counts."""
        if self.job.hot or time.monotonic() - self._since >= SETTLE_SECONDS:
            self._does[button]()

    def _heat(self):
        if self.card != CHECK or self._why_not() or not self.checked.isChecked():
            return
        (self.job.start_test if self._testing else self.job.start_try)()
        if self.job.going_on:
            self.card = ""
            self._real = ports.is_real(self._worker.supervisor.port)
            if not self._testing:           # remembered for this printer, also after the app was closed
                if self.stuck != PLA or self.plastic != PLA:
                    self._worker.plastic_goes_in(ABS)
                elif self._before == PLA:       # chosen on the Filament page, which asks about ABS first
                    self._worker.plastic_goes_in(PLA)
                self._only_pla = self._worker.last_plastic == PLA   # asked now: not possible without the cable
        self._refresh()

    def _is_stuck(self, plastic):
        self.stuck = plastic
        self._go(COLD_FIRST)

    def _it_sticks_out(self):
        """Then what is stuck is also what pushes."""
        self.fresh = False
        self._pushes(ABS if self.stuck != PLA and self._abs else PLA)

    def _fresh(self, plastic):
        self.fresh = True
        self._pushes(plastic)

    def _test_later(self):
        self._before, self._testing = self._chosen, True
        self._borrow()
        self._go(CHECK)

    def _key(self, number):
        """Exactly what a click on that button does, but only on a question."""
        button = self.buttons[number]
        if (not self.card and self.job.step in (J.DID_IT_COME, J.IS_IT_CLEAN, J.IS_IT_SMOOTH)
                and self.job.settled and not self.keys_off and not self._worker.link.gate.stopped
                and button.property("role") == "answer"):
            button.click()

    # ---- news ------------------------------------------------------------------
    def _show_material(self, name):
        if name and not self._worker._lent:     # really chosen. What is only lent goes away again
            self._wanted = ""               # from now on it is up to the person
        self._refresh()

    def _show_reading(self, reading):
        if self.card:
            self._refresh()

    def _show_state(self, state):
        if state == L.READY:
            self._choose_wanted()
            if self.card == CHECK and self._chosen != self.plastic:
                self._borrow()
        self._refresh()

    def _stopped(self, result):
        """Only if it was this job that the Stop ended. Until the heat is off, later news counts too."""
        if self.job.outcome == J.STOPPED and not self._heat_is_off:
            self._reason, self._heat_is_off = self._reason or result.reason, result.heaters_off
            more = SENSOR_FIRST if "while it was heating" in self._reason else ""
            words = f"{about_guard(Stopped(self._reason, result.heaters_off, result.how).message)} {more}".strip()
            self._stop_words = words if result.heaters_off else f"{BY_STOP} {words}"
        self._choose_wanted()
        self._refresh()

    def _count(self, step, before):
        """What a push has used, also if it was cut short: rather a few mm too much than too little.
        Nobody knows from which spool a plastic is that nobody knows."""
        if before in (J.PUSHING, J.TEST_PUSHING):
            nothing_moved = step not in (J.TURNING_OFF, J.ENDED) and self.job.pushes == self._pushed    # too cool
            if self._real and not nothing_moved and (self.fresh or self.stuck != UNKNOWN):
                self.used.emit(self.plastic, TEST_MM if before == J.TEST_PUSHING else PUSH_MM)
        self._pushed = self.job.pushes

    def _news(self, step, before):
        """The job is at another step."""
        self._count(step, before)
        if step in (J.READY, J.IS_IT_CLEAN):
            self._question = J.IS_IT_CLEAN if step == J.IS_IT_CLEAN else J.DID_IT_COME
        elif step in (J.HEATING, J.TEST_HEATING):
            self._stop_words, self._reason, self._heat_is_off = BY_STOP, "", False
        elif step == J.ENDED:
            if self.job.outcome == J.STOPPED:
                self._reason = self.job.why
                if self._worker.guard_gone:
                    self._stop_words = f"{BY_STOP} {GUARD_GONE}"
                elif self._reason and before in (J.COOLING, J.TEST_NEXT):   # nothing to turn off, so no Stop
                    self._stop_words, self._heat_is_off = f"{self._reason} {WAS_OFF}", True
            if self._pla_is_last:
                self._worker.came_clean(PLA)
            self._worker.take_back_material()
            self._wanted = self._what_stays_chosen()
            self._choose_wanted()

    # ---- what shows ---------------------------------------------------------------
    def _too_soon(self):
        """Why the steps under the hood have to wait, or ""."""
        if self.card not in HANDS:
            return ""
        why = self._worker.too_soon_for_hands(HOOD_DOWN)
        if (why in (FIRST_READING, NO_READING) and self._following
                and self._worker.link.state in (L.READY, L.NOT_ANSWERING)):
            return ""       # it was cold and nothing has heated it: the hood is up, as the steps say
        self._following = not why
        return why

    def _follow_cooling(self):
        """On every card, also before this page was opened."""
        if self.card not in HANDS:
            self._following = self._told = False
        waited, why = self._waited, self._worker.too_soon_for_hands(HOOD_DOWN)
        self._waited = bool(why) and (waited or why not in (FIRST_READING, NO_READING))    # no waiting to cool
        looks = self._waited or why == FIRST_READING
        if looks != self._look_again.isActive():
            self._look_again.start() if looks else self._look_again.stop()
        if waited and not self._waited and not self._told and self.card in HANDS:
            self._told = True               # once: the last degree can go up and down
            notify.tell("The nozzle has cooled", "You can go on clearing the jam now.")

    def _if_cold(self, does):
        """Asked again at the press."""
        return lambda: self._refresh() if self._too_soon() else does()

    def _why_not(self):
        """Why this card cannot go on, or ""."""
        nozzle, too_soon = self.job.nozzle, self._too_soon()
        if too_soon:
            return too_soon
        if self.card == CHECK:
            why = self.job.why_no_test() if self._testing else self.job.why_no_try()
            return why or ("" if self._chosen == self.plastic else f"{self.plastic} is not chosen in the app yet.")
        if self._worker.in_the_way():
            return self._worker.in_the_way()
        if self.card != COLD_FIRST:
            return ""
        if self._worker.link.state == L.DISCONNECTED:
            return CONNECT
        if nozzle is None:
            return "Wait until the app has read the nozzle's temperature."
        return f"The nozzle is still at {nozzle} °C. Wait until it is under {COLD} °C." if nozzle >= COLD else ""

    def _card_before(self):
        """(heading, words, fumes, note, buttons) of a card without heat. A button: (words, what it does,
        role, whether it can be pressed)."""
        card, why = self.card, self._why_not()
        rules, free = self._worker.limits.jam, not why
        back = ("Back", lambda: self._go(BACK[card]), "", True)
        if card == START and self.job.step == J.ENDED and not self.job.what_next and self.job.tries:
            return (HEADINGS[START], self.job.why_no_try(), "", "", [("Back", self.put_away, "", True)])
        buttons = {
            START: [("Go on", lambda: self._go(REEL), "main", free), ("Back", self.put_away, "", True)],
            REEL: [("The reel is fine", lambda: self._go(STUCK), "", free),
                   ("It is the reel", lambda: self._go(REEL_FIRST), "", True), back],
            REEL_FIRST: [("Back to Filament", self.put_away, "main", True), back],
            STUCK: [(PLA, lambda: self._is_stuck(PLA), "", free), (ABS, lambda: self._is_stuck(ABS), "", free),
                    ("I don't know", lambda: self._is_stuck(UNKNOWN), "", free), back],
            COLD_FIRST: [("Go on", lambda: self._go(BEHIND), "main", free), back],
            BEHIND: [("Yes, it sticks out", self._it_sticks_out, "", free),
                     ("No, it broke off inside", lambda: self._go(FRESH), "", free), back],
            FRESH: [(PLA, lambda: self._fresh(PLA), "", free), (ABS, lambda: self._fresh(ABS), "", free), back],
        }
        if card != CHECK:
            shown = [each for each in buttons[card] if each[0] != ABS or self._abs]
            words = WORDS[card].format_map({**rules, "cool": self._cool_first()}) if card == START else WORDS[card]
            if card in HANDS:
                shown = [each if each is back else (each[0], self._if_cold(each[1]), *each[2:]) for each in shown]
            return self._or_wait(HEADINGS[card], words, "", why, shown)
        to = TESTS[self.plastic].heat_to if self._testing else rules["nozzle"]

        def go_back():
            self._take_back()
            self._go("" if self._testing else BEHIND)
        abs_there = ABS in (self.plastic, self.stuck) or self.stuck == UNKNOWN
        return self._or_wait("The last test" if self._testing else HEADINGS[CHECK],
                             f"{LATER}\n\n{READY_FOR_HEAT}" if self._testing else READY_FOR_HEAT,
                             plastics.fumes(ABS) if abs_there else OLD_FUMES, why,
                             [(f"Heat the nozzle to {to:g} °C", self._heat, "main", free and self.checked.isChecked()),
                              ("Back", go_back, "", True)])

    def _cool_first(self):
        """On the first card, as most people come from a loading that did not work."""
        why = self._worker.too_soon_for_hands(HOOD_DOWN)
        words = COOL if HOOD_DOWN in why else NO_READING if self._waited and why == NO_READING else ""
        return f"\n\n{words}" if words else ""

    def _or_wait(self, heading, words, fumes, why, buttons):
        """The card, but no steps to do while the nozzle still has to cool. The same buttons, all grey but
        "Back", so that nothing moves under a finger."""
        too_soon = self._too_soon()
        if too_soon:
            note = CONNECT if self._worker.link.state == L.DISCONNECTED else ""
            return *not_yet(too_soon), "", note, buttons
        return heading, words, fumes, places.not_said_yet(why), buttons

    def _card_of_job(self):
        """(heading, words, so far, note, buttons) of what the job is doing."""
        job, step = self.job, self.job.step
        nozzle = "" if job.nozzle is None else f" It is at {job.nozzle} °C."
        stop = ("Stop and turn the heat off", job.leave, "", True)
        if step in (J.HEATING, J.TEST_HEATING):
            testing = step == J.TEST_HEATING
            to = TESTS[self.plastic].heat_to if testing else self._worker.limits.jam["nozzle"]
            takes = MELTS[self.plastic if testing else ABS].takes
            return (f"Heating the nozzle to {to:g} °C", f"This usually takes {takes}. Keep the hood closed.{nozzle}",
                    "", "", [stop])
        if step == J.READY:
            return ("The nozzle is hot", f"The button pushes the filament down about {PUSH_MM} mm, slowly. Keep the "
                    "hood closed and watch the nozzle.", "", self._too_cool() or HUMS,
                    [(f"Push {PUSH_MM} mm", job.push, "main", job.can_push), stop])
        if step == J.TEST_READY:
            return ("The last test", f"Push four times, {TEST_MM} mm each. Watch whether plastic comes out in a "
                    "smooth, steady line.", "", self._too_cool(),
                    [(f"Push {TEST_MM} mm", job.push, "main", job.can_push), stop])
        if step == J.TURNING_OFF:
            return "Turning the heat off", "Waiting for the printer to confirm it.", "", "", []
        if step == J.COOLING:
            return ("Cooling down before the last test", f"It runs clean now, and the heat is off. The last test is at "
                    f"{TESTS[self.plastic].heat_to} °C, and before that the nozzle has to be under {REHEAT_BELOW} °C. "
                    f"That takes about 4 minutes. Keep the hood closed.{nozzle}", "", "",
                    [("Stop here", job.leave, "", True)])
        if step == J.TEST_NEXT:
            why = job.why_no_test()
            return ("Ready for the last test", "The nozzle is cool enough. The test shows whether plastic flows as it "
                    "does in a print. Keep the hood closed and stay with the printer.", "", why,
                    [(f"Heat the nozzle to {TESTS[self.plastic].heat_to} °C", job.start_test, "main", not why),
                     ("Stop here", job.leave, "", True)])
        if step == J.ENDED:
            return self._ended()
        # The same words and buttons while it moves, so that nothing jumps about.
        moving = step in (J.PUSHING, J.TEST_PUSHING)
        left, can = job.pushes_left, not moving
        if step in (J.TEST_PUSHING, J.IS_IT_SMOOTH):
            return ("Pushing filament in" if moving else "Is it a smooth, steady line?",
                    "It should come out evenly, straight down, and in one colour.",
                    f"Push {TEST_FEEDS - left} of {TEST_FEEDS} is done." if not moving else
                    f"About {TEST_MM} mm. This takes a few seconds.", self._too_cool() if left else "",
                    [(f"1   So far, yes: push {TEST_MM} mm more", job.push, "answer", job.can_push),
                     ("2   Yes, all of it: finish", job.it_is_smooth, "answer", can and not left),
                     ("3   No, or it clicks or curls: stop", job.it_is_poor, "answer", can), stop])
        first = self._question == J.DID_IT_COME
        so_far = (f"About {PUSH_MM} mm. This takes a few seconds." if moving else
                  f"{left} more push{'' if left == 1 else 'es'} at the most." if left else
                  "That was the last push of this try.")
        if first:
            return ("Pushing filament in" if moving else "Did anything come out of the nozzle?",
                    "Any colour counts. Dark or black plastic is normal. Often nothing comes at first.",
                    so_far, self._too_cool() or HUMS,
                    [(f"1   Nothing yet: push {PUSH_MM} mm more" if left or moving else "1   Still nothing: stop",
                      job.push, "answer", job.can_push), ("2   Yes, something came out", job.it_came, "answer", can), stop])
        return ("Pushing filament in" if moving else "Does it run clean now?",
                "It moves. Go on until what comes out has the colour of your filament, without dark bits.",
                so_far, self._too_cool(),
                [(f"1   Not yet: push {PUSH_MM} mm more" if left or moving else "1   Still not clean: stop",
                  job.push, "answer", job.can_push), ("2   Yes, it is clean", job.it_is_clean, "answer", can), stop])

    @property
    def _no_more_time(self):
        """The minutes of the whole try end first, so pressing gives no more time."""
        ends, unused = self.job._try_ends, self.job._deadline
        return ends is not None and (unused is None or ends < unused)

    def _too_cool(self):
        job = self.job
        if job.nozzle is None or job.nozzle >= job.coldest or not job.pushes_left:
            return ""
        return f"The nozzle is at {job.nozzle} °C, a little too cool to push. Wait until it is at {job.coldest} °C."

    def _ended(self):
        job, buttons = self.job, []
        if job.outcome == J.STOPPED:
            heading = "The app stopped"
            words = self._worker.as_it_is_now(self._stop_words, "the app stopped here")
        else:
            heading, words = ENDS[job.outcome]
            words = words.format(why=job.why)
        next_ = job.what_next
        more = TEST_LEFT if next_ == "test" else TRY_LEFT if next_ == "try" else ""
        if not next_ and job.outcome != J.CLEARED:
            more = job.why_no_try()             # after two tries: ask somebody
        stays = self._what_stays_chosen()
        may_be = f"{MAY_BE_ABS} {CLEAR_FIRST if next_ else SOMEBODY}"
        if self._pla_is_last:
            pass
        elif self.stuck == UNKNOWN and job.outcome == J.CLEARED:
            more = " ".join((NOT_SURE, *(() if self.fresh else (SAY_YES,)), NO_LABEL))
        elif not stays:
            more = "\n\n".join(filter(None, (more, f"{may_be} {NO_LABEL}" if self.stuck == UNKNOWN else may_be)))
        elif stays == ABS and self.plastic == PLA:
            more = f"{more} {ABS_STAYS}".strip()
        if next_ == "test":
            buttons.append(("Do the last test", self._test_later, "main", True))
        elif next_ == "try":
            buttons.append(("Try once more", lambda: self._go(COLD_FIRST), "", True))
        return heading, "\n\n".join(filter(None, (words, more))), "", "", [*buttons, ("OK", self.put_away, "", True)]

    def _refresh(self, *_):
        self._follow_cooling()
        now = self.card or self.job.step
        another = now != self._shown
        if another:
            self._changed(now)
        if not self.card and self.job.step == J.IDLE:
            return                              # nothing of this page has been opened yet
        if self.card:
            heading, words, fumes, note, buttons = self._card_before()
            so_far = ""
        else:
            heading, words, so_far, note, buttons = self._card_of_job()
            fumes = ""
        for label, text in ((self.heading, heading), (self.words, words), (self.fumes, fumes),
                            (self.so_far, so_far), (self.note, note)):
            label.setText(text)
            label.setVisible(bool(text))
        ticks = self.card == CHECK and not self._too_soon()
        if not ticks and self.checked.isChecked():
            self.checked.setChecked(False)      # what they did under the hood may not be so any more
        self.checked.setVisible(ticks)
        left = self.job.seconds_left
        self.time_left.setVisible(left is not None and not self.card)
        clock = "" if left is None else f"{left // 60}:{left % 60:02}"
        self.time_left.setText(f"If it is not hot enough in {clock}, the heat goes off by itself."
                               if self.job.step in (J.HEATING, J.TEST_HEATING) else
                               f"The heat goes off by itself in {clock}" + (
                                   ", as the nozzle may not stay this hot for longer." if self._no_more_time else "."))
        self.beside.setVisible(not self.card and self.job.step in (J.TEST_PUSHING, J.IS_IT_SMOOTH)
                               and self.job.pushes_left > 0)
        for button, (text, does, role, can) in zip(self.buttons, buttons, strict=False):
            self._does[button] = does
            button.setText(text)
            style.change_role(button, role)
            button.setEnabled(can)
        for number, button in enumerate(self.buttons):
            button.setVisible(number < len(buttons))
        if another:
            self.job_changed.emit()

    def _changed(self, now):
        """Another card: the keyboard goes where Space presses nothing, and the card is in sight."""
        if self.isVisible() and self.isAncestorOf(self.window().focusWidget()):
            self.heading.setFocus()
        before, self._shown, self._since = self._shown, now, time.monotonic()
        if not self.card:
            self._news(self.job.step, before)
        QTimer.singleShot(0, self, self._scroll_into_view)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if time.monotonic() - self._since < SETTLE_SECONDS:     # a new card, which only now has its size
            QTimer.singleShot(0, self, self._scroll_into_view)

    def _scroll_into_view(self):
        area = self.parentWidget()
        while area is not None and not isinstance(area, QScrollArea):
            area = area.parentWidget()
        if area is not None and self.isVisible():
            area.widget().layout().activate()       # the card has only just got its size
            area.ensureWidgetVisible(self)
            last = [each for each in self.buttons if not each.isHidden()][-1:]
            if last:                                # rather than the title, if there is no room for both
                area.ensureWidgetVisible(last[0], 0, 6)


PANEL, ORDER, PLACE = JamPanel, 55, places.FILAMENT
