"""How much filament is left: the estimate for the chosen plastic, and saying what is on the spool.

It counts by itself: see filament_left.py. Here a person says how much there was to begin with, puts
it right, and is asked after a loading which spool that was. The disk is only used on the thread of
record.py. An amount can be entered at any time but while something has the printer.
"""
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (QGroupBox, QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea,
                               QVBoxLayout)

from .. import filament_left, places, print_words, style

USUAL = 100                 # grams on this printer's own spools (manual, page 5)
SHOWS, ASKS, NEW, OTHER, CORRECT = "shows", "asks", "new", "other", "correct"
NOT_KNOWN = "The app keeps count once you say how much is on the spool."
ABOUT = "This is an estimate: the feeder can slip, and what you push in by hand is not counted."
ON_LABEL = f"The label on the spool says how much is on it. This printer's own spools hold {USUAL} g."
WEIGH = ("Weigh the spool, and take off the weight of an empty reel of the same kind. If you are not sure, "
         "enter less rather than more.")
MAKES_NO_SENSE = f"Enter a number of grams, from {filament_left.LEAST} to {filament_left.MOST}."
NOT_SAVED = "That could not be saved. Check that this Mac's disk is not full, then try again."
NOT_KEPT = ("The amount of {} could not be saved, so the app {}. Check that this Mac's disk is not full, then enter it "
            "again on the Filament page.")
OLD_ONE, NONE = "still counts from the old one", "still does not know how much is left"
SAVING = "Saving..."


def number(text):
    """Grams as somebody types them, or None if that is no amount that can be on a spool."""
    text = text.strip().lower().removesuffix("grams").removesuffix("g").strip().replace(",", ".")
    try:
        amount = float(text) if text.isascii() and text.replace(".", "", 1).isdigit() else 0
    except ValueError:
        return None
    return amount if filament_left.LEAST <= amount <= filament_left.MOST else None


