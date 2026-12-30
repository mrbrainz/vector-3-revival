"""First-time setup: what to do on a new printer, in order. A list of the steps, and a page
for each.

The Stop test is done here (../stop_test.py says what it does and proves). The other steps
are done in the panels that are there for them anyway; this only points at them and
keeps track. Everything that is done is remembered, so the person can stop at any
point and go on another day. A Stop test that is left is the exception: it starts again.
"""
import math

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QAccessible, QAccessibleAnnouncementEvent
from PySide6.QtWidgets import (QCheckBox, QGridLayout, QGroupBox, QHBoxLayout, QLabel,
                               QPushButton, QVBoxLayout, QWidget)

from .. import bed_height, computer, places, ports, proof, style
from .. import link as L
from .. import stop_test as T
from ..worker import GUARD_GONE, in_plain_words

TITLE = "First-time setup"
BEFORE, CONNECT, STOP, LEVEL, PAPER, PROFILE, FILAMENT = (
    "before", "connect", "stop", "level", "paper", "profile", "filament")
NAMES = {BEFORE: "Before you start", CONNECT: "Choose and connect your printer",
         STOP: "The Stop test", LEVEL: "Tape and level the bed", PAPER: "The paper test",
         PROFILE: "Set up PrusaSlicer", FILAMENT: "Load filament"}
NEEDS = {CONNECT: "the USB cable", STOP: "uses heat", LEVEL: "tape, a pencil, paper",
         PAPER: "a pencil, 5 sheets of paper", PROFILE: "PrusaSlicer", FILAMENT: "PLA, uses heat"}
TAKES = {STOP: "about 10 minutes"}
READY = "ready"
PRACTISE = "practise"
HOT = ("heat", "guard")             # the parts of the Stop test that heat
TOO_LATE = "STOP was not pressed in time"           # how stop_test.py begins to say it
NOTHING_STARTS = "Nothing starts until you press a button."

