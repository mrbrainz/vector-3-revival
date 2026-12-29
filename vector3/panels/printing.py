"""Choosing a print file, checking it, printing it and cancelling it."""
import os

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (QCheckBox, QFileDialog, QGroupBox, QHBoxLayout, QLabel,
                               QProgressBar, QPushButton, QVBoxLayout, QWidget)

from .. import link as L
from .. import bed_height, cooling, notify, places, printjob, proof, style
from ..safety import too_warm
from .temperatures import unread

LID = ("Keep the Mac's lid open and its charger plugged in until the print has ended. The app keeps "
       "the Mac awake, but closing the lid still puts it to sleep: the print stops and the "
       "heaters may stay on.")
CHECKING = "Checking the file"
WAIT = "Wait until the bed has cooled down before you take the part off."   # said better below


def label(role=""):
    made = style.role(QLabel(), role)
    made.setWordWrap(True)
    made.setTextFormat(Qt.TextFormat.PlainText)
    return made


def time_left(seconds):
    """An estimate, so never more exact than it deserves."""
    if seconds is None:
        return ""
    minutes = seconds / 60
    if minutes < 1:
        return "Less than a minute left"
    minutes = round(minutes) if minutes < 20 else 5 * round(minutes / 5)
    hours, rest = divmod(minutes, 60)
    words = " ".join(filter(None, (f"{hours} h" if hours else "", f"{rest} min" if rest else "")))
    return f"About {words} left"


def raising_left(seconds):
    return (f"It comes up slowly, so that it does not stick. About {max(1, round((seconds or 0) / 10))}0 "
            "seconds to go.")


