"""Set up PrusaSlicer: puts the app's settings into it, with no importing. Shows what it will
write and move, and asks first. slicer_presets.py does the work, and says what could go wrong.

It waits for the disk and for a list of what is running, so all of that is on a thread of its
own: Stop and the window never wait for it.
"""
import contextlib
import json
import threading
from pathlib import Path
from typing import NamedTuple

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QGroupBox, QHBoxLayout, QLabel, QPushButton, QVBoxLayout,
                               QWidget)

from .. import bed_height, chosen, computer, places, style
from .. import slicer_presets as presets
from .guide import show_in_finder

TITLE = "Set up PrusaSlicer"
LOOKING, PAPER, PROBLEM, ASK = "looking", "paper", "problem", "ask"
WHAT_FOR = "PrusaSlicer turns a model into a print file."
HEADINGS = {
    LOOKING: "Looking at PrusaSlicer...",
    PAPER: "First do the paper test",
    PROBLEM: "The app cannot do this yet",
    presets.MISSING: "PrusaSlicer does not know your printer yet",
    presets.OUT_OF_DATE: "PrusaSlicer has older settings",
    presets.CHANGED: "You have your own changes in PrusaSlicer",
    presets.UP_TO_DATE: "PrusaSlicer is ready",
}
NOT_FOUND = "PrusaSlicer was not found"
WORDS = {
    LOOKING: "",
    PAPER: (f"{WHAT_FOR} It needs your bed height for that, and the paper test finds it. Do that on your own "
            "printer: practice does not count here."),
    presets.MISSING: (f"{WHAT_FOR} The app can give it the settings for your printer, with your bed height in "
                      "them. There is nothing to import."),
    presets.OUT_OF_DATE: ("Your bed height or the app's own settings have changed since. Update them, then "
                          "slice your models again."),
    presets.CHANGED: ("Settings with the app's names were changed: {names}. You can go on using them. To keep "
                      'them safe from updates, save them in PrusaSlicer under a new name, such as "Vector 3 '
                      'mine". Or go back to the app\'s settings: yours are then kept in a backup folder.'),
    presets.UP_TO_DATE: ('Open PrusaSlicer and choose the printer "Vector 3" at the right. You do that only '
                         "once. Then slice your model."),
}
WRITTEN_FILE = "slicer_written.json"
OWN_NAME = ('If you change a setting, save it under a new name, such as "Vector 3 mine". Then an update never '
            "replaces it.")
FOR_PLA = "These settings are for PLA. For ABS, see the guide."
DO_IT = {presets.MISSING: "Set up PrusaSlicer", presets.OUT_OF_DATE: "Update PrusaSlicer",
         presets.CHANGED: "Go back to the app's settings"}
SLICE_AGAIN = "Files you made earlier keep their old settings, so slice those models again."
EACH = {presets.PRINTER: 'Printer "Vector 3"', presets.PRINT: 'Print settings "Vector 3"',
        presets.FILAMENT: 'Filament "Vector 3 PLA"'}
OWN_ONES = ("Your own changes in these settings are replaced: {names}. The old ones are kept in a backup "
            "folder.")
OLD_ONES = "There are also old copies from before: {names}."
MOVE_THEM = "Also move the old copies to a backup folder: {names}"
IF_MOVED = ("Changes you made in them yourself are not carried over to the new settings. If you are not sure, "
            "leave this off.")
LEFT_ALONE = "Nothing is deleted. Your other settings stay as they are."
WRITTEN = "PrusaSlicer has the settings now."
BACKUP = "The old settings are in a backup folder."
WAS_OPEN = "PrusaSlicer was open, so nothing was changed."
WAS_OPENED = "PrusaSlicer was opened, so the old copies were not moved."
CHANGED_SINCE = ("PrusaSlicer's settings or your bed height changed after the app had asked, so nothing was "
                 "changed.")
ASK_AGAIN = f"{CHANGED_SINCE} Here is the question as it is now."
LOCKED_ONES = ('The old copies could not be moved, as the {what} "{name}" is locked. They are still in PrusaSlicer. '
               f"{presets.UNLOCK}")
NOT_MOVED = "The old copies could not be moved{why}. They are still in PrusaSlicer. You can try again from here."


def slicer_folder():
    """PrusaSlicer's own, but only for the app that has the person's own settings. Tests, trials
    and second copies of the project get an empty place among theirs: see chosen.py."""
    all_of_them = computer.own_files()
    own = chosen.SETTINGS == all_of_them / "Vector 3"
    return (all_of_them if own else chosen.SETTINGS) / "PrusaSlicer"


