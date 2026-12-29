"""The guided paper test and levelling. The steps are worked out in ../paper_test.py and
../levelling.py."""
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QGridLayout, QGroupBox, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from .. import bed_height, places, ports, style
from .. import link as L
from ..levelling import CORNERS, Levelling
from ..paper_test import (DRAGS, LOOSE, POINTS, STUCK, UNEVEN, GiveUp, PaperTest, nudge, save)

COOL = 50           # C: cool enough to have fingers near the nozzle
OLD_FILES = ("Files you have already sliced can still be printed from this app: it uses the new "
             "height, and shows it before printing. Prints sent from other programs, such as "
             "Pronterface, still use the height in the file.")
HOW = ("In PrusaSlicer, choose File, Import, Import Config. The file is in a hidden folder, so press "
       "Command, Shift and G together, paste this line and press Return:\n{path}")
IMPORT = f"For those, import the profile the app has made and slice again. {HOW}"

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


class BedMap(QWidget):
    """The bed from above, with the point being measured filled in."""

    def __init__(self):
        super().__init__()
        self.point = 0
        self.setFixedSize(150, 136)

    def paintEvent(self, _):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        colours = style.colours()
        painter.setPen(QColor(colours["text"]))
        painter.drawRoundedRect(QRectF(7.5, 0.5, 135, 110), 4, 4)
        painter.drawText(QRectF(0, 112, 150, 22), Qt.AlignmentFlag.AlignCenter, "front")
        for number, (_, x, y) in enumerate(POINTS):
            here = number == self.point
            painter.setBrush(QColor(colours["accent"]) if here else Qt.BrushStyle.NoBrush)
            size = 9 if here else 5
            painter.drawEllipse(QPointF(7.5 + x, 110.5 - y), size, size)


