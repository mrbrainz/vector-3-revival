"""The guided paper test and levelling, one card at a time. The steps are worked out in
../paper_test.py and ../levelling.py.

Each question has cards that say what to do, and then one with the answers. Turning a card sends
nothing: only an answer moves the bed. The keys 1, 2 and 3 press the answers, and space Next.
"""
import time
from typing import NamedTuple

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (QGridLayout, QGroupBox, QHBoxLayout, QLabel, QPushButton, QScrollArea,
                               QVBoxLayout, QWidget)

from .. import bed_height, places, ports, style
from .. import link as L
from ..cooling import HANDS_MINUTES
from ..levelling import CORNERS, Levelling
from ..paper_test import (DRAGS, LOOSE, POINTS, STUCK, UNEVEN, GiveUp, PaperTest, nudge, save)
from ..worker import FIRST_READING
from .bed_pictures import (HOOD_DOWN, HOOD_UP, KNOB, PAPER, PENCIL, SHEETS, BedMap, Feels, Picture)

COOL = 50           # C: cool enough to have fingers near the nozzle
SETTLE_SECONDS = 0.5    # a second press in a hurry must not answer a card nobody has read
OLD_FILES = ("Files you have already sliced can still be printed from this app: it uses the new "
             "height, and shows it before printing. Prints sent from other programs, such as "
             "Pronterface, still use the height in the file.")
UPDATE = ("For those, open Set up PrusaSlicer, under Settings. It gives PrusaSlicer the new height. Then slice "
          "again.")

# For each page: the buttons shown, as (words, name of the method it calls).
BUTTONS = {
    "start": (("Start the paper test", "start"), ("Level the corners", "level"),
              ("Update the slicer", "repair")),
    "pencil": (("Yes, it fits", "pencil_fits"), ("No, it does not fit", "pencil_stuck")),
    "paper": (("Loose", "loose"), ("Drags", "drags"), ("Stuck", "stuck")),
    "corner": tuple((name.capitalize(), f"corner_{number}") for number, (name, _, _) in enumerate(CORNERS)),
    "near": (("Slides freely", "slides"), ("Drags or stuck", "tight")),
    "high": (("It slides freely now", "lowered"),),
    "turn": (("It drags now", "turned"),),
    "review": (("Save this height", "save"), ("Do not save", "discard")),
}
AGAIN = tuple(f"again_{place}" for place in range(len(POINTS)))     # also on the review page
QUESTIONS = ("pencil", "paper", "corner", "near", "high", "turn")   # these have answers, with keys
PICTURES = {"loose": LOOSE, "drags": DRAGS, "stuck": STUCK, "slides": LOOSE, "tight": DRAGS}
MOVING = "Keep the hood closed and your hands clear."


class Step(NamedTuple):
    """One thing to do before the answer."""
    picture: str
    heading: str
    words: str
    short: str = ""         # the same in one line, once the person knows how it goes


