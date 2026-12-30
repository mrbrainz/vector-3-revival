"""Past prints: every print this app has made, how it ended, and how it turned out.

It never uses the printer, so it works at any time, also during a print. The disk is read and
written by record.py, on a thread of its own.
"""

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (QGroupBox, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout,
                               QWidget)

from .. import filament_left, filecheck, past_prints, places, printjob, record, style
from ..gate import LIMITS_FILE, Limits
from ..print_words import breakable, what_happened
from ..worker import GUARD_AND_PRINT, GUARD_ENDED
from .turned_out import ANSWERS, TurnedOut

AT_ONCE = 50                # prints in the list. Never more: a long page holds up the window, and Stop
READING = "Reading the list..."
NONE_YET = "No prints yet"
KEPT = "Each print is kept here by itself, only on this Mac."
NOW = "Printing now"
ENDED = {printjob.FINISHED: "Finished", printjob.CANCELLED: "Cancelled", printjob.STOPPED: "Stopped",
         printjob.FAILED: "Failed", past_prints.CLOSED: "Ended by closing the app",
         past_prints.NOT_KNOWN: "Ending not known"}
NOT_KNOWN = "The app does not know how this one ended."
CUT_OFF = f"{NOT_KNOWN} It was closed or stopped working during the print."
CLOSED = "You closed the app during this print, so it ended."
NOTE_NOT_SAVED = "Your note about {} could not be saved. Open it to try again."
PLA_NOZZLE = Limits(LIMITS_FILE).materials["PLA"].nozzle
NOT_DELETED = "It could not be deleted. Try again later."


def label(role=""):
    made = style.role(QLabel(), role)
    made.setWordWrap(True)
    made.setTextFormat(Qt.TextFormat.PlainText)
    return made


def when(start):
    """As the clock on the wall was then."""
    return f"{start.day} {start:%B %Y, %H:%M}"


def how_long(seconds):
    if seconds is None:
        return "Time taken: not known"
    hours, minutes = divmod(round(seconds / 60), 60)
    words = " ".join(filter(None, (f"{hours} h" if hours else "", f"{minutes} min" if minutes else "")))
    return f"Took {words or 'less than a minute'}, with warming up"


def damaged(count, others):
    if not count:
        return ""
    words = ("1 print could not be read. It was" if count == 1 else
             f"{count} prints could not be read. They were")
    return f"{words} put aside" + (", and the others are not affected." if others else ".")


def in_short(one, now):
    """When, and how it went, in one go."""
    out = [when(one.start), "Practice" if one.printer == record.PRACTICE else ""]
    if now:
        out.append(NOW)
    elif one.ended == past_prints.NOT_KNOWN:
        # With a time it did end: a newer version of the app has kept it, with a word of its own.
        out += [CUT_OFF.rstrip(".")] if one.taken is None else [NOT_KNOWN.rstrip("."), how_long(one.taken)]
    elif one.ended == past_prints.CLOSED:
        out += [CLOSED.rstrip("."), how_long(one.taken)]
    else:
        out += [ENDED[one.ended], how_long(one.taken)]
    return ". ".join(filter(None, out)) + "."


def why(one):
    """Why it failed or was stopped, as the Print page said it, or "" if that was not kept."""
    if one.ended not in (printjob.FAILED, printjob.STOPPED):
        return ""
    if one.reason in GUARD_ENDED:       # that page also says how the guard is now
        return GUARD_AND_PRINT
    return breakable(what_happened(one.reason))


def settings(one, now, name_printer):
    """What is not known says so, and is never shown as 0."""
    def known(name, value, words):
        return f"{name} not known" if value is None else f"{name} {words.format(value)}"
    out = [", ".join((known("Nozzle", one.nozzle, "{:g} °C"), known("bed", one.bed, "{:g} °C"),
                      known("bed height", one.bed_height, "{:.2f} mm")))]
    if not now:
        out.append(filament(one.filament_mm, one.nozzle, one.plastic))
    if name_printer and one.printer != record.PRACTICE:
        out.append(f"Printer: {one.printer}")
    return breakable("\n".join(out))


def filament(mm, nozzle=None, plastic=""):
    """Grams only if the plastic is known. Older prints do not say it, but PLA is never this hot."""
    if mm is None:
        return "Filament used: not known"
    if not mm:
        return "No filament used"
    metres = f"{mm / 1000:.1f}"
    if not plastic and (nozzle is None or nozzle <= PLA_NOZZLE):
        plastic = "PLA"
    if plastic not in filecheck.GRAMS_PER_CM3:
        return f"{'Under 0.1' if metres == '0.0' else f'About {metres}'} m of filament"
    grams = filament_left.grams(mm, plastic)
    return (f"{'Under 1' if grams < 1 else f'About {grams:.0f}'} g of filament"
            + ("" if metres == "0.0" else f" ({metres} m)"))


