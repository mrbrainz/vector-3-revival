"""The Print page: choosing a file, checking it, printing it and cooling down.

One of five pages shows, worked out each time from what is true now: see _page().
"""
import os
import time
from dataclasses import replace

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (QCheckBox, QFileDialog, QFrame, QGroupBox, QHBoxLayout, QLabel,
                               QProgressBar, QPushButton, QVBoxLayout, QWidget)

from .. import link as L
from .. import (bed_height, cooling, filament_left, notify, places, plastics, ports, print_words, printjob,
                proof, record, style)
from ..print_words import breakable, raising_left, short, time_left
from ..safety import too_warm
from ..worker import GUARD_AND_PRINT, GUARD_GONE, GUARD_HAD, NO_GUARD, about_guard
from . import picture
from .temperatures import unread
from .turned_out import TurnedOut

LID = ("Keep the Mac's lid open and its charger plugged in until the print has ended. The app keeps "
       "the Mac awake, but closing the lid still puts it to sleep: the print stops and the "
       "heaters may stay on.")
CHECKING = "Checking the file"
STOPPING = "Cancelling..."
CHANGED = ("The file or the bed height has changed since the check, so it is being checked again. "
           "Look it over, then press Print.")
ONE_FILE = "Drag one print file at a time. Nothing was changed."
A_FOLDER = "That is a folder. Drag the print file itself: it ends in .gcode."
WAIT = "Wait until the bed has cooled down before you take the part off."   # said better below
FIRST_LOOK = cooling.Heat(cooling.UNKNOWN, "Checking how hot it is",
                          "Treat the nozzle and the bed as hot. Keep the hood down.")
FIRST_SECONDS = 9.0     # it is looked at once a second, so these words last 10 seconds at most
READY, CHECK, PRINT, COOL_DOWN, FINISHED = "ready", "check", "print", "cool down", "finished"


def label(role=""):
    made = style.role(QLabel(), role)
    made.setWordWrap(True)
    made.setTextFormat(Qt.TextFormat.PlainText)
    return made


def group(*parts):
    """A widget with these under each other. A tuple is a row; None in it is empty space."""
    made = QWidget()
    column = QVBoxLayout(made)
    column.setContentsMargins(0, 0, 0, 0)
    for part in parts:
        if not isinstance(part, tuple):
            column.addWidget(part)
            continue
        row = QHBoxLayout()
        for each in part:
            if each is None:
                row.addStretch(1)
            else:
                row.addWidget(each, 1 if isinstance(each, QLabel) else 0)
        column.addLayout(row)
    return made


NOT_BEGUN = "The print did not start"
PRESS_CARRY_ON = "Press Carry on to use the printer again. It does not continue this print."


def guard_ended_it(words):
    """First what happened, as Past prints says it, and then what there is to do about it."""
    return (words.replace(NO_GUARD, GUARD_AND_PRINT).replace(GUARD_HAD, GUARD_AND_PRINT)
            .replace(f"{GUARD_AND_PRINT} It turns", f"{GUARD_AND_PRINT} The guard turns"))


def without_guard(ending, begun):
    """If the crash guard has ended: that, and what to do. Any other ending as it is."""
    if ending.kind != printjob.FAILED or about_guard(ending.detail) == ending.detail:
        return ending
    if not begun and ending.heaters_off:
        return replace(ending, heading=NOT_BEGUN, detail=GUARD_GONE)
    return replace(ending, detail=about_guard(ending.detail).replace(f"{GUARD_GONE} ", f"{GUARD_GONE}\n\n"))