BE_READY = """All of this must be true:

- You are beside the printer, and you stay there.
- You can reach the printer's own power switch without moving. It is the only real emergency stop: no \
button in an app can replace it.
- The bed is empty.
- There is no loose filament: none hanging from the nozzle, none on the bed.
- The hood is fully down. The printer ignores everything while it is up."""
NEVER_YET = "Nothing heats or moves until you press a button that says so."
INTRO = f"""This proves that STOP and the crash guard work on your own printer. The crash guard is a small \
program that turns the heat off if this app dies. Until the test has passed, the app will not heat this \
printer or print on it.

It takes {T.MINUTES}. Most of that is waiting for the nozzle to cool. You press STOP twice, \
the red button at the top of this window:
1. While the bed moves down, cold.
2. While the nozzle is warming up. The heat is cut at about {T.WARM} °C, and what is left in the metal \
can take it to about 85 °C.
Then the app proves the crash guard by itself, with one more short heat.

Keep the hood closed, and do not touch the nozzle. If anything looks, sounds or smells wrong, use the \
printer's power switch."""
PAGES = {       # what to say, and the one button that goes on, if any
    "raise_bed": ("Getting the bed ready", "The bed goes to the bottom, then comes up a little. This "
                  "takes up to a minute. Keep your hands clear.", ""),
    "lower?": ("Your first STOP", "When you press the button below, the bed starts to go down. It beeps "
               "first. As soon as you see the bed MOVE, press the red STOP button at the top of this "
               "window. You have about 8 seconds.", "Move the bed down"),
    "lower": ("Press STOP when the bed moves", "Press the red STOP button as soon as the bed moves. Watch the bed. "
              "Afterwards the printer restarts, which takes about 15 seconds.", ""),
    "check_bed?": ("Did the bed stop?", "Only you can see this. Was the bed moving down, and did it stop "
                   "within about a second of you pressing STOP?", "Yes, it stopped"),
    "check_bed": ("Asking the printer", "The app checks that the bed is not at the bottom.", ""),
    "heat?": ("Your second STOP, with a little heat", "When you press the button below, the bed and then "
              f"the nozzle warm up. At about {T.WARM} °C, after about a minute, this page says PRESS STOP NOW. "
              f"You then have {T.PRESS_SECONDS} seconds. If you miss it, the app turns the heat off "
              f"by itself. {NOTHING_STARTS}", "Start the short heat test"),
    "heat": ("Warming up", "Keep the hood closed and have the red STOP button ready. Wait for the words "
             "PRESS STOP NOW.", ""),
    "press": ("PRESS STOP NOW", "Press the red STOP button at the top of this window.", ""),
    "cooling": ("The heat is off. Is it cooling?", "The reading usually goes on rising for about 25 seconds, "
                "up to about 85 °C. That is normal. Then it must fall. The app watches this for a minute or "
                "two. The bed only has to stay level. If the nozzle goes on rising for longer, use the "
                "power switch.", ""),
    "stopping": ("STOP was pressed", "The app is checking it. This can take 15 seconds or more.", ""),
    "guard?": ("The crash guard", "The app now warms the nozzle up a little once more. Then it lets go of "
               "the printer without turning the heat off, as if it had crashed. The crash guard must "
               "notice that and turn the heat off. The app looks again about a minute later.\n\n"
               "Stay beside the printer. You have nothing to press. The Mac may show a message that the "
               f"app lost control of the printer: that is part of the test.\n\n{T.WHAT_IT_PROVES}",
               "Start the crash guard test"),
    "guard": ("Warming up once more", "Keep the hood closed. You have nothing to press.", ""),
    "silent": ("The crash guard has the printer", "The app is keeping quiet, as if it had crashed. The "
               "guard restarts the printer, which turns the heat off. The app looks at the nozzle again in "
               "about a minute. STOP still works, but the guard goes first.", ""),
    "guard cooling": ("The crash guard did it", "The nozzle is cooler than it could be with the heat on. "
                      "Now the app watches it cool a little more.", ""),
}
ELSEWHERE = {
    CONNECT: ("Open Printer in the list at the side. Plug the USB cable in, switch the printer on and say once which "
              "device is your printer. Then connect. The printer restarts, which takes about 15 "
              "seconds.\n\nTo practise first, start the pretend printer instead. Nothing you do with it "
              "counts for a real one.", (("Go to Printer", "go:connection"),)),
    LEVEL: ("Cover the bed with masking tape, then make it level. The guide says how to lay the tape. Level "
            "the corners is in Bed, under Paper test. Do all three corners, then come back here.",
            (("Go to Level the corners", "go:paper_test"), ("It is already level", "mark:" + proof.LEVELLED))),
    PAPER: ("This finds how far the bed is from your nozzle. It is different on every printer, and the app "
            "will not print on yours without it. Take your time: it is about 25 small checks.",
            (("Go to the paper test", "go:paper_test"),)),
    PROFILE: ("PrusaSlicer turns a model into a print file. It needs the settings for this printer, with "
              "your bed height in them. The app can put them there for you. This step is done as soon as "
              "PrusaSlicer has them. Only PrusaSlicer has been tried with this app.",
              (("Go to Set up PrusaSlicer", "go:slicer"), ("I set up my slicer myself", "mark:" + proof.PROFILE))),
    FILAMENT: ("Open Filament in the list. Choose PLA, then use Load filament. It takes you "
               "through it, and heats the nozzle to 190 °C.",
               (("Go to Load filament", "go:filament"), ("It is already loaded", "mark:" + proof.FILAMENT))),
}
PRACTICE_PROFILE = ("On a real printer the app now puts your settings into PrusaSlicer, the program that turns "
                    "a model into a print file. In practice there is nothing to do here.")
DONE = ("The guide From model to print takes you from a model to your first "
        "print.")
PRACTISED = ("You have practised the whole setup. Nothing of it counts for a real printer: there, start "
             "again from the top. You can go on to practise a print.")