def last_written():
    """What the app itself put there last, as {kind: sum}. {} if that is not known."""
    try:
        kept = json.loads((chosen.SETTINGS / WRITTEN_FILE).read_text(encoding="utf-8"))
        return kept if isinstance(kept, dict) else {}
    except (OSError, ValueError):
        return {}


def note_written(wanted):
    file = chosen.SETTINGS / WRITTEN_FILE
    try:
        chosen.write(file, json.dumps(wanted, indent=1) + "\n")
    except OSError:
        with contextlib.suppress(OSError):          # rather nothing than what is no longer so
            file.unlink(missing_ok=True)


def which_page(folder, profile, seen):
    """Somebody's own changes are no fault: that page only shows if there is nothing newer for them. (it,
    whether the app is sure that those changes were made in the settings as it gives them now)"""
    if seen.state != presets.CHANGED:
        return seen.state, seen.state == presets.UP_TO_DATE
    others = set(seen.files.values())
    if presets.MISSING in others or presets.OUT_OF_DATE in others:
        return (presets.MISSING if presets.MISSING in others else presets.OUT_OF_DATE), False
    last = last_written()
    theirs = [kind for kind, state in seen.files.items() if state == presets.CHANGED]
    there, ours = presets.heights(folder, profile)      # as it is now, whatever the app once wrote
    if there != ours:
        return presets.OUT_OF_DATE, False
    if all(kind in last for kind in theirs):
        same = all(last[kind] == seen.wanted[kind] for kind in theirs)
        return (presets.CHANGED if same else presets.OUT_OF_DATE), same
    return presets.CHANGED, False


class Found(NamedTuple):
    page: str
    problem: str = ""
    seen: object = None         # what a question is about: see presets.look()
    old: tuple = ()             # the names of old copies
    is_open: bool = False
    is_ours: bool = False       # they are the app's of today, with or without the person's changes


def look(folder, profile):
    """Only reads."""
    if not profile:
        return Found(PAPER)
    try:
        seen = presets.look(folder, profile)
        page, ours = which_page(folder, profile, seen)
        return Found(page, "", seen, presets.old_copies(folder), presets.is_open(), ours)
    except presets.SlicerProblem as problem:
        return Found(PROBLEM, str(problem))


class Done(NamedTuple):
    written: bool = False
    backups: tuple = ()
    problem: str = ""
    ask_again: bool = False
    locked: Path | None = None      # to be shown in Finder


def set_up(folder, profile, seen, old):
    """What the person said yes to, and nothing else. `seen`: what they were asked about, or None
    if only the old copies are to be moved. Says exactly what was done."""
    written, backups = False, ()
    try:
        if seen is not None:
            backups = kept(presets.write(folder, profile, seen))
            written = True
            note_written(seen.wanted)
        if old:
            backups += kept(presets.move_old(folder, old))
        return Done(written, backups)
    except presets.ChangedMeanwhile:
        return Done(problem=CHANGED_SINCE, ask_again=True)
    except presets.HalfDone as half:                # its words say what was changed, and where the rest is
        return Done(written, backups + kept(half.backup), str(half))
    except presets.SlicerProblem as why:
        problem = str(why)
        if problem == presets.CLOSE_IT:             # what to do is on the page itself
            problem = WAS_OPENED if written else WAS_OPEN
        elif written and why.locked:
            problem = LOCKED_ONES.format(what="file" if why.locked.suffix == ".ini" else "folder", name=why.locked.name)
        elif written:
            reason = getattr(why.__cause__, "strerror", None)
            problem = NOT_MOVED.format(why=f" ({reason})" if reason else "")
        return Done(written, backups, problem, locked=why.locked)


def kept(backup):
    return (backup,) if backup else ()


def named(names):
    return ", ".join(f'"{name}"' for name in names)


def label(role=""):
    made = style.role(QLabel(), role)
    made.setWordWrap(True)
    made.setTextFormat(Qt.TextFormat.PlainText)
    return made