class OneLine(style.ShortLabel):
    """The start of a note, as far as there is room."""

    def shown(self):
        return self.fontMetrics().elidedText(self.text(), Qt.TextElideMode.ElideRight, self.width())


class Row(QWidget):
    """One print in the list. Used again for another print, as making one takes longer."""

    def __init__(self, opened):
        super().__init__()
        self.key = ""
        self.name = style.role(style.ShortLabel(), "strong")
        self.words = label()
        self.open = QPushButton("Open")
        self.open.clicked.connect(lambda: opened(self.key))
        words = QVBoxLayout()
        words.setSpacing(0)
        words.addWidget(self.name)
        words.addWidget(self.words)
        self.note = OneLine()
        words.addWidget(self.note)
        across = QHBoxLayout(self)
        across.setContentsMargins(0, 4, 0, 4)
        across.addLayout(words, 1)
        across.addWidget(self.open)

    def tell(self, one, now):
        self.key = one.key
        self.name.setText(one.file)
        self.name.setToolTip(one.file)
        self.words.setText(" · ".join(filter(None, (
            when(one.start), "Practice" if one.printer == record.PRACTICE else "",
            NOW if now else ENDED[one.ended], ANSWERS.get(one.turned_out, "")))))
        self.open.setAccessibleName(f"Open {one.file}, {one.start.day} {one.start:%B}")
        self.note.setText(next(iter(one.note.strip().splitlines()), ""))
        self.note.setVisible(bool(self.note.text()))