def words(role=""):
    made = style.role(QLabel(), role)
    made.setWordWrap(True)
    made.setTextFormat(Qt.TextFormat.PlainText)
    return made


class SetupPanel(QGroupBox):
    go_to = Signal(str)             # the name of another panel
    practise = Signal()             # start the pretend printer
    progressed = Signal()           # look at `finished` again
    carry_on_wanted = Signal()
    turned = Signal()               # another page: begin at its top
    counting = Signal()             # the seconds left for pressing STOP
    told = Signal(str, str)         # how the Stop test ended, and only why
    _ended = Signal(object, str, object)        # (test, step, its future)
    _news = Signal(object, str, float)

    def __init__(self, worker):
        super().__init__(TITLE)
        self._worker = worker
        self.test = None                # the Stop test going on
        self.page = ""                  # of that test: a key of PAGES
        self._claim = None
        self._running = ""              # the step of it that the printer is doing
        self._ready_said = False        # everything in BE_READY, said since the app opened
        self._note = ""                 # how the last Stop test ended
        self._reading = None
        self._doing = ""
        self.finished = False           # everything is done, and no Stop test is going on
        self._open = False              # the list, also when everything is done
        self.at = ""                    # the step whose page shows, "" for the list
        self._second = False            # the second page about the Stop test
        self.errand = ""                # the step that sent the person to another place
        self._announced = ""            # what VoiceOver was given last
        self._press_by = 0.0            # until when it can be, by the supervisor's clock

        self.about = words()
        self.rows = {}
        self.list = QWidget()
        grid = QGridLayout(self.list)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setVerticalSpacing(3)
        grid.setColumnStretch(2, 1)
        for row, (step, name) in enumerate(NAMES.items()):
            state, needs = words("strong"), words()
            state.setMinimumWidth(46)
            needs.setText(NEEDS.get(step, ""))
            title = self._button(lambda step=step: self.turn_to(step))
            title.setText(f"{row + 1}. {name}")
            style.role(title, "answer")
            grid.addWidget(state, row, 0)
            grid.addWidget(title, row, 1)
            grid.addWidget(needs, row, 2)
            self.rows[step] = state, title

        self.big = words("number")      # when it is time to press STOP
        self.left = words("subheading")
        self.heading = words("subheading")
        self.note = words("strong")
        self.text = words()
        self.reading = words("strong")
        self.check = QCheckBox("All of this is true, and I will stay beside the printer.")
        self.status = words("strong")
        self.commands = words()
        self.commands.setText(T.COMMANDS)
        self.commands.hide()
        self.main = style.role(self._button(lambda: self._press(0)), "main")
        self.other = self._button(lambda: self._press(1))
        self.show_commands = self._button(self._show_commands)
        self.back = self._button(self.turn_to)
        self.back.setText("Back to the steps")
        self.toggle = self._button(self.open)
        self.toggle.setText("Show the steps")
        self.again = self._button(lambda: self.turn_to(STOP))
        self.again.setText("Do the Stop test again")
        self.leave = self._button(self.end_test)
        self.leave.setText("End the test")
        row, below = QHBoxLayout(), QHBoxLayout()
        for button in (self.main, self.other):
            row.addWidget(button)
        row.addStretch(1)
        row.addWidget(self.leave)
        for button in (self.toggle, self.again, self.back, self.show_commands):
            below.addWidget(button)
        below.addStretch(1)
        layout = QVBoxLayout(self)
        for widget in (self.about, self.note, self.heading, self.big, self.left, self.text, self.reading,
                       self.check, self.status):
            layout.addWidget(widget)
        layout.addLayout(row)
        layout.addWidget(self.list)
        layout.addLayout(below)
        layout.addWidget(self.commands)

        self._count = QTimer(self, interval=200)
        self._count.timeout.connect(self._show_seconds)
        # News can come in bursts, and each look reads a few small files.
        self._soon = QTimer(self, singleShot=True, interval=30)
        self._soon.timeout.connect(self._refresh)
        self.check.toggled.connect(self._refresh)
        # Queued, so that nothing here runs inside the worker's own locks.
        self._ended.connect(self._step_ended, Qt.ConnectionType.QueuedConnection)
        self._news.connect(self._told, Qt.ConnectionType.QueuedConnection)
        worker.reading.connect(self._show_reading)
        worker.busy_changed.connect(self._show_busy)
        worker.state_changed.connect(self._state_changed)
        worker.stopping.connect(self._stopping)
        worker.restarted.connect(lambda _: self._interrupted("The printer restarted by itself."))
        for news in (worker.claimed, worker.stopped):
            news.connect(self._refresh_soon)
        self._refresh()

    def _button(self, pressed):
        button = QPushButton()
        button.setAutoDefault(False)
        button.clicked.connect(lambda _=False: pressed())
        return button

    # ---- how far it is ---------------------------------------------------
    @property
    def practice(self):
        worker = self._worker
        if self.test is not None:
            return self.test.practice
        return worker.link.state != L.DISCONNECTED and not ports.is_real(worker.supervisor.port)

    def done(self):
        """The steps that are done, for the printer that is connected or chosen."""
        practice = self.practice
        tested = proof.practised() if practice else proof.passed(bed_height.printer_key())
        done = {name for name, mark in ((LEVEL, proof.LEVELLED), (PROFILE, proof.PROFILE),
                                        (FILAMENT, proof.FILAMENT)) if mark in proof.marks(practice)}
        if tested:
            done.add(STOP)
        if proof.measured(practice):
            done.add(PAPER)
        link = self._worker.link
        connected = link.state in (L.READY, L.NOT_ANSWERING) and not link.gate.unknown
        if connected or done >= {STOP, LEVEL, PAPER, PROFILE, FILAMENT}:
            done.add(CONNECT)
        if tested or self._ready_said:
            done.add(BEFORE)
        return done

    def step(self, done=None):
        done = self.done() if done is None else done
        return next((step for step in NAMES if step not in done), READY)

    @property
    def is_open(self):
        """Not only the line that says it is done."""
        return self.test is not None or bool(self.at) or self._open or self.step() != READY

    def open(self):
        """The list, also when everything is done."""
        self._open = True
        self.turn_to()

    def turn_to(self, step=""):
        """The page of a step, or the list. Looking at one starts and marks nothing."""
        if self.test is not None:
            return
        self._turn(step)
        self._refresh()

    def _turn(self, step="", second=False):
        self.at, self._second = step, second
        self.commands.hide()
        if self.isVisible() and self.isAncestorOf(self.window().focusWidget()):
            self.heading.setFocus()     # so that a second Space presses nothing on the next page
        self.turned.emit()

    def hideEvent(self, event):
        super().hideEvent(event)
        if self.finished and not event.spontaneous():
            self.at, self._open = "", False         # one line again, next time

    def levelled(self):
        self._mark(proof.LEVELLED)

    def filament_loaded(self):
        self._mark(proof.FILAMENT)

    def slicer_ready(self):
        """For the chosen printer, also while practising: the settings are always its own."""
        if proof.PROFILE not in proof.marks(practice=False):
            self._mark(proof.PROFILE, practice=False)

    def _mark(self, name, practice=None):
        self._note = ""
        try:
            proof.mark(name, self.practice if practice is None else practice)
        except OSError as problem:
            self._note = f"This could not be saved ({problem})."
        self._refresh()

    @property
    def standing(self):
        """One short line for the list of places."""
        if self.finished:
            return "Done"
        if self.asks:
            return "Watch the bed" if self.asks == "watch" else "Press STOP now"
        step = STOP if self.test is not None else self.step()
        return "" if step == READY else f"Step {self.number(step)} of {len(NAMES)}"

    # ---- buttons ---------------------------------------------------------
    def _press(self, which):
        done = self.done()
        buttons = self._body(done)[2]
        if which < len(buttons) and buttons[which][1]:
            buttons[which][2]()
        self._refresh()

    def _said_ready(self):
        self._ready_said = self.check.isChecked()
        self._turn()

    def _go_on(self, step, what):
        """To where a step is done, or the person says that it is."""
        self.errand = step
        if what.startswith("mark:"):
            if step == self.step():
                self._mark(what[5:])
                self._turn()
        elif what == PRACTISE:
            self._turn()
            self.practise.emit()
        else:
            self._turn()                    # coming back is to the list
            self.go_to.emit(what[3:])
        self.errand = ""

    def _show_commands(self):
        self.commands.setVisible(self.commands.isHidden())
        self._refresh()

    # ---- the Stop test ---------------------------------------------------
    def start_test(self):
        """Also again on a printer that has passed. The earlier pass ends here."""
        if (self.test is not None or self._why_no_test() or not self.check.isChecked()
                or self.step() not in (STOP, READY)):
            return
        worker = self._worker
        test = T.StopTest(worker.supervisor)
        test.tell = lambda what: self._emit(self._news, test, what, worker.supervisor.clock())
        self._claim = worker.claim("The Stop test")
        if self._claim is None:
            return
        try:
            proof.forget(test.printer, test.practice)
        except OSError as problem:
            self._claim.release()
            self._note = f"The test could not start ({problem})."
            return
        self.test, self._note, self._ready_said = test, "", True
        self.commands.hide()
        self._run("raise_bed")

    def _next(self):
        """The button that goes on from a page ending in "?"."""
        if self._running or not self.page.endswith("?") or self._why_wait():
            return
        step = self.page[:-1]
        if self._worker.link.gate.stopped:          # they have seen why: it was their own STOP
            self.carry_on_wanted.emit()
        if step != "lower":                         # that one still has the printer
            claim = None if self._worker.link.gate.stopped else self._worker.claim("The Stop test")
            if claim is None:
                return                              # why not is in the message at the top
            self._claim = claim
            if step in HOT:
                self._claim.submit(self._use_pla, "Changing material")
        self._run(step)

    def _use_pla(self, _):
        """The test stays far below these limits, but the gate wants a material."""
        self._worker.lend_material("PLA")

    def _run(self, step):
        test, self.own_stop = self.test, False
        self.page = self._running = step
        names = {"raise_bed": "Getting the bed ready", "lower": "Moving the bed down",
                 "check_bed": "Checking the bed", "heat": "The short heat test",
                 "guard": "The crash guard test"}
        self._claim.submit(getattr(test, step), names[step]).add_done_callback(
            lambda future: self._emit(self._ended, test, step, future))
        self._refresh()

    @staticmethod
    def _emit(signal, *values):
        try:
            signal.emit(*values)
        except RuntimeError:
            pass                            # the window is already gone

    def _told(self, test, what, at):
        if test is self.test and self._running:
            if what == "press":
                self._press_by = at + T.PRESS_SECONDS
                self._count.start()
            self.page = "guard cooling" if what == "cooling" and self._running == "guard" else what
            self._refresh()

    def _step_ended(self, test, step, future):
        if test is not self.test:
            return
        self._running = ""
        if future.cancelled():
            self._over("The app stopped it.")
        elif future.exception():
            self._over(in_plain_words(future.exception()))
        elif step == "guard":
            try:
                test.finish()
            except (T.NotProven, proof.NotProven, OSError) as problem:
                self._over(str(problem))
            else:
                self._over("")
        else:
            self.page = {"raise_bed": "lower?", "lower": "check_bed?", "check_bed": "heat?",
                         "heat": "guard?"}[step]
            if step != "raise_bed":
                self._claim.release()       # nothing is going on while the person reads
            if step in HOT:                 # they can go to another page now, and heat there
                self._worker.take_back_material()
        self._refresh()

    def _it_did_not_stop(self):
        self._over("You said that the bed did not stop. Do not use this printer until you know why: do "
                   "the test again, and if it happens again, do not heat or print with it.")

    def end_test(self):
        if self.test is None:
            return
        self.test.cancel()
        if not self._running:               # else the step ends itself, with the heat off
            self._over("You ended the test.")
        self._refresh()

    @property
    def own_stop(self):
        """STOP was pressed when the test asked for it. The worker has it, so that every page can know."""
        return self._worker.stopped_for_test

    @own_stop.setter
    def own_stop(self, yes):
        self._worker.stop_is_for_test(yes)

    @property
    def asks(self):
        """What the person must do with STOP right now: "watch" the bed, press it "now", or ""."""
        return "" if self._worker.link.gate.stopped else self._wanted

    @property
    def _wanted(self):
        """The same, also when it has just been done."""
        if self.test is None or not self._running or self.own_stop or self.test._cancel.is_set():
            return ""
        return {"lower": "watch", "press": "now"}.get(self.page, "")

    @property
    def seconds_left(self):
        """Only for the eyes: stop_test.py has the limit itself."""
        return max(0, math.ceil(self._press_by - self._worker.supervisor.clock()))

    @property
    def _time(self):
        left = self.seconds_left
        return f"{left} second{'s' * (left != 1)} left." if left else "Time is up. The app is turning the heat off."

    def _show_seconds(self):
        if self.asks != "now":
            self._count.stop()
            self._refresh()
        self.left.setText(self._time)
        self.counting.emit()

    @property
    def going_on(self):
        """For the strip in the other places, or "" if no Stop test is going on."""
        if self.test is None:
            return ""
        if self.test._cancel.is_set():
            return "The Stop test is ending. The app makes sure that the heat is off."
        if self.asks == "watch":
            return "Watch the bed. Press STOP as soon as you see it move."
        if self.asks == "now":
            return f"{'Press STOP now. ' if self.seconds_left else ''}{self._time}"
        if self.own_stop:
            if self.page == "check_bed?":       # asked while they still know what they saw
                return f"STOP was pressed in time. Did the bed stop? Answer in {self._where}."
            if self.page in ("cooling", "guard?"):
                return f"STOP worked. The test goes on in {self._where}."
            return "STOP was pressed. The app is checking it."
        if self.page == "heat":
            return "The Stop test is warming the nozzle. Have the red STOP button ready."
        return "The Stop test is waiting for you." if self.page.endswith("?") else "The Stop test is going on."

    @property
    def _where(self):
        """Set up moves to Printer once it is done."""
        find = getattr(self.window(), "place_of", None)
        return find(self) if find else places.SET_UP

    def _stopping(self, reason):
        if self._wanted and reason.startswith("Stopped by you"):
            self.own_stop = True
            self._refresh()
        self._interrupted("STOP was pressed, or the app stopped it.")

    def _interrupted(self, why):
        """Between the steps. During one, the step itself finds out, and says why."""
        if self.test is not None and not self._running:
            self._over(why)

    def _over(self, why):
        self.test.cancel()
        self.test = None
        self._claim.release()
        self._worker.take_back_material()
        self.page = self._running = ""
        self.own_stop = False
        self._count.stop()
        self.check.setChecked(False)
        self.at, self._open = "", False
        cold = not (self._worker.supervisor.danger or self._worker.link.gate.state.heating)
        if not why:
            self._note = "The Stop test has passed. STOP and the crash guard work on this printer."
        elif why.startswith(TOO_LATE):
            heat = "The heat is off." if cold else "The app is still making sure that the heat is off."
            self._note = f"You did not press STOP in time. {heat} {NOTHING_STARTS}"
        else:
            self._note = f"The Stop test did not pass. {why}\n\nIt does not count. {NOTHING_STARTS}"
        self.told.emit(self._note + (f" Go to {self._where} to try again." if why else ""), why)
        self.turned.emit()
        self._refresh()

    # ---- news from the worker --------------------------------------------
    def _show_reading(self, reading):
        bed = reading.bed if reading.bed is not None else self._reading and self._reading[1]
        self._reading = reading.nozzle, bed
        self._refresh_soon()

    def _show_busy(self, doing):
        self._doing = doing
        self._refresh_soon()

    def _state_changed(self, state):
        if state in (L.DISCONNECTED, L.STARTING):
            self._reading = None
            self._interrupted("The printer was disconnected.")
        self._refresh()

    # ---- showing ---------------------------------------------------------
    def _why_no_test(self):
        worker, link = self._worker, self._worker.link
        if link.state in (L.DISCONNECTED, L.STARTING):
            return "Connect to the printer first."
        if link.state != L.READY:
            return "The printer is not answering. Is the hood fully down?"
        if link.gate.unknown:
            return link.gate.unknown
        if worker.guard_gone:
            return GUARD_GONE
        if worker.in_the_way():
            return worker.in_the_way()
        if link.gate.stopped:
            return "Press Carry on at the top of the window first."
        if self._doing:
            return "Wait until the printer has finished what it is doing."
        if link.gate.state.heating:
            return "Turn the heat off first."
        return ""

    def _why_wait(self):
        """Why the next step of the test cannot start yet."""
        link = self._worker.link
        if link.state != L.READY or link.gate.unknown:
            return "Wait until the printer answers again. Is the hood fully down?"
        if self._worker.guard_gone:
            return GUARD_GONE
        if self.page in ("heat?", "guard?"):
            for at, part in enumerate(("nozzle", "bed")):
                degrees, below = self._reading and self._reading[at], T.START_BELOW[part]
                if degrees is None or degrees < 5:
                    return "Waiting for a temperature reading."
                if degrees >= below:
                    return (f"Wait until the {part} is under {below} °C. It is at {degrees} °C. Cooling can "
                            "take about 4 minutes.")
        return ""

    def _refresh_soon(self, *_):
        if not self._soon.isActive():
            self._soon.start()

    def _refresh(self, *_):
        done = self.done()
        testing, listed = self.test is not None, self.test is None and not self.at
        ready = self.step(done) == READY
        self.finished = ready and not testing
        heading, text, buttons, status = self._body(done)
        self.about.setText("Practice on the pretend printer. Nothing here counts for a real one."
                           if self.practice or not computer.MAC else
                           "Seven steps to your first print. You can stop after any of them and go on another day.")
        self.about.setVisible(self.practice or listed and not ready)
        for name, (state, title) in self.rows.items():
            now = name == self.step(done)
            state.setText("Now" if now else "Done" if name in done else "Later")
        self.list.setVisible(listed and (self._open or not ready))
        self.toggle.setVisible(listed and ready and not self._open)
        self.again.setVisible(listed and ready)
        self.back.setVisible(not testing and not listed)
        asks = self.asks
        if asks != self._announced:     # once, and not again with every second
            self._announced = asks
            if asks:
                self.announce("Press STOP now." if asks == "now" else self.going_on)
        self.big.setText("PRESS STOP NOW" if asks == "now" else heading)
        self.big.setVisible(bool(asks))
        self.left.setText(self._time)
        self.left.setVisible(asks == "now")
        self.heading.setText(heading)
        self.heading.setVisible(not asks)
        self.text.setText(text)
        self.text.setVisible(bool(text))
        self.note.setText(self._worker.as_it_is_now(self._note, "the app ended the test"))
        self.note.setVisible(listed and bool(self._note))
        self.check.setVisible(self._asks_to_tick(done))
        status = places.not_said_yet(status)
        self.status.setText(status)
        self.status.setVisible(bool(status))
        # A question about safety must not suggest its answer.
        role = "" if testing and self.page == "check_bed?" else "main"
        if self.main.property("role") != role:
            style.role(self.main, role)
            self.main.style().polish(self.main)
        for at, button in enumerate((self.main, self.other)):
            if at < len(buttons):
                button.setText(buttons[at][0])
                button.setEnabled(buttons[at][1])
            button.setVisible(at < len(buttons))
        hot = self.page in ("heat", "press", "cooling", "guard", "guard cooling", "guard?")
        self.reading.setVisible(testing and hot and self._reading is not None)
        if self._reading:
            nozzle, bed = self._reading
            self.reading.setText(f"Nozzle {nozzle} °C     Bed {'--' if bed is None else bed} °C")
        telling = not testing and self.at == STOP
        self.show_commands.setVisible(telling)
        self.show_commands.setText("Hide the commands" if not self.commands.isHidden()
                                   else "Show the commands")
        self.leave.setVisible(testing)
        self.leave.setEnabled(testing and not self.test._cancel.is_set())
        self.progressed.emit()

    def announce(self, text):
        """For VoiceOver, wherever it is."""
        QAccessible.updateAccessibility(QAccessibleAnnouncementEvent(self.window(), text))

    def _asks_to_tick(self, done):
        step = self.step(done)
        return self.test is None and (self.at == BEFORE == step
                                      or self.at == STOP and self._second and step in (STOP, READY))

    def _body(self, done):
        """(heading, text, [(button, whether it can be pressed, what it does)], status)"""
        step = self.step(done)
        if self.test is not None:
            return self._test_body()
        if not self.at:
            if step == READY:
                return "Set up is done", PRACTISED if self.practice else DONE, [], ""
            takes = f", {TAKES[step]}" if step in TAKES else ""
            return f"Next: {NAMES[step]}{takes}", "", [("Go to this step", True, lambda: self._turn(step))], ""
        return self._step_body(self.at, step, done)

    def _test_body(self):
        if self.test._cancel.is_set():
            return "Ending the test", "The app makes sure that the heat is off.", [], ""
        page = "stopping" if self.own_stop and self.page in ("lower", "heat", "press") else self.page
        heading, text, button = PAGES[page]
        if not button:
            return heading, text, [], ""
        why = self._why_wait()
        buttons = [(button, not why, self._next)]
        if page == "check_bed?":
            buttons.append(("No, or I am not sure", True, self._it_did_not_stop))
        return heading, text, buttons, why

    def _step_body(self, at, step, done):
        heading, sure = f"Step {self.number(at)} of {len(NAMES)}: {NAMES[at]}", self.check.isChecked()
        later = "" if at in done or at == step else (
            f"This step comes after step {self.number(step)}, \"{NAMES[step]}\".")
        if at == BEFORE:
            return (heading, f"{BE_READY}\n\n{NEVER_YET}",
                    [("Next", sure, self._said_ready)] if at == step else [], "")
        if at == STOP:
            if step not in (STOP, READY):
                return heading, INTRO, [], later or "Done. You can do it again once every step is done."
            if not self._second:
                again = ("\n\nDo it again after a repair, or if you doubt it. The printer is then locked "
                         "until it passes." if step == READY else "")
                return heading, INTRO + again, [("Next", True, lambda: self._turn(STOP, second=True))], ""
            why = self._why_no_test()
            return (heading, f"{BE_READY}\n\n{NEVER_YET}",
                    [("Start the Stop test", sure and not why, self.start_test)], why)
        text, buttons = ELSEWHERE[at]
        if at == CONNECT and not computer.MAC:
            text, buttons = computer.PRACTICE_ONLY, (("Start the pretend printer", PRACTISE),)
        if at == PROFILE and (self.practice or not computer.MAC):
            text, buttons = PRACTICE_PROFILE, (("Done", buttons[1][1]),)
        return heading, text, [(name, True, lambda what=what: self._go_on(at, what)) for name, what in buttons
                               if not later and (at == step or not what.startswith("mark:"))], later

    def how_far(self, step):
        """(words, whether it is done), for somebody who does it in another place."""
        done, which = step in self.done(), f"Step {self.number(step)} of {len(NAMES)}"
        return f"{which} is done." if done else f"{which}: {NAMES[step]}", done

    @staticmethod
    def number(step):
        return list(NAMES).index(step) + 1


PANEL, ORDER, PLACE = SetupPanel, 5, places.SET_UP