class SlicerPanel(QGroupBox):
    go_to = Signal(str)             # the name of another panel
    ready = Signal()                # PrusaSlicer has the settings of the chosen printer
    leads = Signal(bool)            # the yellow button of this place is the one here
    _came = Signal(object, object, object)          # (which one, what to call, with what)

    def __init__(self, worker):
        super().__init__(TITLE)
        self._worker = worker
        self.found = Found(LOOKING)
        self.asking = False
        self._doing = None              # what goes on now. An answer to anything older is dropped
        self._writing = False
        self._profile, self._seen = "", None
        self._done = Done()             # what was done here last, until the person leaves
        self.called_for = False         # the person comes, or was sent, for this card
        self._land = False
        self._may_lead = True           # False: something else in this place is yellow now
        self.heading = label("heading")
        self.heading.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.words = label()
        self.list = label()
        self.move_old = QCheckBox()
        self.move_words = label()
        self.if_moved = label("small")
        self.if_moved.setText(IF_MOVED)
        self.said = label()
        self.main = QPushButton()
        self.main.clicked.connect(self._main)
        self.other = QPushButton()
        self.other.clicked.connect(self._other)
        self.show_backup = QPushButton("Show the backup in Finder")
        self.show_backup.clicked.connect(lambda: show_in_finder(self._done.backups[-1]))
        self.show_locked = QPushButton("Show it in Finder")
        self.show_locked.clicked.connect(lambda: show_in_finder(self._done.locked))
        column = QVBoxLayout(self)
        self.old_row = QWidget()
        row = QHBoxLayout(self.old_row)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.move_old, 0, Qt.AlignmentFlag.AlignTop)
        beside = QVBoxLayout()
        beside.setSpacing(2)
        beside.addWidget(self.move_words)
        beside.addWidget(self.if_moved)
        row.addLayout(beside, 1)
        for each in (self.heading, self.said, self.words, self.list, self.old_row):
            column.addWidget(each)
        column.insertWidget(2, self.show_locked, 0, Qt.AlignmentFlag.AlignLeft)     # under what is said about it
        row = QHBoxLayout()
        # "Not now" comes first, so that a double click never says yes.
        for each in (self.other, self.main):
            row.addWidget(each)
        row.addStretch(1)
        column.addLayout(row)
        self.backup_row = QWidget()
        row = QHBoxLayout(self.backup_row)
        row.setContentsMargins(0, 0, 0, 0)
        in_a_backup = label()
        in_a_backup.setText(BACKUP)
        row.addWidget(in_a_backup, 1)
        row.addWidget(self.show_backup)
        column.addWidget(self.backup_row)
        self._came.connect(self._take)
        for news in (worker.busy_changed, worker.state_changed):
            news.connect(self._look_if_new)         # another printer may have been chosen
        self._refresh()

    # ---- looking -------------------------------------------------------------
    def showEvent(self, event):
        super().showEvent(event)
        if not event.spontaneous():
            self._land = self.called_for
            self.look()

    def hideEvent(self, event):
        super().hideEvent(event)
        if not event.spontaneous() and not self._writing:
            self.asking, self._done, self._land = False, Done(), False
            self._lead(False)

    def call_for(self):
        """The person was sent here: this card has the yellow button, and is in sight."""
        self._lead(True)

    def may_lead(self, may):
        if may != self._may_lead:
            self._may_lead = may
            self._refresh()

    def _lead(self, wanted):
        if wanted != self.called_for:
            self.called_for = wanted
            self.leads.emit(wanted)
            self._refresh()

    def _now(self):
        return bed_height.printer_key(), bed_height.is_measured(), bed_height.in_profile()

    def _look_if_new(self, *_):
        if self.isVisible() and not self._writing and self._now() != self._seen:
            self.asking, self._done = False, Done()     # that was about another printer or height
            self.look()

    def look(self):
        if self._writing:
            return
        self._profile = self._read_profile()
        self._seen = self._now()
        folder, profile = slicer_folder(), self._profile
        self._start(lambda: look(folder, profile), self._looked)

    def _read_profile(self):
        """The finished one of the chosen printer, or "". Made again if its height is not the
        one that this app uses, as when the app opens."""
        try:
            if not bed_height.is_measured():
                return ""
            usual = self._worker.limits.usual_z_bottom
            if bed_height.in_profile() != bed_height.measured(usual):
                bed_height.refresh_profile(usual)
            return bed_height.PROFILE.read_text(encoding="utf-8")
        except (bed_height.HeightProblem, OSError, ValueError):
            return ""

    def _looked(self, found):
        self.found = found
        if found.page in (LOOKING, PAPER, PROBLEM):
            self.asking = False
        if self._done.ask_again:
            self.asking = found.page in DO_IT and not found.is_open
        if found.is_ours:
            self.ready.emit()
        self._refresh()
        if self._land:                              # there may be more to see now than when it opened
            self._land = False
            self.go_to.emit("slicer")

    # ---- the thread ------------------------------------------------------------
    def _start(self, work, then):
        this = self._doing = object()

        def run():
            try:
                result = work()
            except Exception as problem:            # a page must not stay at "Looking" for ever
                result = problem
            try:
                self._came.emit(this, then, result)
            except RuntimeError:                    # the window has gone
                pass
        # A daemon, so that a stuck disk cannot keep a closed app alive.
        threading.Thread(target=run, name="PrusaSlicer", daemon=True).start()
        self._refresh()

    def _take(self, this, then, result):
        if this is not self._doing:
            return
        self._doing, self._writing = None, False
        if isinstance(result, Exception):
            then, result = self._looked, Found(PROBLEM, f"Something went wrong in the app: {result!r}")
        then(result)

    # ---- the buttons -------------------------------------------------------------
    def _main(self):
        page = self.found.page
        if page == PAPER:
            self.go_to.emit("paper_test")
        elif page == PROBLEM or self.found.is_open:
            self._done = Done()
            self.look()
        elif self.asking:
            self._yes()
        else:
            self.asking, self._done = True, Done()
            self._lead(True)                        # whoever presses that has come for this card
            self.move_old.setChecked(False)         # they may hold what the person learned
            self._refresh()
            self.heading.setFocus()                 # so that Space and Return say nothing either
            self.go_to.emit("slicer")               # the whole question, also in a small window

    def _other(self):
        self.asking, self._done = False, Done()
        self._refresh()

    def _yes(self):
        only_move = self.found.page == presets.UP_TO_DATE
        old = self.found.old if only_move or self.move_old.isChecked() else ()
        folder, seen = slicer_folder(), None if only_move else self.found.seen
        profile = self._read_profile()              # as it is now: another height is asked about again
        self._writing = True
        self._start(lambda: set_up(folder, profile, seen, old), self._did)

    def _did(self, done):
        self.asking, self._done = False, done
        self.look()

    # ---- what shows -----------------------------------------------------------------
    def _what_was_done(self):
        done, said = self._done, []
        if done.written and self.found.page == presets.UP_TO_DATE:
            said.append(WRITTEN)
        if done.ask_again and self.asking:
            said.append(ASK_AGAIN)
        elif done.problem != self.found.problem:        # else the page itself says it
            said.append(done.problem)
        return "\n".join(filter(None, said))

    def _own(self):
        files = self.found.seen.files
        return ", ".join(EACH[kind] for kind in EACH if files[kind] == presets.CHANGED)

    def _question(self):
        """(what changes, what is said about it)"""
        found = self.found
        if found.page == presets.UP_TO_DATE:
            return (f"The app moves these old copies to a backup folder: {named(found.old)}.",
                    f"{IF_MOVED.split('. ')[0]}. {LEFT_ALONE}")
        states = {kind: found.seen.files[kind] for kind in EACH if found.seen.files[kind] != presets.UP_TO_DATE}
        does = "adds" if set(states.values()) == {presets.MISSING} else "updates"
        listed = "\n".join(f"- {EACH[kind]}" for kind in states)
        own = self._own()
        return (f"The app {does} these, with your bed height, {bed_height.in_profile() or 0:.2f} mm:"
                f"\n{listed}", "\n\n".join(filter(None, (OWN_ONES.format(names=own) if own else "", LEFT_ALONE))))

    def _refresh(self):
        page, old, asking = self.found.page, self.found.old, self.asking
        heading, words, listed, main, other = HEADINGS[page], WORDS.get(page, self.found.problem), "", "", ""
        if page == PAPER:
            main = "Go to the paper test"
        elif page == PROBLEM:
            main = "Look again"
            if words == presets.NOT_FOUND:
                heading = NOT_FOUND
        elif page != LOOKING:
            if page == presets.UP_TO_DATE:
                words = "\n\n".join((f"{words} {SLICE_AGAIN}" if self._done.written else words, OWN_NAME, FOR_PLA))
            elif page == presets.CHANGED:
                words = words.format(names=self._own())
            if old:
                listed = OLD_ONES.format(names=named(old))
            main = DO_IT.get(page, "Move the old copies" if old else "")
            if main and self.found.is_open:
                listed, main = f"{listed}\n\n{presets.CLOSE_IT}".strip(), "I have closed it"
            elif asking:
                heading, (words, listed) = "Is this all right?", self._question()
                main, other = "Yes, do it", "Not now"
        self.heading.setText(heading)
        self.said.setText("" if self._writing else self._what_was_done())
        self.words.setText(words)
        self.list.setText(listed)
        self.move_words.setText(MOVE_THEM.format(names=named(old)))
        self.move_old.setAccessibleName(f"{self.move_words.text()}. {IF_MOVED}")
        self.main.setText("Working..." if self._writing else main)
        self.other.setText(other)
        self.old_row.setVisible(bool(asking and old and page != presets.UP_TO_DATE))
        for each in (self.said, self.words, self.list, self.main, self.other):
            each.setVisible(bool(each.text()))
        self.backup_row.setVisible(bool(self._done.backups) and not asking)
        self.show_locked.setVisible(bool(self._done.locked) and not asking)
        for each in (self.main, self.other, self.move_old):
            each.setEnabled(self._doing is None)
        wanted = self.called_for and self._may_lead and not asking and page != presets.CHANGED
        style.change_role(self.main, "main" if wanted else "")


PANEL, ORDER, PLACE = SlicerPanel, 90, places.SETTINGS