class SpoolPanel(QGroupBox):
    not_kept = Signal(str)          # the amounts that could not be saved after the person went on, or ""

    def __init__(self, worker):
        super().__init__("Filament left")
        self._worker = worker
        self._recorder = None
        self._plastic = ""          # the chosen one, or ""
        self._loaded = ""           # the plastic of the loading that is asked about
        self._step = SHOWS
        self._saving = 0            # counts what is being saved. An older answer no longer matters
        self._busy = False
        self._last = {}             # by plastic, the last one that was being saved
        self._failed = {}           # by plastic, what not_kept says

        def label(role=""):
            made = style.role(QLabel(wordWrap=True), role)
            made.setTextFormat(Qt.TextFormat.PlainText)
            return made

        def button(text, pressed):
            made = QPushButton(text)
            made.setAutoDefault(False)
            made.clicked.connect(lambda: pressed())
            return made
        self.heading, self.too_high, self.words = label("subheading"), label("strong"), label()
        self.line = QLineEdit(maxLength=12)
        self.line.setPlaceholderText("Grams")
        self.line.setAccessibleName("How many grams are on the spool")
        self.line.returnPressed.connect(self._save)
        self.line.textChanged.connect(self._typed)
        self.usual = button("", lambda: self._fill(USUAL))
        self.last = button("", lambda: self._fill(self._size))
        self.wrong = label("strong")
        self.why_not = label()
        self.new = button("New spool", lambda: self._go(NEW))
        self.correct = button("", lambda: self._go(CORRECT))
        self.same = button("The same as before", lambda: self._go(SHOWS))
        self.a_new = button("A new one", lambda: self._go(NEW))
        self.other = button("Another one, already used", lambda: self._go(OTHER))
        self.save = button("Save", self._save)
        self.unknown = button("I do not know", self._forget)
        self.back = button("Back", lambda: self._go(SHOWS))
        self.buttons = (self.new, self.correct, self.same, self.a_new, self.other, self.save, self.unknown,
                        self.back)
        layout = QVBoxLayout(self)
        for each in (self.heading, self.too_high, self.words):
            layout.addWidget(each)
        for row in ((self.line, self.usual, self.last), (self.new, self.correct), (self.same, self.a_new),
                    (self.other,), (self.save, self.unknown, self.back)):
            across = QHBoxLayout()
            for each in row:
                across.addWidget(each)
            across.addStretch(1)
            layout.addLayout(across)
        layout.insertWidget(4, self.wrong)      # just under the field
        layout.addWidget(self.why_not)
        worker.material_changed.connect(self._show_material)
        for news in (worker.claimed, worker.busy_changed):
            news.connect(self._refresh)
        self._refresh()

    def record_with(self, recorder):
        """The window gives the one that Past prints has. Without it, nothing shows."""
        self._recorder = recorder
        recorder.left.connect(self._refresh)
        self._refresh()

    @property
    def _left(self):
        spools = self._recorder.spools if self._recorder else {}
        return spools.get(self._loaded or self._plastic)

    @property
    def _size(self):
        """Of the last full spool, if it was not the usual size."""
        left = self._left
        return left.size if left and left.size and left.size != USUAL else None

    def standing(self, plastic):
        """The line in the list of places. `plastic`: what the Filament page says there."""
        left = self._recorder.spools.get(plastic) if self._recorder else None
        if left is not None and left.too_high:
            return f"{plastic}, check spool"
        if left is None or left.grams is None:
            return plastic
        amount = f"about {left.grams / 1000:.1f} kg" if left.grams >= 1000 else print_words.weight(left.grams)
        return f"{plastic}, {amount}"

    # ---- what the person says ----------------------------------------------
    def which_spool(self, plastic):
        """After a loading that went well, on a real printer."""
        self._loaded = plastic
        self._go(ASKS)

    def _go(self, step):
        if self.isVisible() and self.isAncestorOf(self.window().focusWidget()):
            self.heading.setFocus()             # so that Space presses nothing by accident
        self._step, self._busy = step, False
        self._saving += 1
        if step == SHOWS:
            self._loaded = ""
        self.line.clear()
        self.wrong.setText("")
        self._refresh()
        if step in (NEW, OTHER, CORRECT) and self.isVisible():
            self.line.setFocus()
            self._scroll_into_view()
            QTimer.singleShot(0, self, self._scroll_into_view)      # the page may still be growing

    def _scroll_into_view(self):
        area = self.parentWidget()
        while area is not None and not isinstance(area, QScrollArea):
            area = area.parentWidget()
        if area is not None and self.back.isVisible():
            area.widget().layout().activate()
            area.ensureWidgetVisible(self.back)

    def _fill(self, grams):
        self.line.setText(f"{grams:g}")
        self.line.setFocus()

    def _typed(self, _):
        self.wrong.setText("")
        self._refresh()

    def _save(self):
        if self._step not in (NEW, OTHER, CORRECT) or self._busy or self._in_the_way:
            return
        plastic, grams = self._loaded or self._plastic, number(self.line.text())
        if grams is None:
            self.wrong.setText(MAKES_NO_SENSE)
            self._refresh()
            return
        what = filament_left.new_spool if self._step == NEW else filament_left.correct
        self._keep(plastic, lambda: what(plastic, grams))

    def _forget(self):
        plastic = self._loaded or self._plastic
        if not self._busy and not self._in_the_way:
            self._keep(plastic, lambda: filament_left.forget(plastic))

    def _keep(self, plastic, work):
        self._saving += 1
        this, self._busy = self._saving, True
        self._last[plastic] = this

        def then(done):
            if done:
                self._tell_failed(plastic, "")
            if this != self._saving:            # they have gone on, and the card says how it is now
                if not done and self._last[plastic] == this:    # but not that this went wrong
                    now = self._recorder.spools.get(plastic)
                    known = now is not None and now.grams is not None
                    self._tell_failed(plastic, NOT_KEPT.format(plastic, OLD_ONE if known else NONE))
                return
            if done:
                self._go(SHOWS)
            else:
                self._busy = False
                self.wrong.setText(NOT_SAVED)
                self._refresh()
        self._recorder.do(work, then)
        self._refresh()

    def _tell_failed(self, plastic, words):
        if words or plastic in self._failed:
            self._failed.pop(plastic, None)
            if words:
                self._failed[plastic] = words
            self.not_kept.emit("\n".join(self._failed.values()))

    def was_read(self):
        """The person has closed the strip that said so."""
        self._failed.clear()

    def hideEvent(self, event):
        """Gone without an answer: nothing changes."""
        super().hideEvent(event)
        if not event.spontaneous() and self._step != SHOWS and not self._busy:     # not when only minimised
            self._go(SHOWS)

    # ---- showing it ---------------------------------------------------------
    @property
    def _in_the_way(self):
        return self._worker.in_the_way()

    def _show_material(self, name):
        if name != self._plastic:
            self._plastic = name
            if self._step != SHOWS and name != self._loaded:
                self._go(SHOWS)                 # it was about the other one
        self._refresh()

    def _refresh(self, *_):
        left, plastic, step = self._left, self._loaded or self._plastic, self._step
        entering = step in (NEW, OTHER, CORRECT)
        known = left is not None and left.grams is not None
        too_high, words, shown = "", "", ()
        if step == ASKS:
            heading, shown = "Which spool is this?", (self.same, self.a_new, self.other)
        elif entering:
            heading = "How much is on it?" if step != CORRECT else "How much is left?"
            words = ON_LABEL if step == NEW else WEIGH
            shown = (self.save, self.back, *((self.unknown,) if step != NEW and known else ()))
        elif not plastic:
            heading, words, too_high = self._of_all()
        elif left is None:
            heading = "Looking it up"           # the disk has not answered yet
        elif not known:
            heading, words, shown = f"{plastic}: not known", NOT_KNOWN, (self.new, self.correct)
        else:
            heading = (f"{print_words.weight(left.grams).capitalize()} of {plastic} left" if left.grams else
                       f"The {plastic} should be used up by now")
            words = f"{print_words.metres(left.mm)} {ABOUT}" if left.grams else ABOUT
            too_high = print_words.TOO_HIGH.get(left.too_high, "")
            shown = (self.new, self.correct)
        self.correct.setText("Correct the amount" if known else "A spool already used")
        for part, text in ((self.heading, heading), (self.words, words), (self.too_high, too_high)):
            part.setText(text)
            part.setVisible(bool(text))
        self.setVisible(bool(heading) and self._recorder is not None and not self._away)
        self.line.setVisible(entering)
        self.usual.setVisible(step == NEW)
        self.usual.setText(f"{USUAL} g")
        self.last.setVisible(step == NEW and self._size is not None)
        self.last.setText(f"{self._size or 0:g} g")
        reason = self._in_the_way
        free = not reason and not self._busy
        if not free and self.isVisible() and self.isAncestorOf(self.window().focusWidget()):
            self.heading.setFocus()             # else Qt gives the keyboard to STOP, and Space would press it
        for each in self.buttons:
            each.setVisible(each in shown)
        for each in (*self.buttons, self.usual, self.last):
            each.setEnabled(free)
        self.back.setEnabled(True)
        self.save.setEnabled(free and bool(self.line.text().strip()))
        self.line.setReadOnly(not free)
        self.wrong.setVisible(entering and bool(self.wrong.text()))
        self.why_not.setText(SAVING if self._busy else places.not_said_yet(reason))
        self.why_not.setVisible(bool(self.why_not.text() and shown))

    _away = False                   # while filament is being loaded

    def stay_away(self, away):
        """That page has a lot to say of its own, and nothing can be entered then."""
        if away != self._away:
            self._away = away
            self._refresh()

    def _of_all(self):
        """No plastic is chosen, so whatever is known. Often there is nothing: then no card."""
        known = [each for each in (self._recorder.spools if self._recorder else {}).values()
                 if each.grams is not None]
        if not known:
            return "", "", ""
        whys = dict.fromkeys(f"{each.plastic}: {print_words.TOO_HIGH[each.too_high]}" for each in known
                             if each.too_high)
        return (". ".join(f"{print_words.weight(each.grams).capitalize()} of {each.plastic} left" for each in known),
                "Choose the plastic to change this.", "\n".join(whys))


PANEL, ORDER, PLACE = SpoolPanel, 52, places.FILAMENT