class PastPanel(QGroupBox):
    standing_changed = Signal()

    def __init__(self, worker, recorder=None):
        super().__init__("Past prints")
        self.recorder = recorder or record.Recorder()
        self._listed = None             # as last read
        self._now = ""                  # the key of the print that was going on then
        self._first = 0                 # the place in the list of the first one that shows
        self._open = ""                 # the key of the print that is open
        self._rows_for = None           # what the rows were made from

        self.trouble = label("strong")
        # The list
        self.none = label("heading")
        self.none.setText(NONE_YET)
        self.words = label()
        self.rows = []                  # those that show
        self._spare = []
        self._column = QVBoxLayout()
        self._column.setSpacing(0)
        self.newer, self.older = QPushButton("Newer prints"), QPushButton("Older prints")
        self.newer.clicked.connect(lambda: self._turn(-AT_ONCE))
        self.older.clicked.connect(lambda: self._turn(AT_ONCE))
        self.which = label()
        self.pages = QWidget()
        pages = QHBoxLayout(self.pages)
        pages.setContentsMargins(0, 0, 0, 0)
        pages.addWidget(self.newer)
        pages.addWidget(self.older)
        pages.addWidget(self.which, 1)
        self.all = QWidget()
        inside = QVBoxLayout(self.all)
        inside.setContentsMargins(0, 0, 0, 0)
        inside.addWidget(self.none)
        inside.addWidget(self.words)
        inside.addLayout(self._column)
        inside.addWidget(self.pages)

        # One print
        self.back = QPushButton("Back to the list")
        self.back.clicked.connect(lambda: self.open(""))
        self.name = label("subheading")
        self.how, self.why = label(), label()
        self.settings_heading = label("strong")
        self.settings_heading.setText("Settings")
        self.settings = label()
        self.turned_out = TurnedOut(self.recorder)
        self.delete = QPushButton("Delete this print...")
        self.delete.clicked.connect(lambda: self._asking(True))
        self.sure = label("strong")
        self.sure.setText("Delete this print from the list? This cannot be undone.")
        self.yes = QPushButton("Yes, delete it")
        self.yes.clicked.connect(self._delete)
        self.no = QPushButton("Keep it")
        self.no.setAutoDefault(True)        # so that Return presses it
        self.no.clicked.connect(lambda: self._asking(False))
        self.question = QWidget()
        asked = QVBoxLayout(self.question)
        asked.setContentsMargins(0, 0, 0, 0)
        asked.addWidget(self.sure)
        answers = QHBoxLayout()
        asked.addLayout(answers)
        for button in (self.yes, self.no):
            answers.addWidget(button)
        answers.addStretch(1)
        self.one = QWidget()
        inside = QVBoxLayout(self.one)
        inside.setContentsMargins(0, 0, 0, 0)
        inside.addWidget(self.back, 0, Qt.AlignmentFlag.AlignLeft)
        for widget in (self.name, self.how, self.why, self.turned_out, self.settings_heading, self.settings):
            inside.addWidget(widget)
        inside.addWidget(self.delete, 0, Qt.AlignmentFlag.AlignLeft)
        inside.addWidget(self.question)

        whole = QVBoxLayout(self)
        for widget in (self.trouble, self.all, self.one):
            whole.addWidget(widget)
        self._asking(False)
        self._say("")
        self.recorder.listed.connect(self._take)
        self.recorder.start()
        self.recorder.read()            # the list of places says how many there are
        self._refresh()

    @property
    def standing(self):
        if self._listed is None or self._listed.damaged and not self._listed.prints:
            return ""
        count = len(self._listed.prints)
        return "None yet" if not count else "1 print" if count == 1 else f"{count} prints"

    def open(self, key):
        """One print, or "" for the list."""
        self._open = key
        self._asking(False)
        self._say("")
        self._refresh()

    def finish(self):
        """The app closes."""
        self.turned_out.save()
        self.recorder.finish()

    def showEvent(self, event):
        super().showEvent(event)
        self.recorder.read()            # another window may have added one

    # ---- what the recorder says --------------------------------------------
    def _take(self, listed):
        self._listed, self._now = listed, self.recorder.now
        self._refresh()
        self.standing_changed.emit()

    def _refresh(self):
        prints = self._listed.prints if self._listed else []
        found = next((one for one in prints if one.key == self._open), None)
        if found is None:
            self._open = ""
        self.all.setVisible(found is None)
        self.one.setVisible(found is not None)
        if found is not None:
            self._show_one(found, prints)
            return
        problem = damaged(self._listed.damaged, bool(prints)) if self._listed else ""
        problem = "\n".join(filter(None, (problem, *(
            NOTE_NOT_SAVED.format(breakable(one.file)) for one in prints if one.key in self.recorder.unsaved))))
        none = self._listed is not None and not prints and not problem
        self.none.setVisible(none)
        self.words.setText(READING if self._listed is None else KEPT if none else problem)
        self.words.setVisible(bool(self.words.text()))
        while self._first and self._first >= len(prints):       # the last ones were deleted
            self._first -= AT_ONCE
        some = prints[self._first:self._first + AT_ONCE]
        self._show_rows(some)
        self.pages.setVisible(len(prints) > AT_ONCE)
        self.newer.setEnabled(self._first > 0)
        self.older.setEnabled(self._first + AT_ONCE < len(prints))
        self.which.setText(f"{self._first + 1} to {self._first + len(some)} of {len(prints)}")

    def _show_rows(self, prints):
        wanted = [*prints, self._now]
        if wanted == self._rows_for:
            return                      # nothing jumps, and the keyboard stays where it was
        self._rows_for = wanted
        every = self.rows + self._spare
        while len(every) < len(prints):
            every.append(Row(self.open))
            self._column.addWidget(every[-1])
        self.rows, self._spare = every[:len(prints)], every[len(prints):]
        for row, one in zip(self.rows, prints):
            row.tell(one, one.key == self._now)
            row.show()
        for row in self._spare:
            row.hide()

    def _turn(self, by):
        self._first = max(0, self._first + by)
        self._refresh()
        QTimer.singleShot(0, self, lambda: self._bring(self.rows[0] if self.rows else self))

    # ---- one print ------------------------------------------------------------
    def _show_one(self, one, prints):
        now = one.key == self._now
        printers = {each.printer for each in prints} - {record.PRACTICE}
        self.name.setText(breakable(one.file))
        self.how.setText(in_short(one, now))
        self.why.setText("" if now else why(one))
        self.why.setVisible(bool(self.why.text()))
        self.settings.setText(settings(one, now, len(printers) > 1))
        self.turned_out.ask(one.key, one.turned_out, one.note)
        self.turned_out.setVisible(not now)
        if now:                         # it would only come back when the print ends
            self._asking(False)
        self.delete.setVisible(not now and self.question.isHidden())

    def _asking(self, asking):
        self.delete.setVisible(not asking)
        self.question.setVisible(asking)
        if asking:
            self.no.setFocus()
            QTimer.singleShot(0, self, self._show_question)     # once it has its place

    def _show_question(self):
        self._bring(self.question)

    def _bring(self, widget):
        """Into sight, in the window's part that scrolls."""
        around = self.parentWidget()
        while around is not None and not isinstance(around, QScrollArea):
            around = around.parentWidget()
        if around is not None and widget.isVisible():
            around.ensureWidgetVisible(widget)

    def _delete(self):
        key = self._open
        self.turned_out.forget()
        self._asking(False)

        def then(done):
            if done and self._open == key:
                self._open = ""         # the list comes right behind this
            elif not done:
                self._say(NOT_DELETED)
        self.recorder.delete(key, then)

    def _say(self, words):
        self.trouble.setText(words)
        self.trouble.setVisible(bool(words))


PANEL, ORDER, PLACE = PastPanel, 65, places.PAST