class PaperTestPanel(QGroupBox):
    _ended = Signal(object, object)         # (run, what to do next), from the worker's thread
    levelled = Signal()                     # all three corners drag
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

        self.heading = style.role(QLabel(wordWrap=True), "subheading")
        self.text = QLabel(wordWrap=True, textFormat=Qt.TextFormat.PlainText)
        self.text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.status = QLabel(wordWrap=True)
        self.map = BedMap()
        words = QVBoxLayout()
        words.addWidget(self.heading)
        words.addWidget(self.text)
        words.addWidget(self.status)
        words.addStretch(1)
        top = QHBoxLayout()
        top.addLayout(words, 1)
        top.addWidget(self.map, 0, Qt.AlignmentFlag.AlignTop)
        row = QHBoxLayout()
        self.buttons = {}
        for page, buttons in BUTTONS.items():
            for text, name in buttons:
                self.buttons[name] = (page, self._button(text, getattr(self, f"_{name}")))
                row.addWidget(self.buttons[name][1])
                if name in ("start", "save"):
                    style.role(self.buttons[name][1], "main")
        self.again = QWidget()          # the odd one out comes first: see _show_again()
        again = QGridLayout(self.again)
        again.setContentsMargins(0, 0, 0, 0)
        again.addWidget(QLabel("Measure one point again:"), 0, 0, 1, 3)
        for place, name in enumerate(AGAIN):
            button = self._button("", lambda place=place: self._again(place))
            self.buttons[name] = ("review", button)
            again.addWidget(button, 1 + place // 2, place % 2)
        again.setColumnStretch(2, 1)
        row.addStretch(1)
        self.leave = self._button("End the test", self._leave)
        row.addWidget(self.leave)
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
        layout.addLayout(top)
        layout.addWidget(self.again)
        layout.addLayout(row)
        layout.addWidget(self.tuning)

        # Queued, so that nothing here runs inside the worker's own locks.
        self._ended.connect(self._job_ended, Qt.ConnectionType.QueuedConnection)
        self._nudged.connect(self._show_nudged, Qt.ConnectionType.QueuedConnection)
        worker.busy_changed.connect(self._show_busy)
        worker.reading.connect(self._show_reading)
        worker.claimed.connect(self._show)
        worker.state_changed.connect(self._state_changed)
        worker.stopping.connect(lambda _: self._cut_off(f"{self._name} was stopped.{self._unsaved}"))
        worker.restarted.connect(lambda _: self._cut_off("The printer restarted. "
                                                         f"{self._name} has ended.{self._unsaved}"))
        worker.stopped.connect(lambda _: self._show())
        self._show()

    @property
    def running(self):
        """A test is going on. The claim keeps everybody else off the printer."""
        return self._run is not None

    @property
    def page(self):
        if self._run is None:
            return "start"
        return "review" if self._run.result else self._run.asking or "wait"

    # ---- buttons ---------------------------------------------------------
    def _button(self, text, pressed):
        button = QPushButton(text)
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
        if self._run is not None:
            return
        self._claim = self._worker.claim(kind.name)
        if self._claim is None:
            return
        self._run = run = kind()
        self._practice = not ports.is_real(self._worker.supervisor.port)
        self._note = ""
        self._submit(run.begin, f"Getting ready for {kind.name.lower()}")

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
            number = self._run.result.oddest_first[place]
            self._answer(lambda run, printer: run.again(printer, number))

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
                f"profile.\n\n{OLD_FILES}\n\n{IMPORT.format(path=bed_height.PROFILE)}")

    def _repair(self):
        height = self._worker.limits.z_bottom
        try:
            bed_height.refresh_profile(self._worker.limits.usual_z_bottom)
            self._note = (f"The slicer profile now has {height:.2f} mm.\n\n{OLD_FILES}\n\n"
                          f"{IMPORT.format(path=bed_height.PROFILE)}")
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
                          f"\n\n{OLD_FILES}\n\n{IMPORT.format(path=bed_height.PROFILE)}")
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
            return "The printer is stopped. Press Carry on first."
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
            self._hood = future.result() is False
            if self._hood and not run.asking and not run.result:
                self._over("The printer did not answer, so nothing was started. Close the hood "
                           "and try again.")
        self._show()

    def _over(self, note):
        if self._run is not None:
            self._run = None
            self._claim.release()           # takes effect when its last work is done
            self._moving = self._saving = self._hood = False
            self._note = note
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
        if state in (L.DISCONNECTED, L.STARTING):
            self._reading = None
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
        status = ""
        if page == "start":
            self.heading.setText("Set the bed height with a sheet of paper")
            status = self._why_not_start()
            ready = ready and not status
            status = places.not_said_yet(status)
        elif not self._moving and (link.state == L.NOT_ANSWERING or self._hood):
            status = "The printer is not answering. Close the hood fully, then press your answer."
        levelling = isinstance(run, Levelling)
        at_point = page in ("pencil", "paper", "near", "high", "turn")
        if at_point:
            self.map.point = run.point
            name = POINTS[run.point][0]
            if page == "paper" and not levelling and run.sheets > 1 and not self._moving:
                self.heading.setText(f"Add a sheet: now use {run.sheets} sheets together")
            else:
                self.heading.setText(f"Levelling: {name}" if levelling else
                                     f"Measuring again: {name}" if run.repeating else
                                     f"Point {run.point + 1} of {len(POINTS)}: {name}")
        elif page == "corner":
            self.heading.setText("Which corner?")
        elif page == "wait":
            self.heading.setText("Getting ready")
        elif page == "review":
            self.heading.setText(f"New bed height: {run.result.height:.2f} mm" if run.result.can_save
                                 else "This height cannot be used" if run.result.agrees
                                 else "The four points do not agree")
            self._show_again(run.result)
        self.again.setVisible(page == "review")
        moving = self._moving and not self._saving and (at_point or page in ("corner", "review"))
        self.text.setText("The bed is moving. Keep the hood closed and your hands clear." if moving
                          else getattr(self, f"_{page}_text")())
        self.status.setText(status)
        self.status.setVisible(bool(status))
        self.map.setVisible(at_point)
        self.map.update()
        for name, (on_page, button) in self.buttons.items():
            button.setVisible(on_page == page)
            button.setEnabled(ready)
        sheets = run.sheets if page == "paper" else 1
        for word in ("loose", "drags", "stuck"):        # so a new sheet cannot be missed
            self.buttons[word][1].setText(word.capitalize() if sheets == 1
                                          else f"{word.capitalize()} with {sheets} sheets")
        self.leave.setText("Finish levelling" if levelling else "End the test")
        mend = self.buttons["repair"][1]
        mend.setVisible(page == "start" and differs)
        self.buttons["level"][1].setVisible(page == "start" and not differs)     # no room for both
        mend.setEnabled(not self._doing and not self._worker.in_the_way())
        if page == "review":
            self.buttons["save"][1].setEnabled(not self._moving and run.result.can_save)
            self.buttons["discard"][1].setEnabled(not self._moving)
        self.leave.setVisible(page not in ("start", "review"))
        self._show_tuning(differs)
        if page == "start" and differs:
            what = "is missing or damaged" if profile is None else \
                f"has a different bed height ({profile:.2f} mm)"
            self.text.setText(f"The slicer profile {what}. This app uses {height:.2f} mm. Prints sent from "
                              "this app use the app's height, but other programs use the one in the "
                              f"file. Press Update the slicer.\n\n{self.text.text()}")

    def _show_again(self, result):
        for place, number in enumerate(result.oddest_first):
            button, odd = self.buttons[AGAIN[place]][1], not place and not result.agrees
            button.setText(POINTS[number][0].capitalize() + (" (the odd one out)" if odd else ""))

    def _why_not_start(self):
        link = self._worker.link
        if link.state in (L.DISCONNECTED, L.STARTING):
            return "Connect to the printer first."
        if link.state == L.NOT_ANSWERING:
            return "The printer is not answering. Is the hood fully down?"
        if self._worker.in_the_way():
            return self._worker.in_the_way()
        if self._reading is None:
            return "Waiting for a temperature reading."
        if link.gate.state.heating or max(each or 0 for each in self._reading) >= COOL:
            return f"Turn the heaters off and wait until the nozzle and bed are under {COOL} °C."
        return ""

    def _start_text(self):
        if self._note:
            return self._note
        return (f"{self._height_text()} There are about six small checks at each of four points.\n\n"
                "You need an ordinary pencil and five sheets of ordinary printer paper, all the "
                "same. Clear the bed, wipe any plastic off the nozzle while it is cold, close the "
                "hood and stay beside the printer.\n\n"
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

    def _pencil_text(self):
        again = ("\n\nThis printer has not been measured yet, so the bed comes up in stages. The app asks "
                 "this again after each one.") if self._run.guessing else ""
        return ("Lift the hood. Does an ordinary pencil, lying flat, fit between the nozzle and the "
                "bed?\n\nTake the pencil out and close the hood before you answer. If it fits, "
                f"the bed comes up by the thickness of the pencil.{again}")

    def _paper_text(self):
        if isinstance(self._run, Levelling):
            return ("Do not turn the knob here. This printer has not been measured yet, so the app finds "
                    "out where the paper drags at this corner. You then match the others to it.\n\n"
                    "Lift the hood, slide a sheet of paper under the nozzle and move it about. Then "
                    "take the paper out, close the hood and answer.\n\n"
                    "Loose: it slides freely. The bed comes up a little.\n"
                    "Drags: you feel the nozzle rub, but it still moves.\n"
                    "Stuck: it will not move, or will not go in. The bed goes down a little.")
        sheets = self._run.sheets
        what = "a sheet of paper" if sheets == 1 else f"{sheets} sheets of paper together"
        more = "" if sheets == 1 else ("The bed stays where it is now. Put one more sheet on top of "
                                       f"the last, so {sheets} in all.\n\n")
        return (f"{more}Lift the hood, slide {what} under the nozzle and move it about. Then take "
                "the paper out, close the hood and answer.\n\n"
                "Loose: it slides freely. "
                f"{'The bed comes up a little, or you add a sheet.' if sheets == 1 else 'You add one more.'}\n"
                "Drags: you feel the nozzle rub, but it still moves.\n"
                "Stuck: it will not move, or will not go in. The bed goes down a little.")

    def _corner_text(self):
        done = self._run.done
        if self._run.matching:
            return ("Start with any corner. Its knob stays as it is: you match the other two corners to "
                    "this one.\n\nIf another corner then needs a very big turn, finish levelling and start "
                    "again from a different corner.")
        if not done:
            return ("Start with a corner you think is right. Its paper should drag without turning the "
                    "knob. If it is far out, the bed may have slipped on the way up: finish "
                    "levelling and start again.\n\nThen do the corner that is wrong.")
        names = ", ".join(CORNERS[number][0] for number in done)
        return (f"Done so far: {names}.\n\nTurning one knob moves the other corners a little, so check "
                "them again after a big change. When they all drag, finish levelling.")

    def _near_text(self):
        return ("Lift the hood and slide one sheet of paper under the nozzle. Then take it out, "
                "close the hood and answer.\n\nIf it slides freely, the bed comes up a little.")

    def _high_text(self):
        return ("This corner is too high. Lift the hood and tighten the knob under it, which pulls the "
                "corner down, until the paper slides freely.\n\nThen take the paper out, close the "
                "hood and answer. The bed comes up a little.")

    def _turn_text(self):
        low = ("The bed is now as close as the app may bring it, and the paper is still loose. So this "
               "corner has to come up.\n\n") if self._run.too_low else ""
        return (f"{low}The bed stays still now. Lift the hood, put one sheet under the nozzle and move it "
                "about while you turn the knob under this corner, a little at a time.\n\n"
                "Loose: loosen the knob, which lets the corner up.\n"
                "Stuck: tighten the knob, which pulls the corner down.\n\n"
                "Stop when the nozzle just rubs the paper. Take the paper out, close the hood and "
                "answer. Never leave a knob slack: if it goes slack before the paper drags, finish "
                "levelling instead.")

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
                     "give better prints.")
        if self._practice:
            return (f"{text}\n\nThis was practice on the pretend printer. Saving keeps the result apart "
                    "and changes nothing for the real printer.")
        if self._raised():
            text += " Saving clears the fine-tuning you did after printing."
        return (f"{text}\n\nSave it only if nothing buzzed or jumped during the test. Saving also "
                f"changes the slicer profile. {OLD_FILES}")


PANEL, ORDER, PLACE = PaperTestPanel, 40, places.BED