class PrintingPanel(QGroupBox):
    _progressed = Signal(object)
    _checked = Signal(object, object)   # the Future, and the file's age when it was read
    _finished = Signal(object)          # the Future of a print
    print_ended = Signal()              # however it ended, once the window shows it
    guide_wanted = Signal()

    clock = None            # tests make time run faster

    def __init__(self, worker):
        super().__init__("Print a file")
        self._worker = worker
        self._path = None
        self._stamp = None              # of the file, to notice a newer version
        self._job = None
        self._run = None
        self._ending = None
        self._doing = ""
        self._nozzle = None             # the last reading
        self._unread = ""               # the sensor that the printer cannot read, if any
        self._under_way = False         # the print got as far as the printer
        self._laid = False              # there is plastic on the bed
        self._cooling = None            # of the last print, from its start

        self.choose = QPushButton("Choose a print file...")
        self.choose.clicked.connect(self._ask_for_file)
        self.file = label("strong")
        top = QHBoxLayout()
        top.addWidget(self.choose)
        top.addWidget(self.file, 1)
        self.how = QPushButton("How to make one")
        self.how.clicked.connect(self.guide_wanted)
        top.addWidget(self.how)

        self.height = label("strong")     # the bed height that will be used
        self.findings = label()
        self.accept = QCheckBox("I have read the warnings and want to print it anyway")
        self.clear_bed = QCheckBox("The bed is empty and the hood is down")
        self.lid = label()
        self.lid.setText(LID)
        self.print = style.role(QPushButton("Print"), "main")
        self.print.clicked.connect(self._start)
        self.why_not = label()
        go = QHBoxLayout()
        go.addWidget(self.print)
        go.addWidget(self.why_not, 1)
        self.before = QWidget()
        layout = QVBoxLayout(self.before)
        layout.setContentsMargins(0, 0, 0, 0)
        for widget in (self.height, self.findings, self.accept, self.clear_bed):
            layout.addWidget(widget)
        layout.addLayout(go)
        for box in (self.accept, self.clear_bed):
            box.toggled.connect(self._refresh)

        self.phase = label("heading")
        self.detail = label()
        self.bar = QProgressBar()
        self.temperatures = label()
        self.cancel = QPushButton("Cancel the print")
        self.cancel.clicked.connect(lambda: self._asking(True))
        self.sure = label()
        self.sure.setText("Cancel this print? It cannot be continued afterwards.")
        self.yes = QPushButton("Yes, cancel it")
        self.yes.clicked.connect(self._cancel)
        self.no = QPushButton("Keep printing")
        self.no.clicked.connect(lambda: self._asking(False))
        buttons = QHBoxLayout()
        buttons.addWidget(self.cancel)
        buttons.addWidget(self.sure, 1)
        buttons.addWidget(self.yes)
        buttons.addWidget(self.no)
        buttons.addStretch()
        self.during = QWidget()
        layout = QVBoxLayout(self.during)
        layout.setContentsMargins(0, 0, 0, 0)
        for widget in (self.phase, self.detail, self.bar, self.temperatures):
            layout.addWidget(widget)
        layout.addLayout(buttons)

        self.ended = label("subheading")
        self.ended_detail = label()
        self.cool = label("subheading")     # can the part come off?
        self.cool_detail = label()
        whole = QVBoxLayout(self)
        for widget in (self.ended, self.ended_detail, self.cool, self.cool_detail):
            whole.addWidget(widget)
        whole.addLayout(top)
        whole.addWidget(self.before)
        whole.addWidget(self.during)
        whole.addWidget(self.lid)

        self._progressed.connect(self._note_progress)
        self._progressed.connect(self._show_progress)
        self._checked.connect(self._show_check)
        self._finished.connect(self._show_ending)
        worker.busy_changed.connect(self._show_doing)
        worker.material_changed.connect(self._material_changed)
        worker.reading.connect(self._show_reading)
        worker.stopped.connect(self._heat_news)
        worker.claimed.connect(self._claim_changed)
        for news in (worker.state_changed, worker.restarted):
            news.connect(self._refresh)
        self._clock = QTimer(self, interval=1000)       # notices when readings stop coming
        self._clock.timeout.connect(self._show_cooling)
        self._asking(False)
        self._refresh()

    @property
    def running(self):
        return self._run is not None

    # ---- choosing and checking -------------------------------------------
    def _ask_for_file(self):
        dialog = QFileDialog(self, "Choose a print file", os.path.expanduser("~"),
                             "Print files (*.gcode *.gco *.g);;All files (*)")
        dialog.setFileMode(QFileDialog.FileMode.ExistingFile)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.setWindowModality(Qt.WindowModality.NonModal)    # keeps Stop within reach
        dialog.fileSelected.connect(self.load)
        dialog.show()

    def load(self, path):
        """Read and check the file. Called again if the material or the file changes."""
        if self._run is not None:
            return
        self._path, self._job, self._ending = path, None, None
        for box in (self.accept, self.clear_bed):
            box.setChecked(False)
        material = self._worker.link.gate.material
        # While another job has the printer, the check waits: see _claim_changed.
        if material is not None and not self._worker.in_the_way():
            stamp = self._stamp_of(path)
            limits = self._worker.limits
            done = self._worker.submit(
                lambda _: printjob.load(path, material.name, limits), CHECKING)
            done.add_done_callback(lambda future: self._send(self._checked, future, (path, stamp)))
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
        path, stamp = source
        material = self._worker.link.gate.material
        if path != self._path or self._run is not None:
            return                      # another file was chosen meanwhile
        if not future.cancelled() and not future.exception():
            job = future.result()
            if material is not None and job.material == material.name:
                self._job, self._stamp = job, stamp
        self._refresh()

    def _material_changed(self, name):
        """The check depends on the material."""
        if self._path and self._run is None and not (self._job and self._job.material == name):
            self.load(self._path)
        self._refresh()

    def _claim_changed(self, job):
        if not job and self._path and self._job is None and self._run is None:
            self.load(self._path)               # chosen while something else was going on
        self._refresh()

    # ---- printing --------------------------------------------------------
    def _start(self):
        if self._why_not():
            return
        if self._stamp_of(self._path) != self._stamp:
            self.load(self._path)
            self.why_not.setText("The file or the bed height has changed since the check, so it is being "
                                 "checked again. Look it over, then press Print.")
            return
        claim = self._worker.claim("The print")
        if claim is None:
            return
        self._ending = None
        self._under_way = self._laid = False
        self._clock.stop()
        self._cooling = cooling.Cooling(self._job.name, self._worker.supervisor.port)
        run = self._run = printjob.PrintRun(
            self._worker.supervisor, self._job, self.accept.isChecked(),
            on_progress=lambda progress: self._send(self._progressed, progress), clock=self.clock)
        for box in (self.accept, self.clear_bed):
            box.setChecked(False)               # to be ticked again for the next print
        self._asking(False)
        self.temperatures.setText("")
        self._show_progress(printjob.Progress(printjob.GETTING_READY,
                                              seconds_left=self._job.seconds))
        claim.submit_last(lambda _: run.run(), "Printing").add_done_callback(
            lambda future: self._send(self._finished, future))
        self._refresh()

    def _asking(self, asking):
        self.cancel.setVisible(not asking)
        for widget in (self.sure, self.yes, self.no):
            widget.setVisible(asking)

    def _cancel(self):
        self._asking(False)
        if self._run is not None:
            self._run.cancel()
            self.cancel.setEnabled(False)
            self.phase.setText("Cancelling...")
            self.detail.setText("The printer finishes the move it is making first, which can take "
                                "up to a minute. STOP, at the top, is quicker.")

    def _note_progress(self, progress):
        self._under_way = True
        self._laid = self._laid or progress.phase == printjob.PRINTING

    def _show_progress(self, progress):
        if self._run is None or not self.cancel.isEnabled() and self.phase.text() == "Cancelling...":
            return
        self.phase.setText(progress.phase)
        self.bar.setValue(progress.percent)
        left = time_left(progress.seconds_left)
        if progress.part:
            left = (f"Printing starts when the {progress.part} reaches {progress.target:g} °C."
                    if progress.percent == 0 else
                    f"Printing goes on when the {progress.part} reaches {progress.target:g} °C.")
            left += f" {time_left(progress.seconds_left).replace(' left', '')} of printing to go."
        elif progress.phase != printjob.PRINTING:
            left = {printjob.HOMING: "The head and the bed move to their end positions.",
                    printjob.RAISING: raising_left(progress.raising)}.get(progress.phase, "")
        elif left:
            left += ". This is an estimate and gets better as the print goes on."
        self.detail.setText(left)

    def _show_reading(self, reading):
        if self._cooling and self._same_printer():
            self._cooling.read(reading, self._now())
        self._show_cooling()
        before, self._nozzle = self._nozzle, reading.nozzle
        unread_before, self._unread = self._unread, unread(reading)
        if too_warm(before) != too_warm(self._nozzle) or unread_before != self._unread:
            self._refresh()
        def words(name, degrees, target):
            heat = f"set to {target:g} °C" if target > 0 else "off"
            return f"{name} {'--' if degrees is None else f'{degrees} °C'} ({heat})"
        self.temperatures.setText(words("Nozzle", reading.nozzle, reading.nozzle_target) + "     "
                                  + words("Bed", reading.bed, reading.bed_target))

    def _show_ending(self, future):
        self._run = None
        self.cancel.setEnabled(True)
        self._asking(False)
        if future.cancelled():
            self._ending = printjob.Ending(printjob.STOPPED, "The print did not start",
                                           "Nothing was sent to the printer.", True)
        elif future.exception():        # refused before anything was sent
            self._ending = printjob.Ending(printjob.FAILED, "The print did not start",
                                           str(future.exception()), True)
        else:
            self._ending = future.result()
        if self._laid:
            self._cooling.begin()
            self._clock.start()
        else:
            self._cooling = None        # there is no part to take off
        self._heat_news(self._worker.supervisor.last_stop)
        self._notify_ending(future)
        self.print_ended.emit()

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
            notify.tell("The print has failed", f"{name}. Vector 3 says what happened.")

    # ---- cooling down ----------------------------------------------------
    def _now(self):
        return (self.clock or cooling.clock)()

    def _same_printer(self):
        return self._worker.supervisor.port == self._cooling.port

    def _no_reading(self):
        """Why the printer cannot say how hot it is, or ""."""
        worker = self._worker
        if worker.supervisor.danger:
            return "The heaters may still be on. See the red message."
        if worker.link.state == L.NOT_ANSWERING:
            return cooling.HOOD_UP
        if worker.link.state != L.READY:
            return "The printer is not connected."
        return ""

    def _show_cooling(self, *_):
        """Can the part come off? Says so once as a Mac notification too."""
        if self._cooling and not self.running:
            busy = self._worker.in_the_way()
            if not self._same_printer() or busy and self._cooling.announced:
                self._cooling = None    # another printer, or the part is off and work goes on
        heat = None
        if self._cooling and not self.running:
            heat = self._cooling.say(self._now(), self._no_reading(), busy)
            self.cool.setText(heat.heading)
            about = "" if self._ending else f"About the last print, {notify.plain(self._cooling.name)}. "
            self.cool_detail.setText(about + heat.detail)
            if heat.kind == cooling.COOL and not self._cooling.announced:
                self._cooling.announced = True
                notify.tell(heat.heading, f"{notify.plain(self._cooling.name)}. The bed is at "
                            f"{self._cooling.bed.degrees} °C and the nozzle at "
                            f"{self._cooling.nozzle.degrees} °C.")
        else:
            self._clock.stop()
        for widget in (self.cool, self.cool_detail):
            widget.setVisible(heat is not None)

    def _heat_news(self, stopped):
        """The heaters may be reached only after the print has ended."""
        ending = self._ending
        if ending and not ending.heaters_off and stopped and stopped.heaters_off:
            self._ending = printjob.Ending(ending.kind, ending.heading, "The heaters are off now. "
                                           + printjob.START_AGAIN, True)
        self._refresh()

    # ---- showing it ------------------------------------------------------
    def _show_doing(self, doing):
        self._doing = doing
        if (not doing and self._job and self._stamp and not self.running
                and self._stamp[-1] != self._heights()):
            self.load(self._path)       # a new bed height was saved: never show the old one
        self._refresh()

    def _printer_not_ready(self):
        """Why nothing could be printed now, whatever the file. The nozzle comes last."""
        worker = self._worker
        if worker.supervisor.danger:
            return "The heaters may still be on. See the red message."
        if worker.link.state != L.READY:
            return "Connect the printer first."
        if worker.link.gate.unknown:
            return worker.link.gate.unknown
        locked = proof.why_not_print(worker.supervisor.port, worker.limits)
        if locked:
            return locked
        if worker.link.gate.stopped:
            return "The printer is stopped. Press Carry on first."
        if self._unread:
            return f"The printer cannot read the {self._unread} temperature. See Printer in the list."
        if self._doing:
            return f"Wait for the printer: {self._doing.lower()}..."
        return ""

    @property
    def standing(self):
        """One short line for the list of places. Ready: nothing but the person's own file
        and ticks is still needed."""
        if self.running:
            return "Printing"
        worker = self._worker
        file_stops_it = self._path is not None and (self._job is None or not self._job.check.ok)
        if (file_stops_it or worker.link.gate.material is None
                or worker.in_the_way() or self._printer_not_ready() or too_warm(self._nozzle)):
            return "Not ready"
        return "Ready"

    def _why_not(self):
        """Why Print cannot be pressed, or "" if it can."""
        worker = self._worker
        if self._path is None:
            return "Choose a file made by the slicer. It ends in .gcode."
        if worker.link.gate.material is None:
            return "Choose the material first, under Filament: the check depends on it."
        if worker.in_the_way():
            return worker.in_the_way()
        if self._doing == CHECKING:
            return "Checking the file..."
        if self._job is None:
            return "The file has not been checked. Choose it again."
        if not self._job.check.ok:
            return "This file cannot be printed."
        if self._printer_not_ready():
            return self._printer_not_ready()
        if self._job.check.warnings and not self.accept.isChecked():
            return "Read the warnings, then tick the box."
        if not self.clear_bed.isChecked():
            return "Check the printer, then tick the box."
        return too_warm(self._nozzle)

    def _refresh(self, *_):
        running, job = self._run is not None, self._job
        self.during.setVisible(running)
        self.before.setVisible(not running)
        self.choose.setEnabled(not running and not self._doing
                               and not self._worker.in_the_way())
        self.file.setText(os.path.basename(self._path) if self._path else "")
        self.height.setVisible(bool(job and job.height.text))
        self.height.setText(job.height.text if job else "")
        self.findings.setVisible(job is not None)
        self.findings.setText(job.check.text() if job else "")
        self.accept.setVisible(bool(job and job.check.ok and job.check.warnings))
        self.clear_bed.setVisible(bool(job and job.check.ok))
        self.lid.setVisible(running or bool(job and job.check.ok))
        why_not = self._why_not()
        self.print.setEnabled(not why_not)
        self.why_not.setText(why_not)
        self._show_cooling()
        ending = self._ending if not running else None
        self.ended.setVisible(ending is not None)
        self.ended_detail.setVisible(ending is not None)
        if ending:
            self.ended.setText(ending.heading)
            detail = ending.detail
            if self._cooling:
                detail = detail.replace(WAIT, "").strip()
            self.ended_detail.setText(detail)

    @staticmethod
    def _send(signal, *values):
        """From any thread."""
        try:
            signal.emit(*values)
        except RuntimeError:
            pass                        # the window is already gone


PANEL, ORDER, PLACE = PrintingPanel, 60, places.PRINT