class PaperTestPanel(QGroupBox):
    _ended = Signal(object, object)         # (run, what to do next), from the worker's thread
    levelled = Signal()                     # all three corners drag
    slicer_needed = Signal()                # the text now sends the person to Set up PrusaSlicer
    job_changed = Signal()                  # look at `standing` and `going_on` again
    _nudged = Signal(object, float)         # the same, for fine-tuning: (its future, mm)

    def __init__(self, worker):
        super().__init__("Paper test")
        self._worker = worker
        self._run = None                    # the PaperTest or Levelling going on, if any
        self._claim = None                  # on the printer, for as long as that lasts
        self._practice = False
        self._moving = False                # waiting for a job of ours
        self._doing = ""                    # what the worker is doing, ours or not
        self._note = ""                     # shown on the start page
        self._printer = bed_height.printer_key()    # the one that is about
        self._saving = False                # that job is the saving one
        self._nudging = False
        self._hood = False                  # the last answer did not get through
        self._reading = None
        self._cards = []                    # the Steps of this question, before its answers
        self._card = 0                      # the one that shows. After the last: the answers
        self._full = False                  # they show one by one, and not as one short list
        self._each = False                  # the person asked for that, until the test ends
        self._known = set()                 # the questions that were shown one by one before
        self._sheets = 1                    # the last time the paper was asked about
        self._since = 0.0                   # when this card came, or could be answered again
        self._could = False
        self.settle_seconds = SETTLE_SECONDS

        self.where = QLabel(wordWrap=True)
        self.heading = style.role(QLabel(wordWrap=True), "subheading")
        self.text = QLabel(wordWrap=True, textFormat=Qt.TextFormat.PlainText,
                           alignment=Qt.AlignmentFlag.AlignTop)
        self.text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.status = QLabel(wordWrap=True)
        self.map = BedMap()
        self.map.chosen.connect(lambda number: self._choose(f"corner_{number}"))
        self.picture = Picture()
        self.last = style.role(QLabel(wordWrap=True), "strong")     # right above the answers
        self.leave = self._button("End the test", self._leave)      # always in the same spot
        first = QHBoxLayout()
        first.addWidget(self.where, 1)
        first.addWidget(self.leave, 0, Qt.AlignmentFlag.AlignRight)     # small, also with nothing beside it
        words = QVBoxLayout()
        words.addWidget(self.heading)
        words.addWidget(self.text)
        words.addWidget(self.status)
        words.addStretch(1)
        top = QHBoxLayout()
        top.addLayout(words, 1)
        for drawing in (self.picture, self.map):
            top.addWidget(drawing, 0, Qt.AlignmentFlag.AlignTop)
        row = QHBoxLayout()
        self.next = style.role(self._button("Next", self._turn_card), "main")
        self.space = QLabel("or the space bar")
        row.addWidget(self.next)
        row.addWidget(self.space)
        self.buttons, self.answers, self.meaning = {}, {}, {}
        for page, buttons in BUTTONS.items():
            if page in QUESTIONS:
                self.answers[page] = columns = QWidget()
                grid = QGridLayout(columns)
                grid.setContentsMargins(0, 0, 0, 0)
            for at, (text, name) in enumerate(buttons):
                button = self._button(text, lambda name=name: self._press(name))
                self.buttons[name] = (page, button)
                if page not in QUESTIONS:
                    row.addWidget(button)
                    if name in ("start", "save"):
                        style.role(button, "main")
                    continue
                style.role(button, "answer")
                if name in PICTURES:
                    grid.addWidget(Feels(PICTURES[name]), 0, at, Qt.AlignmentFlag.AlignHCenter)
                grid.addWidget(button, 1, at)
                self.meaning[name] = QLabel(wordWrap=True, alignment=Qt.AlignmentFlag.AlignTop)
                grid.addWidget(self.meaning[name], 2, at)
                grid.setColumnStretch(at, 1)
            if page in QUESTIONS and len(buttons) < 3:
                grid.setColumnStretch(len(buttons), 3 - len(buttons))
        self.each = self._button("Show me each step again", self._show_each)
        self.again = QWidget()          # in the same order as the heights above it
        again = QGridLayout(self.again)
        again.setContentsMargins(0, 0, 0, 0)
        again.addWidget(QLabel("Measure one point again:"), 0, 0, 1, 3)
        for place, name in enumerate(AGAIN):
            button = self._button("", lambda place=place: self._again(place))
            self.buttons[name] = ("review", button)
            again.addWidget(button, 1 + place // 2, place % 2)
        again.setColumnStretch(2, 1)
        row.addStretch(1)
        for number in (1, 2, 3):
            # Not in a field where somebody types, nor with another key, in another place or
            # another window: Qt sees to that. Holding a key down counts once.
            QShortcut(QKeySequence(str(number)), self, autoRepeat=False).activated.connect(
                lambda number=number: self._key(number))
        self.tuning = QWidget()
        self.tuned = QLabel(wordWrap=True)
        step = f"{bed_height.STEP:g} mm"
        self.higher = self._button(f"Nozzle {step} higher", lambda: self._nudge(bed_height.STEP))
        self.lower = self._button(f"Nozzle {step} lower", lambda: self._nudge(-bed_height.STEP))
        tune_row = QHBoxLayout()
        tune_row.addWidget(self.higher)
        tune_row.addWidget(self.lower)
        tune_row.addStretch(1)
        tune = QVBoxLayout(self.tuning)
        tune.setContentsMargins(0, 12, 0, 0)
        tune.addWidget(style.role(QLabel("Fine-tune after a print"), "subheading"))
        tune.addWidget(self.tuned)
        tune.addLayout(tune_row)
        layout = QVBoxLayout(self)
        layout.addLayout(first)
        layout.addLayout(top)
        layout.addWidget(self.again)
        layout.addWidget(self.last)
        for columns in self.answers.values():
            layout.addWidget(columns)
        layout.addLayout(row)
        layout.addWidget(self.each, 0, Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(self.tuning)

        # Queued, so that nothing here runs inside the worker's own locks.
        self._ended.connect(self._job_ended, Qt.ConnectionType.QueuedConnection)
        self._nudged.connect(self._show_nudged, Qt.ConnectionType.QueuedConnection)
        worker.busy_changed.connect(self._show_busy)
        worker.reading.connect(self._show_reading)
        worker.claimed.connect(self._show)
        worker.press_first_changed.connect(self._show)
        worker.state_changed.connect(self._state_changed)
        worker.stopping.connect(lambda _: self._cut_off(f"{self._name} was stopped.{self._unsaved}"))
        worker.restarted.connect(lambda _: self._cut_off("The printer restarted. "
                                                         f"{self._name} has ended.{self._unsaved}"))
        worker.stopped.connect(lambda _: self._show())
        self._show()

    def lead(self, name):
        """Which button of the first page is yellow, "" for none: another one leads then."""
        for each in ("start", "level"):
            style.change_role(self.buttons[each][1], "main" if each == name else "")

    @property
    def running(self):
        """A test is going on. The claim keeps everybody else off the printer."""
        return self._run is not None

    @property
    def page(self):
        if self._run is None:
            return "start"
        return "review" if self._run.result else self._run.asking or "wait"

    @property
    def standing(self):
        """For the list of places."""
        if self._pretending:
            return "Practice only"
        return "Measured" if bed_height.is_measured() else "Not measured"

    @property
    def going_on(self):
        """For the strip in the other places, or "" if there is nothing to go back to."""
        if self._run is None:
            return ""
        doing = ("waiting for your answer" if not self._moving else "saving the height" if self._saving
                 else "moving the bed")
        return f"{self._name} is {doing}."

    @property
    def way_back(self):
        return f"Back to {self._name[0].lower()}{self._name[1:]}"

    # ---- the cards ---------------------------------------------------------
    @property
    def settled(self):
        """Whether a press counts yet. Ending the test always does."""
        return time.monotonic() - self._since >= self.settle_seconds

    @property
    def at_answers(self):
        return self.page in QUESTIONS and not self._moving and self._card >= len(self._cards)

    def _new_question(self):
        """The bed has stopped, and the person is asked something."""
        run, page = self._run, self.page
        first = not run.done if isinstance(run, Levelling) else not run.point and not run.repeating
        self._full = self._each or first or page not in self._known
        self._cards = self._steps() if self._full else []
        if page == "paper":                     # a sheet too many or too few is a wrong height
            sheets, before, self._sheets = run.sheets, self._sheets, run.sheets
            if sheets > before:
                self._cards.insert(0, Step(
                    SHEETS, f"Add a sheet: now use {sheets} sheets together",
                    "The bed stays where it is now. Put one more sheet on top of the last, so "
                    f"{sheets} in all."))
            elif sheets < before:
                self._cards.insert(0, Step(PAPER, "Back to one sheet of paper",
                                           "This is a new point, so it starts with one sheet again. "
                                           "Put the others away."))
        self._go(0)

    def _go(self, card):
        self._card, self._since = card, time.monotonic()
        if self._full and card >= len(self._cards):
            self._known.add(self.page)

    def _turn_card(self):
        """It sends nothing."""
        if self._on_step and self.settled:
            self._go(self._card + 1)
            self._show()
            self._keyboard()

    def _show_each(self):
        if self.at_answers:
            self._each = self._full = True
            self._cards = self._steps()
            self._go(0)
            self._show()
            self._keyboard()

    @property
    def _on_step(self):
        return self.page in QUESTIONS and not self._moving and self._card < len(self._cards)

    def _press(self, name):
        if self.page == "start" or self.settled:
            getattr(self, f"_{name}")()

    def _choose(self, name):
        """Exactly what a click on that button does, but only while its card shows."""
        if self.at_answers and self.buttons[name][0] == self.page:
            self.buttons[name][1].click()

    def _key(self, number):
        gate = self._worker.link.gate
        if self.page in QUESTIONS and number <= len(BUTTONS[self.page]) and not gate.stopped \
                and not self._worker.supervisor.danger:
            self._choose(BUTTONS[self.page][number - 1][1])

    def _keyboard(self, polite=False):
        """Space presses Next, and never an answer. `polite`: leave it if somebody has gone to STOP."""
        now = self.window().focusWidget()
        if self.isVisible() and not (polite and now is not None and now.property("role") == "stop"):
            # Not self: a box passes it to a button.
            (self.next if self._on_step else self.heading).setFocus()

    def showEvent(self, event):
        super().showEvent(event)
        if not event.spontaneous() and self._run is not None:
            self._since = time.monotonic()
            QTimer.singleShot(0, self, self._keyboard)      # once the rest of the window has settled

    def _scroll_into_view(self):
        area = self.parentWidget()
        while area is not None and not isinstance(area, QScrollArea):
            area = area.parentWidget()
        if area is not None and self.isVisible():
            area.verticalScrollBar().setValue(self.mapTo(area.widget(), self.rect().topLeft()).y())

    # ---- buttons ---------------------------------------------------------
    def _button(self, text, pressed):
        button = QPushButton(text)
        button.setAutoDefault(False)
        button.clicked.connect(lambda: pressed())
        return button

    @property
    def _name(self):
        return self._run.name if self._run else PaperTest.name

    @property
    def _unsaved(self):
        return "" if isinstance(self._run, Levelling) else " Nothing was saved."

    def _start(self):
        self._begin(PaperTest)

    def _level(self):
        self._begin(Levelling)

    def _begin(self, kind):
        if self._run is not None or self._worker.too_soon_for_hands():
            return
        self._claim = self._worker.claim(kind.name)
        if self._claim is None:
            return
        self._run = run = kind()
        self._cards, self._card, self._known, self._each, self._sheets = [], 0, set(), False, 1
        self._practice = not ports.is_real(self._worker.supervisor.port)
        self._note = ""
        self._submit(run.begin, f"Getting ready for {kind.name.lower()}")
        QTimer.singleShot(0, self, self._scroll_into_view)

    def _pencil_fits(self):
        self._answer(lambda run, printer: run.pencil(printer, True))

    def _pencil_stuck(self):
        self._answer(lambda run, printer: run.pencil(printer, False))

    def _loose(self):
        self._answer(lambda run, printer: run.paper(printer, LOOSE))

    def _drags(self):
        self._answer(lambda run, printer: run.paper(printer, DRAGS))

    def _stuck(self):
        self._answer(lambda run, printer: run.paper(printer, STUCK))

    def _again(self, place):
        if self.page == "review":
            self._answer(lambda run, printer: run.again(printer, place))

    def _corner_0(self):
        self._answer(lambda run, printer: run.corner(printer, 0))

    def _corner_1(self):
        self._answer(lambda run, printer: run.corner(printer, 1))

    def _corner_2(self):
        self._answer(lambda run, printer: run.corner(printer, 2))

    def _slides(self):
        self._answer(lambda run, printer: run.near(printer, True))

    _lowered = _slides

    def _tight(self):
        self._answer(lambda run, printer: run.near(printer, False))

    def _turned(self):
        self._answer(lambda run, printer: run.drags(printer))

    def _answer(self, work):
        if self._run is None or self._moving:
            return                          # one press, one move
        run = self._run
        self._submit(lambda printer: work(run, printer), "Moving the bed")

    def _leave(self):
        self._put_away()
        if isinstance(self._run, Levelling):
            all_done = len(self._run.done) == len(CORNERS)
            done = " and ".join(CORNERS[number][0] for number in self._run.done)
            self._over(f"Levelling finished. Done: {done}. Now start the paper test." if done
                       else "The levelling was ended early.")
            if all_done:
                self.levelled.emit()
        else:
            self._over("The paper test was ended early. Nothing was saved.")

    def _put_away(self):
        """The last work of a test. Before _over(), which lets the printer go after it."""
        if self._claim.submit(PaperTest.leave, "Sending the bed to the bottom").cancelled():
            self._claim.heat_off()      # a stop was quicker: the bed stays, the heat goes off

    def _discard(self):
        self._over("The new height was not saved.")

    def _save(self):
        if self.page != "review" or self._moving:
            return
        result, practice = self._run.result, self._practice
        self._saving = True
        self._submit(lambda printer: self._saved(printer, result, practice), "Saving the height")

    @staticmethod
    def _saved(printer, result, practice):
        save(printer, result, practice)
        if practice:
            return (f"Practice finished: {result.height:.2f} mm was saved with the practice results in "
                    f"{bed_height.PRACTICE}. The real printer's height and the slicer profile were "
                    "not changed.")
        return (f"Saved: the bed height is now {result.height:.2f} mm, here and in the slicer "
                f"profile.\n\n{OLD_FILES}\n\n{UPDATE}")

    def _repair(self):
        height = self._worker.limits.z_bottom
        try:
            bed_height.refresh_profile(self._worker.limits.usual_z_bottom)
            self._note = f"The slicer profile now has {height:.2f} mm.\n\n{OLD_FILES}\n\n{UPDATE}"
            self.slicer_needed.emit()
        except (ValueError, OSError) as problem:
            self._note = f"The slicer profile could not be changed: {problem}"
        self._show()

    @property
    def _pretending(self):
        worker = self._worker
        return worker.link.state != L.DISCONNECTED and not ports.is_real(worker.supervisor.port)

    def _nudge(self, by):
        """Works without the printer too: it only changes what is saved."""
        if self._run is not None or self._why_not_tune():
            return
        self._nudging = True
        self._worker.submit(lambda printer: nudge(printer, by), "Saving the height") \
            .add_done_callback(lambda future: self._tell(self._nudged, future, by))
        self._show()

    @staticmethod
    def _tell(signal, *values):
        try:
            signal.emit(*values)
        except RuntimeError:
            pass                            # the window is already gone

    def _show_nudged(self, future, by):
        self._nudging = False
        if future.cancelled():
            self._note = "The height was not changed."
        elif future.exception():
            self._note = f"The height may not have been changed in full: {future.exception()}"
        else:
            old, new = future.result()
            self._note = (f"The nozzle is now {abs(by):g} mm {'higher' if by > 0 else 'lower'}. The bed "
                          f"height went from {old:.2f} to {new:.2f} mm, here and in the slicer profile."
                          f"\n\n{OLD_FILES}\n\n{UPDATE}")
            self.slicer_needed.emit()
        self._show()

    def _why_not_tune(self):
        if self._pretending:
            return "Not while the pretend printer is connected: this changes the real height."
        if not bed_height.printer_key():
            return bed_height.CHOOSE_FIRST
        if self._raised() is None:
            return "Do the paper test first."
        if self._worker.in_the_way():
            return self._worker.in_the_way()
        if self._worker.link.gate.stopped:
            return self._worker.press_first
        if self._worker.link.gate.state.heating:
            return "Turn the heaters off first."
        return ""

    def _raised(self):
        try:
            return bed_height.raised(self._worker.limits.usual_z_bottom)
        except (ValueError, OSError):
            return None

    def _show_tuning(self, differs):
        self.tuning.setVisible(self.page == "start")
        if self.page != "start":
            return
        why_not, raised = self._why_not_tune(), self._raised()
        if why_not:
            self.tuned.setText(places.not_said_yet(why_not))
        else:
            now = "as the paper test found it" if not raised else \
                f"{abs(raised):g} mm {'higher' if raised > 0 else 'lower'} than the paper test found"
            self.tuned.setText(f"The nozzle is set {now}.\n"
                               "Higher: if the underside is squashed, or its details are filled in.\n"
                               "Lower: if the first lines are loose or do not stick.")
        free = not why_not and not self._doing and not self._nudging and not differs
        raised = raised or 0
        self.higher.setEnabled(free and raised + bed_height.STEP <= bed_height.MOST_HIGHER + 0.001)
        self.lower.setEnabled(free and raised - bed_height.STEP >= -bed_height.MOST_LOWER - 0.001)

    # ---- jobs ------------------------------------------------------------
    def _submit(self, work, doing):
        """Runs work(printer). What it did comes back to _job_ended."""
        run = self._run
        self._moving, self._hood = True, False

        def tell(future):
            try:
                self._ended.emit(run, future)
            except RuntimeError:
                pass                        # the window is already gone
        self._claim.submit(work, doing).add_done_callback(tell)
        self._keyboard()                    # before a button goes, or Qt could pass it to STOP
        self._show()

    def _job_ended(self, run, future):
        if run is not self._run:
            return                          # the test was ended while this was going on
        self._moving = False
        if future.cancelled():
            self._over(f"{self._name} ended.{self._unsaved}")
        elif future.exception():
            problem = future.exception()
            if isinstance(problem, GiveUp):
                self._put_away()
            if self._saving:
                self._over(f"The height may not have been saved in full: {problem}")
            else:
                self._over(f"{problem}\n\n{self._name} ended.{self._unsaved}")
        elif isinstance(future.result(), str):
            self._over(future.result())
        else:
            self._hood, self._since = future.result() is False, time.monotonic()
            if self._hood and not run.asking and not run.result:
                self._over("The printer did not answer, so nothing was started. Close the hood "
                           "and try again.")
            elif not self._hood and run.asking:
                self._new_question()
        self._show()
        self._keyboard(polite=True)

    def _over(self, note):
        if self._run is not None:
            self._run = None
            self._claim.release()           # takes effect when its last work is done
            self._moving = self._saving = self._hood = False
            self._note = note
            if UPDATE in note:
                self.slicer_needed.emit()
            self._keyboard(polite=True)
        self._show()

    def _cut_off(self, note):
        if not self._saving:                # else _job_ended says what came of it
            self._over(note)

    # ---- news from the worker --------------------------------------------
    def _show_busy(self, doing):
        self._doing = doing
        self._show()

    def _show_reading(self, reading):
        bed = reading.bed if reading.bed is not None else self._reading and self._reading[1]
        self._reading = reading.nozzle, bed
        self._show()

    def _state_changed(self, state):
        if state in (L.DISCONNECTED, L.STARTING, L.NOT_ANSWERING):
            self._reading = None
        if state in (L.DISCONNECTED, L.STARTING):
            self._cut_off(f"The printer was disconnected. {self._name} has ended.{self._unsaved}")
        self._show()

    # ---- showing ---------------------------------------------------------
    def _show(self, *_):
        if self._printer != bed_height.printer_key():
            self._printer, self._note = bed_height.printer_key(), ""
        page, run = self.page, self._run
        link = self._worker.link
        ready = link.state == L.READY and not self._doing and not self._moving \
            and not link.gate.stopped
        profile = bed_height.in_profile()
        height = self._worker.limits.z_bottom
        differs = bed_height.is_measured() and (profile is None or abs(profile - height) > 0.005)
        levelling, asking = isinstance(run, Levelling), page in QUESTIONS
        sheets = run.sheets if page == "paper" else 1
        at_answers, on_step, at_point = self.at_answers, self._on_step, asking and page != "corner"
        could = ready and at_answers
        if could and not self._could:
            self._since = time.monotonic()      # the hood was up, for instance
        self._could = could
        status = where = last = picture = ""
        if page == "start":
            self.heading.setText("Set the bed height with a sheet of paper")
            status = self._why_not_start()
            ready = ready and not status
            status = places.not_said_yet(status)
        elif not self._moving and not on_step and (link.state == L.NOT_ANSWERING or self._hood):
            status = "The printer is not answering. Close the hood fully, then press your answer."
        if at_point:
            name = POINTS[run.point][0]
            where = (f"Levelling: {name}" if levelling else f"Measuring again: {name}" if run.repeating
                     else f"Paper test, point {run.point + 1} of {len(POINTS)}: {name}")
            self.map.show_point(run.point)
        elif page == "corner":
            where = "Levelling"
            self.map.show_choice(len(CORNERS), run.done)
        moving = self._moving and not self._saving and page not in ("start", "wait")
        if moving:
            self.heading.setText("The bed is moving")
            self.text.setText(MOVING)
        elif on_step:
            step = self._cards[self._card]
            picture = step.picture
            self.heading.setText(step.heading)
            self.text.setText(step.words)
        elif asking:
            heading, words = getattr(self, f"_{page}_text")()
            self.heading.setText(heading)
            if at_point:
                what = "Pencil" if page == "pencil" else "Paper" if sheets == 1 else "All the sheets"
                last = f"{what} out and hood fully closed? Then answer."
                if not self._full:
                    words = "\n".join(filter(None, (words, *(step.short for step in self._steps()))))
                    last = "Close the hood fully, then answer."
            self.text.setText(words)
        else:
            if page == "wait":
                self.heading.setText("Getting ready")
            elif page == "review":
                self.heading.setText(f"New bed height: {run.result.height:.2f} mm" if run.result.can_save
                                     else "This height cannot be used" if run.result.agrees
                                     else "The four points do not agree")
                self._show_again(run.result)
            self.text.setText(getattr(self, f"_{page}_text")())
        self.where.setText(where)
        self.status.setText(status)
        self.last.setText(last)
        for label in (self.where, self.text, self.status, self.last):
            label.setVisible(bool(label.text()))
        if picture:
            self.picture.kind, self.picture.sheets = picture, sheets
            self.picture.update()
        self.picture.setVisible(bool(picture))
        self.map.setVisible(asking and not picture)
        self.again.setVisible(page == "review" and not moving)
        self.next.setVisible(on_step)
        self.space.setVisible(on_step)
        self.each.setVisible(at_answers and at_point)
        for each, columns in self.answers.items():
            columns.setVisible(at_answers and each == page)
        # Decided once: a button that shows for a moment can make the page too wide.
        unwanted = "level" if differs else "repair"             # no room for both
        for name, (on_page, button) in self.buttons.items():
            button.setVisible(on_page == page and not moving and name != unwanted)
            button.setEnabled(ready and (not asking or at_answers))
        for on_page in QUESTIONS:
            for number, (words, name) in enumerate(BUTTONS[on_page], 1):
                if on_page == "corner" and levelling and number - 1 in run.done:
                    words = f"{words}  ✓"
                self.buttons[name][1].setText(f"{number}   {words}")
        if at_answers:
            for name, words in self._meanings().items():
                self.meaning[name].setText(words)
                self.meaning[name].setVisible(bool(words))
        self.setTitle("Level the corners" if levelling else "Paper test")
        self.leave.setText("Finish levelling" if levelling else "End the test")
        self.buttons["repair"][1].setEnabled(not self._doing and not self._worker.in_the_way())
        if page == "review":
            self.buttons["save"][1].setEnabled(not self._moving and run.result.can_save)
            self.buttons["discard"][1].setEnabled(not self._moving)
        self.leave.setVisible(page not in ("start", "review"))
        self._show_tuning(differs)
        self.job_changed.emit()
        if page == "start" and differs:
            what = "is missing or damaged" if profile is None else \
                f"has a different bed height ({profile:.2f} mm)"
            self.text.setText(f"The slicer profile {what}. This app uses {height:.2f} mm. Prints sent from "
                              "this app use the app's height, but other programs use the one in the "
                              f"file. Press Update the slicer.\n\n{self.text.text()}")

    def _show_again(self, result):
        for place, (name, _, _) in enumerate(POINTS):
            odd = not result.agrees and place == result.odd_one[0]
            self.buttons[AGAIN[place]][1].setText(name.capitalize() + (" (the odd one out)" if odd else ""))

    def _why_not_start(self):
        link = self._worker.link
        if link.state in (L.DISCONNECTED, L.STARTING):
            return "Connect to the printer first."
        if link.state == L.NOT_ANSWERING:
            return "The printer is not answering. Is the hood fully down?"
        if self._worker.in_the_way():
            return self._worker.in_the_way()
        too_soon = self._worker.too_soon_for_hands()
        if too_soon == FIRST_READING or self._reading is None:
            return "Waiting for a temperature reading." if too_soon in (FIRST_READING, "") else too_soon
        if link.gate.state.heating or max(each or 0 for each in self._reading) >= COOL:
            off = not (link.gate.state.heating or self._worker.supervisor.danger)
            first = "Wait" if off else "Turn the heaters off and wait"
            return (f"{first} until the nozzle and bed are under {COOL} °C, and at least "
                    f"{HANDS_MINUTES} minutes.")
        return too_soon

    def _start_text(self):
        if self._note:
            return self._note
        return (f"{self._height_text()} There are about six small checks at each of four points.\n\n"
                "You need an ordinary pencil and five sheets of ordinary printer paper, all the "
                "same. Clear the bed and wipe any plastic off the nozzle while it is cold: at least "
                f"{HANDS_MINUTES} minutes after it was last hot. Close the hood and stay beside "
                "the printer.\n\n"
                "If the points do not agree, you can measure one of them again. If they still do "
                "not, use Level the corners, then do the test again.")

    def _height_text(self):
        height = f"{self._worker.limits.z_bottom:.2f} mm"
        if bed_height.is_measured():
            return (f"The app remembers the bed height of your printer as {height}. Measure it again "
                    "after taping or levelling the bed.")
        if bed_height.printer_key():
            return ("The bed height of the printer you chose has not been measured yet. It is different "
                    "on every printer, so the app will not print on it before this test.")
        if bed_height.OLD_HEIGHT.exists():
            return (f"The bed height you measured earlier is {height}. It will be kept for the printer "
                    "you choose in the Printer panel.")
        return ("The bed height has not been measured yet. Every printer needs this test once before "
                "its first print. You can practise it on the pretend printer.")

    def _wait_text(self):
        return ("The bed goes to the bottom first, then comes up near the nozzle. This takes a "
                "minute or two. If anything looks or sounds wrong, switch the printer off at its "
                "power switch.")

    def _steps(self):
        """What to do for this question, before it can be answered."""
        run, page = self._run, self.page
        if page == "corner":
            return []
        what, pencil = "paper", page == "pencil"
        still = "The bed stays where it is until you answer."
        if pencil:
            what = "pencil"
            do = Step(PENCIL, "Try a pencil between the nozzle and the bed",
                      "An ordinary pencil, lying flat. Do not push it in. Remember whether it fits.",
                      "Try whether an ordinary pencil, lying flat, fits between the nozzle and the bed.")
        elif page == "high":
            do = Step(KNOB, "Tighten the knob under this corner",
                      "This corner is too high. Tightening pulls it down. Turn the knob until the paper "
                      "slides freely.",
                      "Tighten the knob under this corner until the paper slides freely.")
        elif page == "turn":
            do = Step(KNOB, "Turn the knob",
                      "Move one sheet about, and turn the knob under this corner a little at a time until the "
                      "paper just drags.\n"
                      "Loose: loosen the knob. The corner comes up.\n"
                      "Stuck: tighten the knob. The corner goes down.\n"
                      "Never leave a knob slack. If it goes slack first, finish levelling.",
                      "Move one sheet about while you turn the knob, until the paper just drags.\n"
                      "Loose: loosen the knob. Stuck: tighten it. Never leave it slack.")
        else:
            sheets = run.sheets if page == "paper" else 1
            what, it = ("paper", "it") if sheets == 1 else (f"{sheets} sheets together", "them")
            do = Step(PAPER if sheets == 1 else SHEETS, f"Slide the {what} under the nozzle",
                      f"Move {it} about. Remember how it feels.",
                      f"Slide the {what} under the nozzle and move {it} about.")
            what = "paper" if sheets == 1 else "sheets"
        before, out = self._first_words(), "Take all the sheets out" if what == "sheets" else f"Take the {what} out"
        return [Step(HOOD_UP, "Lift the hood", "\n\n".join(filter(None, (before, still))), "Lift the hood."),
                do,
                Step(HOOD_DOWN, f"{out}. Close the hood fully.",
                     "The bed moves after your answer on the next card, so keep your hands clear then.",
                     f"{out}.")]

    def _first_words(self):
        """What to know about this question before anything else, or ""."""
        run, page = self._run, self.page
        if page == "pencil" and run.guessing:
            return ("This printer has not been measured yet, so the bed comes up in stages. The app asks "
                    "this again after each one.")
        if page == "paper" and isinstance(run, Levelling):
            return ("Do not turn the knobs yet. This printer has not been measured yet, so the app finds "
                    "out where the paper drags at this corner. You then match the others to it.")
        if page == "turn" and run.too_low:
            return ("The bed is now as close as the app may bring it, and the paper is still loose. So this "
                    "corner has to come up.")
        return ""

    def _meanings(self):
        """What each answer means and does."""
        if self.page == "paper":
            one = self._run.sheets == 1
            more = ("The bed comes up a little." if isinstance(self._run, Levelling) else
                    "The bed comes up a little, or you add a sheet." if one else "You add one more.")
            return {"loose": f"It slides freely. {more}",
                    "drags": "You feel the nozzle rub, but it still moves.",
                    "stuck": "It will not move, or will not go in. The bed goes down a little."}
        return {"pencil": {"pencil_fits": "The bed comes up by the thickness of the pencil.",
                           "pencil_stuck": "The bed goes down a little."},
                "near": {"slides": "The bed comes up a little.",
                         "tight": "The bed stays there, and you turn the knob."},
                "high": {"lowered": "The bed comes up a little."},
                "turn": {"turned": "The bed goes down, and this corner is done."}}.get(self.page, {})

    # Each gives the heading and the words of the card with the answers.
    def _pencil_text(self):
        return "Did the pencil fit?", self._first_words()

    def _paper_text(self):
        sheets = self._run.sheets               # in the heading, so a new sheet cannot be missed
        return f"How did the {'paper' if sheets == 1 else f'{sheets} sheets'} feel?", self._first_words()

    def _near_text(self):
        return "How did the paper feel?", ""

    def _high_text(self):
        return "Does the paper slide freely now?", "" if self._full else "This corner is too high."

    def _turn_text(self):
        return "Does the paper just drag now?", self._first_words()

    def _corner_text(self):
        done = self._run.done
        if self._run.matching:
            words = ("Start with any corner. Its knob stays as it is: you match the other two corners to "
                     "this one.\n\nIf another corner then needs a very big turn, finish levelling and start "
                     "again from a different corner.")
        elif not done:
            words = ("Start with a corner you think is right. Its paper should drag without turning the "
                     "knob. If it is far out, the bed may have slipped on the way up: finish "
                     "levelling and start again.\n\nThen do the corner that is wrong.")
        else:
            names = ", ".join(CORNERS[number][0] for number in done)
            words = (f"Done so far: {names}.\n\nTurning one knob moves the other corners a little, so check "
                     "them again after a big change. When they all drag, finish levelling.")
        return "Which corner?", words

    def _review_text(self):
        result = self._run.result
        lines = [f"{name}: {height:.2f} mm" for (name, _, _), height in zip(POINTS, result.heights)]
        change = result.height - result.before
        said = "the same as before" if abs(change) < 0.005 else \
            f"{abs(change):.2f} mm {'more' if change > 0 else 'less'} than before"
        text = ("Measured at each point:\n" + "\n".join(lines) +
                f"\n\nThe new height is halfway between the highest and the lowest. It is {said} "
                f"({result.before:.2f} mm).")
        if result.agrees and result.unusable:
            return "\n".join(lines) + f"\n\n{result.unusable}"
        if not result.can_save:
            odd, lower = result.odd_one
            return ("\n".join(lines) + f"\n\nThe points differ by {result.uneven:.2f} mm, which is too much to save. "
                    f"The odd one out is {POINTS[odd][0]}, about {abs(lower):.1f} mm too "
                    f"{'low' if lower > 0 else 'high'}. Measure that one again first.\n\nIf they still do "
                    "not agree, the bed is not level, or it slipped on the way up. Press Do not save, "
                    "use Level the corners, then do the test again.")
        if result.uneven > UNEVEN:
            text += (f" The points differ by {result.uneven:.2f} mm: levelling the bed first would "
                     "give better prints. To do that, press Do not save, then Level the corners.")
        if self._practice:
            return (f"{text}\n\nThis was practice on the pretend printer. Saving keeps the result apart "
                    "and changes nothing for the real printer.")
        if self._raised():
            text += " Saving clears the fine-tuning you did after printing."
        return (f"{text}\n\nSave it only if nothing buzzed or jumped during the test. Saving also "
                f"changes the slicer profile. {OLD_FILES}")


PANEL, ORDER, PLACE = PaperTestPanel, 30, places.BED