class PrintingPanel(QGroupBox):
    _progressed = Signal(object)
    _checked = Signal(object, object)   # the Future, and (which check, the file's age when read)
    _finished = Signal(object)          # the Future of a print
    print_ended = Signal()              # however it ended, once the window shows it
    guide_wanted = Signal()
    carry_on_wanted = Signal()
    progressed = Signal()               # `standing` or `going_on` may have changed
    chooser_opened = Signal(object)     # the file dialog, for the window to keep off Stop
    past_wanted = Signal(str)           # the key of a print, to be opened in Past prints

    clock = None            # tests make time run faster

    def __init__(self, worker):
        super().__init__("Print a file")
        self._worker = worker
        self._path = None
        self._stamp = None              # of the file, to notice a newer version
        self._check = 0                 # counts the checks: only the newest one is shown
        self._checking = False          # the newest one has not come back yet
        self._job = None
        self._run = None
        self._ending = None
        self._off_late = False          # the heat went off only after the print had ended
        self._watch = ""                # what to say after a heater that stayed on by itself
        self._cooled = False            # and everything has been cool since then
        self._bed_up = False            # the nozzle may be touching that print, and can be freed
        self._tight = False             # it may, and is too tall to be freed that way
        self._restarts = 0              # how often the printer had restarted when that print ended
        self._told_bed = False          # as a notification
        self._stopped_it = False        # the printer has been stopped ever since that print
        self._held = False              # so Carry on is here: see hold()
        self._doing = ""
        self._nozzle = None             # the last reading
        self._unread = ""               # the sensor that the printer cannot read, if any
        self._under_way = False         # the print got as far as the printer
        self._begun = False             # and something was heated or moved
        self._laid = False              # there is plastic on the bed
        self._heating = []              # still to be warmed up before the first plastic
        self._cooling = None            # of the last print, from its start
        self._ended_at = None           # while the first readings after a print are waited for
        self._heat = None               # what `_cooling` says now
        self._recorder = None           # keeps each print for Past prints: see record_with()
        self._record = None             # of the last print
        self._kept = None               # its key there; "": it could not be kept; None: not yet
        self._told = False              # how it turned out has been answered, or skipped

        def button(text, clicked, role=""):
            made = style.role(QPushButton(text), role)
            made.clicked.connect(clicked)
            return made

        self.note = label("strong")     # about a drop, or a file that changed

        # Ready
        self.heading = label("heading")
        self.first = label()            # what stops a print, whatever the file
        self.choose = button("Choose a print file...", self._ask_for_file, "main")
        self.how = button("How to make one", self.guide_wanted)
        self.drop_here = style.role(QFrame(), "drop")
        inside = QVBoxLayout(self.drop_here)
        self.drag = label("subheading")
        self.drag.setText("Drag a print file here")
        self.drag.setAlignment(Qt.AlignmentFlag.AlignCenter)
        inside.addWidget(self.drag)
        inside.addWidget(self.choose, 0, Qt.AlignmentFlag.AlignCenter)
        need = label()
        need.setText("Need one? It comes from the slicer and ends in .gcode.")
        self.ready = group(self.heading, self.first, self.drop_here, (need, self.how))

        # Checking a file
        self.verdict = label("heading")
        self.file = style.role(style.ShortLabel(), "strong")
        self.facts = label()
        self.height = label("strong")   # the bed height that will be used
        self.findings = label()         # every refusal and warning, always in sight
        self.accept = QCheckBox(print_words.READ_THEM)
        self.clear_bed = QCheckBox("The bed is empty and the hood is down")
        self.print = button("Print", self._start, "main")
        self.why_not = label()
        self.other = button("Choose another file...", self._ask_for_file)
        self.more = button("", lambda: self._show_details(self.details.isHidden()))
        self.details = label()
        self.seen = picture.Canvas()    # before the boxes: is this the right part?
        self.no_picture = label()
        self.file_bed = label("strong")
        self.fumes = label()
        self.filament = label("strong")     # is there enough? It only tells, and blocks nothing
        self.before = group(self.verdict, self.file, self.facts, self.findings, self.height,
                            self.seen, self.no_picture, self.accept, self.clear_bed, self.file_bed,
                            self.fumes, self.filament, (self.print, self.why_not),
                            (self.other, self.more, None), self.details)
        for box in (self.accept, self.clear_bed):
            box.toggled.connect(self._refresh)

        # Printing
        self.left = label("number")
        self.phase = label("heading")
        self.printed = style.role(style.ShortLabel(), "strong")
        self.detail = label()
        self.bar = QProgressBar()
        self.cancel = button("Cancel the print", lambda: self._asking(True))
        self.sure = label()
        self.sure.setText("Cancel this print? It cannot be continued afterwards.")
        self.yes = button("Yes, cancel it", self._cancel)
        self.no = button("Keep printing", lambda: self._asking(False))
        self.during = group(self.left, self.phase, self.printed, self.detail, self.bar,
                            (self.cancel, None), self.sure, (self.yes, self.no, None))

        # Under Cancel and the note about the lid, so that it never pushes them away.
        self.filling = picture.Canvas()
        self.estimate = label()
        self.watching = group(self.filling, self.estimate)

        # Cooling down, and Finished. While a part cools, its lines stay when another file is chosen.
        self.ended = label("heading")
        self.ended_detail = label()
        self.press = label()
        self.press.setText(PRESS_CARRY_ON)
        self.carry_on = button("Carry on", self.carry_on_wanted, "main")
        self.stopped = group(self.press, (self.carry_on, None))
        self.cool = label("subheading")     # can the part come off?
        self.cool_detail = label()
        self.another = button("Print another file", self._put_away)
        self.again = button("Print this one again", lambda: self.load(self._path))
        self.after = group((self.another, self.again, None))
        self.asked = QVBoxLayout()          # how did it turn out? See record_with()
        self.kept = label()
        self.see_past = button("Open Past prints", lambda: self.past_wanted.emit(self._kept))
        self.kept_row = group((self.kept, self.see_past))
        self.lid = label()
        self.lid.setText(LID)
        whole = QVBoxLayout(self)
        for widget in (self.note, self.ended, self.ended_detail, self.stopped, self.cool, self.cool_detail):
            whole.addWidget(widget)
        whole.addLayout(self.asked)
        for widget in (self.kept_row, self.after, self.ready, self.before, self.during, self.lid, self.watching):
            whole.addWidget(widget)
        self.picture = picture.Picture(self, self.seen, self.filling)
        self.picture.news.connect(self._show_picture)
        self._show_details(False)
        self._say("")

        self._progressed.connect(self._note_progress)
        self._progressed.connect(self._show_progress)
        self._checked.connect(self._show_check)
        self._finished.connect(self._show_ending)
        worker.busy_changed.connect(self._show_doing)
        worker.material_changed.connect(self._material_changed)
        worker.reading.connect(self._show_reading)
        worker.stopped.connect(self._heat_news)
        worker.bed_lowered.connect(self._bed_is_down)
        # At once, on the thread that stops, so that a print knows it before it ends.
        worker.stopping.connect(self._note_stop, Qt.ConnectionType.DirectConnection)
        worker.claimed.connect(self._claim_changed)
        for news in (worker.state_changed, worker.restarted, worker.press_first_changed):
            news.connect(self._refresh)
        self._clock = QTimer(self, interval=1000)       # notices when readings stop coming
        self._clock.timeout.connect(self._show_cooling)
        self._asking(False)
        self._refresh()

    @property
    def running(self):
        return self._run is not None

    # ---- keeping it for Past prints ----------------------------------------
    def record_with(self, recorder):
        """Without this, prints are not kept. The window gives the one that Past prints has."""
        self._recorder = recorder
        self.turned_out = TurnedOut(recorder, neither="Skip")
        self.turned_out.answered.connect(self._answered)
        self.turned_out.failed.connect(self._not_kept)
        recorder.listed.connect(self._follow)
        recorder.left.connect(self._show_filament)
        self.asked.addWidget(self.turned_out)
        self._show_asked()

    def _note_stop(self, reason):
        """Not on the window's thread: only pass it on."""
        made = self._record
        if made is not None:
            made.stopping(reason, self._worker.closing)

    def _was_kept(self, made, key):
        if made is self._record:            # and not of a print before this one
            self._kept = key
            if key:
                self.turned_out.ask(key)
            self._show_asked()

    def _answered(self, _):
        self._told = True
        self._show_asked()

    def _not_kept(self):
        """Ask again, with what was typed and why it could not be saved."""
        self._told = False
        self._show_asked()

    def _follow(self, listed):
        """It may have been answered, changed or deleted in Past prints."""
        if not self._kept:
            return
        one = next((each for each in listed.prints if each.key == self._kept), None)
        if one is not None:
            self.turned_out.ask(one.key, one.turned_out, one.note)
            self._told = self._told or bool(self.turned_out.turned_out)
        self._show_asked()

    def _show_asked(self):
        """Only about a print that laid down plastic, and never while heat may still be on."""
        if self._recorder is None:
            return
        about = (self._page() in (COOL_DOWN, FINISHED) and self._laid and self._kept is not None
                 and self._kept not in self._recorder.deleted
                 and not self._worker.supervisor.danger)
        skipped = self._told and not self.turned_out.turned_out
        self.turned_out.setVisible(bool(about and self._kept and not skipped))
        self.kept_row.setVisible(bool(about and (self._told or not self._kept)))
        self.kept.setText("Kept in Past prints." if self._kept else
                          "This print could not be kept in Past prints.")
        self.see_past.setVisible(bool(self._kept))

    # ---- choosing and checking -------------------------------------------
    def _ask_for_file(self):
        dialog = QFileDialog(self, "Choose a print file", os.path.expanduser("~"),
                             "Print files (*.gcode *.gco *.g);;All files (*)")
        dialog.setFileMode(QFileDialog.FileMode.ExistingFile)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.setWindowModality(Qt.WindowModality.NonModal)    # keeps Stop within reach
        dialog.fileSelected.connect(self.load)
        dialog.show()
        self.chooser_opened.emit(dialog)

    def can_take(self, files):
        """Whether files dragged on to the page may be dropped. Never while the printer is used."""
        return bool(files) and all(files) and self.choose.isEnabled()

    def drop(self, files):
        """The same check as for a chosen file. Anything but one file changes nothing."""
        if not self.can_take(files):
            return
        if len(files) > 1:
            self._say(ONE_FILE)
        elif os.path.isdir(files[0]):
            self._say(A_FOLDER)
        else:
            self.load(files[0])

    def _say(self, words):
        self.note.setText(words)
        self.note.setVisible(bool(words))

    def _put_away(self):
        """From how the last print ended, back to the start."""
        if self._run is None:
            self._path = self._job = self._ending = None
            self.picture.clear()
            self._refresh()

    def load(self, path):
        """Read and check the file. Called again if the material or the file changes."""
        if self._run is not None:
            return
        self._path, self._job, self._ending = path, None, None
        self._check += 1                # whatever is still being checked does not count any more
        self._checking = False
        self.picture.clear()
        self._say("")
        self._show_details(False)
        for box in (self.accept, self.clear_bed):
            box.setChecked(False)
        material = self._worker.link.gate.material
        # While another job has the printer, the check waits: see _claim_changed.
        if material is not None and not self._worker.in_the_way():
            check, stamp = self._check, self._stamp_of(path)
            self._checking = True
            limits = self._worker.limits
            done = self._worker.submit(
                lambda _: printjob.load(path, material.name, limits), CHECKING)
            done.add_done_callback(lambda future: self._send(self._checked, future, (check, stamp)))
        self._refresh()

    def _stamp_of(self, path):
        """What the check depended on: the file, and the bed height at the time."""
        try:
            found = os.stat(path)
            return found.st_mtime_ns, found.st_size, found.st_ino, self._heights()
        except OSError:
            return None

    def _heights(self):
        """The bed height the gate goes by, and the saved one."""
        limits = self._worker.limits
        try:
            return limits.z_bottom, bed_height.saved(limits.usual_z_bottom)
        except (OSError, ValueError) as problem:
            return limits.z_bottom, str(problem)        # the check refuses it, and says why

    def _show_check(self, future, source):
        check, stamp = source
        material = self._worker.link.gate.material
        if check != self._check or self._run is not None:
            return                      # a newer check, or another file
        self._checking = False
        if not future.cancelled() and not future.exception():
            job = future.result()
            if material is not None and job.material == material.name:
                self._job, self._stamp = job, stamp
                if job.check.ok:
                    self.picture.show(job.check.part, short(job.name))
        self._refresh()

    @property
    def _waiting(self):
        """A file is chosen and not printed yet, so the check is kept up to date."""
        return bool(self._path) and self._run is None and self._ending is None

    def _material_changed(self, name):
        """The check depends on the material."""
        if self._waiting and not (self._job and self._job.material == name):
            self.load(self._path)
        self._refresh()

    def _claim_changed(self, job):
        if not job and self._waiting and self._job is None:
            self.load(self._path)               # chosen while something else was going on
        self._refresh()

    # ---- printing --------------------------------------------------------
    def _start(self):
        if self._why_not():
            return
        had_keys = self._has_keys()
        if self._stamp_of(self._path) != self._stamp:
            self.load(self._path)
            self._say(CHANGED)
            return
        claim = self._worker.claim(places.THE_PRINT)
        if claim is None:
            return
        self._worker.plastic_goes_in(self._job.material)
        self._ending = None
        self._off_late = self._cooled = self._stopped_it = False
        self._bed_up = self._tight = self._told_bed = False
        self._watch = ""
        self._under_way = self._begun = self._laid = False
        self._clock.stop()
        self._cooling = cooling.Cooling(self._job.name, self._worker.supervisor.port,
                                        self._job.material)
        self._kept, self._told, made = None, False, None
        if self._recorder is not None:
            made = record.Record(self._recorder, self._job, self._worker.supervisor.port,
                                 lambda key: self._was_kept(made, key), self.clock or time.monotonic)
        self._record = made

        def tell(progress):
            if made is not None:
                made.noticed(progress)
            self._send(self._progressed, progress)
        run = self._run = printjob.PrintRun(self._worker.supervisor, self._job, self.accept.isChecked(),
                                            on_progress=tell, clock=self.clock)
        for box in (self.accept, self.clear_bed):
            box.setChecked(False)               # to be ticked again for the next print
        self._asking(False)
        self._say("")
        self._heating = print_words.first_heating(self._job.steps)
        self.printed.setText(self._job.name)
        self._show_progress(printjob.Progress(printjob.GETTING_READY,
                                              seconds_left=self._job.seconds))
        self.picture.fill(0)                    # all of it is still to come
        claim.submit_last(lambda _: made.run(run) if made else run.run(), "Printing").add_done_callback(
            lambda future: self._send(self._finished, future))
        self._refresh()
        if had_keys:
            self.printed.setFocus()

    def _has_keys(self):
        """The keyboard is on this page. When what has it hides, Qt may give it to STOP on a
        Mac, and Space would then stop the print. So each time it goes to a label."""
        return self.isVisible() and self.isAncestorOf(self.window().focusWidget())

    def _asking(self, asking):
        if self._has_keys():
            self.printed.setFocus()
        self.cancel.setVisible(not asking)
        for widget in (self.sure, self.yes, self.no):
            widget.setVisible(asking)

    def _cancel(self):
        self._asking(False)
        if self._run is not None:
            self._run.cancel()
            self.cancel.setEnabled(False)
            self.left.setText("")       # the list and the strip read it too
            self.left.hide()
            self.phase.show()
            self.phase.setText(STOPPING)
            self.detail.setText("The printer finishes the move it is making first, which can take "
                                "up to a minute. STOP, at the top, is quicker.")
            self.progressed.emit()

    def _note_progress(self, progress):
        self._under_way = True
        self._begun = self._begun or progress.phase != printjob.GETTING_READY
        self._laid = self._laid or progress.phase == printjob.PRINTING

    def _show_progress(self, progress):
        if self._run is None or not self.cancel.isEnabled() and self.phase.text() == STOPPING:
            return
        self.phase.setText(progress.phase)
        self.bar.setValue(progress.percent)
        printing = progress.phase == printjob.PRINTING
        left = time_left(progress.seconds_left, progress.left_is_sure)
        self.left.setText(left if printing else "")
        self.left.setVisible(bool(self.left.text()))
        self.phase.setVisible(not self.left.text())     # the time says enough
        if progress.part:
            words = f"{self._warming(progress)} {left.replace(' left', '')} of printing to go."
        elif printing:
            words = ("" if not left else "This is an estimate." if progress.left_is_sure else
                     "The app gets a better idea as the print goes on.")
        else:
            words = {printjob.HOMING: "The head and the bed move to their end positions.",
                     printjob.RAISING: raising_left(progress.raising)}.get(progress.phase, "")
        self.detail.setText(words)
        self.picture.fill(progress.line)
        self.progressed.emit()

    def _warming(self, progress):
        if self._laid:
            return f"Printing goes on when the {progress.part} reaches {progress.target:g} °C."
        while len(self._heating) > 1 and self._heating[0][0] != progress.part:
            self._heating.pop(0)            # that part is warm: on to the next
        return print_words.warming(self._heating or [(progress.part, progress.target)])

    @property
    def going_on(self):
        """The print in a few words, for the other places. "" if there is none."""
        if not self.running:
            return ""
        if self.phase.text() == STOPPING:
            return "Cancelling the print"
        now = self.left.text() or self.phase.text().rstrip(".")
        now = now[:1].lower() + now[1:]
        return "Printing" if now in ("", "printing") else f"Printing, {now}"

    def _show_reading(self, reading):
        if self._cooling and self._same_printer():
            self._cooling.read(reading, self._now())
        self._show_cooling()
        before, self._nozzle = self._nozzle, reading.nozzle
        unread_before, self._unread = self._unread, unread(reading)
        if too_warm(before) != too_warm(self._nozzle) or unread_before != self._unread:
            self._refresh()

    def _show_ending(self, future):
        had_keys = self._has_keys()
        self._run = None
        self.cancel.setEnabled(True)
        self._asking(False)
        if future.cancelled():
            self._ending = printjob.Ending(printjob.STOPPED, "The print did not start",
                                           "Nothing was sent to the printer.", True,
                                           bed=printjob.NOT_MOVED, plastic=False)
        elif future.exception():        # refused before anything was sent
            self._ending = printjob.Ending(printjob.FAILED, "The print did not start",
                                           about_guard(str(future.exception())), True,
                                           bed=printjob.NOT_MOVED, plastic=False)
        else:
            self._ending = without_guard(future.result(), self._begun)
        self._bed_up = (self._ending.kind != printjob.FINISHED and self._ending.bed == printjob.NOT_LOWERED
                        and self._fits_under())
        self._tight = (self._ending.plastic and self._ending.bed != printjob.LOWERED
                       and not self._fits_under())
        self._restarts = self._worker.link.restarts
        self._stopped_it = self.went_wrong and self._worker.link.gate.stopped
        if self._under_way:
            self._cooling.begin()
            self._ended_at = self._now()
            self._clock.start()
        else:
            self._cooling = None        # nothing got warm
        self._heat_news(self._worker.supervisor.last_stop)
        if had_keys:
            self.ended.setFocus()
        self._notify_ending(future)
        self.print_ended.emit()

    @property
    def went_wrong(self):
        """The last print was stopped or has failed after it began."""
        return (self._ending is not None and self._ending.heading != NOT_BEGUN
                and self._ending.kind in (printjob.STOPPED, printjob.FAILED))

    @property
    def tells_stop(self):
        """The printer is stopped, and this page says why."""
        return self._stopped_it and self._ending is not None

    @property
    def how_it_went(self):
        """For the strip, in the words of this page's heading. "" until the print has ended."""
        return self._ending.heading if self.tells_stop else ""

    @property
    def lost_by_restart(self):
        return self.tells_stop and self._ending.lost == printjob.RESTARTED

    def same_restart(self):
        """The app can hear once more of the restart that ended the print, and stops again.
        That is no news: the page tells it, and has Carry on again. True if it was that."""
        same = (self._ending is not None and self._ending.lost == printjob.RESTARTED
                and self._worker.link.restarts == self._restarts)
        self._stopped_it = self._stopped_it or same
        return same

    def _fits_under(self):
        """Not a part so tall that it could touch the nozzle with the bed at the bottom. The
        app does not lower the bed under those by itself either."""
        size = self._job.check.summary.size
        return not size or size[2] <= self._worker.limits.z_bottom - printjob.BACKS_OFF

    def _bed_is_down(self):
        if self.running:
            return
        self._bed_up = False
        if self._ending is not None and self._ending.bed == printjob.NOT_LOWERED:
            self._ending = replace(self._ending, bed=printjob.LOWERED)
        self._refresh()

    def hold(self, held):
        """Whether Carry on is on this page. The window knows, as it shows it elsewhere."""
        if held == self._held:
            return
        if self.carry_on.hasFocus():
            self.ended.setFocus()
        self._held = held
        self._show_page()

    def watch_the_heat(self, words):
        """The next words about the heat, after a heater had stayed on by itself."""
        self._watch = words
        self._refresh()

    @property
    def says_heat_is_off(self):
        return self._ending is not None and not self.running and "heaters are off" in self.ended_detail.text()

    def carried_on(self):
        """What stops the printer from now on has nothing to do with that print."""
        self._stopped_it = False

    def _notify_ending(self, future):
        """Not for what the person has just done, unless the heat may still be on."""
        ending, name = self._ending, notify.plain(self._job.name)
        if not self._under_way:
            return
        if ending.kind == printjob.FINISHED:
            notify.tell(ending.heading, f"{name}. It is still hot: keep the hood down for now.")
        elif self._worker.supervisor.danger or not ending.heaters_off:
            notify.tell("The print has failed", f"{name}. The heaters may still be on. Switch the "
                        "printer off at its power switch now.")
        elif future.exception() or ending.kind == printjob.FAILED and not self._worker.closing:
            notify.tell(ending.heading, f"{name}. Vector 3 says what happened.")

    # ---- cooling down ----------------------------------------------------
    def _now(self):
        return (self.clock or cooling.clock)()

    def _same_printer(self):
        return self._worker.supervisor.port == self._cooling.port

    def _no_reading(self):
        """Why the printer cannot say how hot it is, or ""."""
        worker = self._worker
        if worker.supervisor.danger:
            return "The heaters may still be on."
        if worker.link.state == L.NOT_ANSWERING:
            return cooling.HOOD_UP
        if worker.link.state != L.READY:
            return "The printer is not connected. Connect it first, under Printer."
        return ""

    def _show_cooling(self, *_):
        """Can the part come off? Says so once as a Mac notification too."""
        if self._cooling and not self.running:
            busy = self._worker.in_the_way()
            if not self._same_printer() or busy and self._cooling.announced:
                self._cooling = None    # another printer, or the part is off and work goes on
        heat = None
        if self._cooling and not self.running:
            heat = self._first_look(self._cooling.say(self._now(), self._no_reading(), busy))
            self._cooled = self._cooled or heat.kind == cooling.COOL
        if heat is not None and not self._laid:
            heat = None                 # there is no part to take off
        elif heat is not None:
            if heat.kind == cooling.COOL and self._bed_up:
                heat = heat._replace(heading=print_words.LOWER_FIRST, detail=print_words.lower_first(
                    self._worker.link.gate.stopped))
            elif heat.kind == cooling.COOL and self._tight:
                heat = heat._replace(detail=f"{heat.detail} {print_words.MAY_TOUCH}")
            self.cool.setText(heat.heading)
            about = "" if self._ending else f"About the last print, {notify.plain(short(self._cooling.name))}. "
            self.cool_detail.setText(breakable(about + heat.detail))
            if heat.kind == cooling.COOL and self._bed_up:
                if not self._told_bed:
                    self._told_bed = True
                    notify.tell("The print has cooled", f"{notify.plain(self._cooling.name)}. Lower the bed "
                                "before you take it off. Vector 3 says how.")
            elif heat.kind == cooling.COOL and not self._cooling.announced:
                self._cooling.announced = True
                notify.tell(heat.heading, f"{notify.plain(self._cooling.name)}. The bed is at "
                            f"{self._cooling.bed.degrees} °C and the nozzle at "
                            f"{self._cooling.nozzle.degrees} °C.")
        if self._cooling is None or self.running:
            self._clock.stop()
        self._heat = heat
        self._show_ended()
        self._show_page()
        self._show_asked()

    def _first_look(self, heat):
        """Just after a print there is no new reading yet, which is no fault. Only the words
        differ, and only until the first reading or the first sign that something is wrong."""
        if self._ended_at is None:
            return heat
        sensors = self._cooling.bed, self._cooling.nozzle
        if (heat.kind == cooling.UNKNOWN and not self._no_reading() and self._ending
                and self._ending.heaters_off and not any(sensor.odd for sensor in sensors)
                and 0 <= self._now() - self._ended_at < FIRST_SECONDS):
            return FIRST_LOOK
        self._ended_at = None
        return heat

    def _heat_news(self, stopped):
        """The heaters may be reached only after the print has ended."""
        ending = self._ending
        if ending and not ending.heaters_off and stopped and stopped.heaters_off:
            self._ending, self._off_late = replace(ending, heaters_off=True), True
        self._refresh()

    # ---- showing it ------------------------------------------------------
    def _show_doing(self, doing):
        self._doing = doing
        if (not doing and self._job and self._stamp and self._waiting
                and self._stamp[-1] != self._heights()):
            self.load(self._path)       # a new bed height was saved: never show the old one
        self._refresh()

    def _printer_not_ready(self):
        """Why nothing could be printed now, whatever the file. The nozzle comes last."""
        worker = self._worker
        if worker.supervisor.danger:
            return "The heaters may still be on."
        if worker.link.state != L.READY:
            return "Connect the printer first."
        if worker.link.gate.unknown:
            return worker.link.gate.unknown
        locked = proof.why_not_print(worker.supervisor.port, worker.limits)
        if locked:
            return locked
        if worker.guard_gone:
            return GUARD_GONE
        if worker.link.gate.stopped:
            return worker.press_first
        if self._unread:
            return f"The printer cannot read the {self._unread} temperature. See Printer in the list."
        if self._doing:
            return f"Wait for the printer: {self._doing.lower()}..."
        return ""

    def _why_nothing(self):
        """Why no file at all could be printed now, or "". The same for the page and the list."""
        worker = self._worker
        if worker.in_the_way() and not worker.supervisor.danger:
            return worker.in_the_way()
        if self._printer_not_ready():
            return self._printer_not_ready()
        if worker.link.gate.material is None:
            return "Choose the plastic first, under Filament: the check depends on it."
        return too_warm(self._nozzle)

    @property
    def standing(self):
        """One short line for the list of places. Ready: nothing but the person's own file
        and ticks is still needed."""
        if self.running:
            if self.phase.text() == STOPPING:
                return "Cancelling"
            return print_words.in_the_list(self.left.text()) or "Printing"
        if (self._page() == COOL_DOWN and (self._heat.kind == cooling.WAITING or self._heat is FIRST_LOOK)
                and not self._printer_not_ready()):
            return "Cooling down"
        file_stops_it = self._waiting and (self._job is None or not self._job.check.ok)
        return "Not ready" if file_stops_it or self._why_nothing() else "Ready"

    def _why_not(self):
        """Why Print cannot be pressed, or "" if it can."""
        worker = self._worker
        if self._path is None:
            return "Choose a file made by the slicer. It ends in .gcode."
        if worker.link.gate.material is None:
            return "Choose the plastic first, under Filament: the check depends on it."
        if worker.in_the_way():
            return worker.in_the_way()
        if self._checking or self._doing == CHECKING:
            return "Checking the file..."
        if self._job is None:
            return "The file has not been checked. Choose it again."
        if not self._job.check.ok:
            return "This file cannot be printed."
        if self._printer_not_ready():
            return self._printer_not_ready()
        unread_warnings = self._job.check.warnings and not self.accept.isChecked()
        if unread_warnings and not self.clear_bed.isChecked():
            return "Tick both boxes first."
        if unread_warnings:
            return "Read the warnings, then tick the box."
        if not self.clear_bed.isChecked():
            return "Check the printer, then tick the box."
        return too_warm(self._nozzle)

    def _page(self):
        if self.running:
            return PRINT
        if self._ending is not None:
            return COOL_DOWN if self._heat and self._heat.kind != cooling.COOL else FINISHED
        return CHECK if self._path else READY

    def _show_ended(self):
        ending = self._ending
        if ending is None:
            return
        self.ended.setText(ending.heading)
        if ending.heading == NOT_BEGUN:
            words = self._worker.as_it_is_now(ending.detail, "the print did not start")
        elif ending.kind == printjob.FINISHED:
            words = ending.detail.replace(WAIT, "").strip() if self._cooling else ending.detail
        else:
            words = guard_ended_it(self._worker.as_it_is_now(about_guard(print_words.how_it_ended(
                ending, self._cooled, self._worker.link.state != L.DISCONNECTED, self._off_late,
                self._watch, self._cooled and self._bed_up)),
                "the app stopped the print"))
        advice = plastics.too_cool(self._job.material, words) if self._job else ""
        self.ended_detail.setText(breakable("\n".join(filter(None, (words, advice)))))

    def _show_page(self):
        page, cool = self._page(), self._heat is not None
        for part, pages in ((self.ready, (READY,)), (self.before, (CHECK,)), (self.during, (PRINT,)),
                            (self.watching, (PRINT,)),
                            (self.stopped, (COOL_DOWN, FINISHED) if self._held else ()),
                            (self.after, () if self._held else (COOL_DOWN, FINISHED)), (self.ended, (COOL_DOWN, FINISHED)),
                            (self.ended_detail, (COOL_DOWN, FINISHED))):
            part.setVisible(page in pages)
        self.cool.setVisible(cool)
        self.cool_detail.setVisible(cool)
        # The biggest words: how it ended, until the part can come off or nobody knows.
        nobody_knows = (cool and self._heat.kind == cooling.UNKNOWN and self._heat is not FIRST_LOOK
                        and not self._worker.supervisor.danger)
        off = page == FINISHED and cool or nobody_knows
        for widget, role in ((self.ended, "strong" if off else "heading"),
                             (self.cool, "heading" if off else "subheading"),
                             (self.another, "main" if page == FINISHED and not (cool and self._bed_up) else "")):
            if widget.property("role") != role:
                style.role(widget, role)
                widget.style().polish(widget)

    def _show_filament(self, *_):
        """Asked again each time, as the amount can change while the file is open."""
        words, answer, job = "", "", self._job
        left = self._recorder.spools.get(job.material) if self._recorder and job else None
        port = self._worker.supervisor.port
        practice = bool(port) and not ports.is_real(port)       # which uses none
        if left is not None and job.check.ok and not practice:
            words, answer = print_words.enough_left(left, job.check.summary.filament_mm)
        style.change_role(self.filament, "" if answer == filament_left.CANNOT_TELL else "strong")
        self.filament.setText(words.replace(" g", "\N{NO-BREAK SPACE}g"))
        self.filament.setVisible(bool(words))
        self.print.setText("Print anyway" if answer == filament_left.NOT_ENOUGH else "Print")

    def _show_picture(self):
        """Only words and pictures: whether a file may be printed never depends on this."""
        ok = bool(self._job and self._job.check.ok)
        some = self.picture.state != picture.NOTHING
        self.seen.setVisible(ok and some)
        self.no_picture.setVisible(ok and not some)
        self.no_picture.setText(print_words.NO_PICTURE if self._why_nothing() else
                                f"{print_words.NO_PICTURE} {print_words.STILL}")
        self.filling.setVisible(some)
        self.estimate.setText(print_words.ESTIMATE if some else print_words.NO_PICTURE)

    def _show_details(self, shown):
        self.details.setVisible(shown)
        self.more.setText("Hide the details" if shown else "All the details")

    def _refresh(self, *_):
        running, job = self.running, self._job
        ok, warnings = bool(job and job.check.ok), job.check.warnings if job else ()
        first = self._why_nothing()
        self.heading.setText("Not ready to print yet" if first else "Ready to print")
        self.first.setText(first)
        self.first.setVisible(bool(first))
        for button in (self.choose, self.other, self.again, self.another):
            button.setEnabled(not running and not self._doing and not self._worker.in_the_way())

        self.verdict.setText(
            CHECKING if self._checking else "Not checked yet" if not job else
            "Do not print this file" if not ok else
            "Read this before you print" if warnings else "This file is good to print")
        self.file.setText(os.path.basename(self._path) if self._path else "")
        self.facts.setText(print_words.facts(job.check.summary) if ok else "")
        self.findings.setText(print_words.problems(job.check) if job else "")
        self.height.setText(breakable(job.height.text) if job else "")
        for widget in (self.facts, self.findings, self.height):
            widget.setVisible(bool(widget.text()))
        self.accept.setText(print_words.anyway(warnings))
        self.accept.setVisible(bool(ok and warnings))
        self.clear_bed.setVisible(ok)
        self.file_bed.setText(plastics.file_bed(
            job.material, max(job.check.summary.bed_temps, default=0)) if job else "")
        self.fumes.setText(plastics.fumes(job.material) if job else "")
        for widget in (self.file_bed, self.fumes):
            widget.setVisible(bool(ok and widget.text()))
        self.more.setVisible(job is not None)
        self.details.setText(print_words.details(job.name, job.check) if job else "")
        if not job:
            self._show_details(False)
        self._show_filament()
        why_not = self._why_not()
        self.print.setEnabled(not why_not)
        self.why_not.setText(why_not)
        self.lid.setVisible(running or ok and self._ending is None)
        self._show_picture()
        self._show_cooling()
        self.progressed.emit()

    @staticmethod
    def _send(signal, *values):
        """From any thread."""
        try:
            signal.emit(*values)
        except RuntimeError:
            pass                        # the window is already gone


PANEL, ORDER, PLACE = PrintingPanel, 60, places.PRINT
