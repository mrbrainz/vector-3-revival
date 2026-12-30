"""How did it turn out? Good, Not right or neither, and a note. After a print, and in Past prints.

A note must not get lost: it is also saved on Return, and when this is hidden or shows another
print. Everything goes to the print it was asked about, however late it is.
"""
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget

from .. import past_prints, style
from ..record import Refused, together

ANSWERS = {past_prints.GOOD: "Good", past_prints.NOT_RIGHT: "Not right"}
LONGEST = 1000              # letters in a note
BOTH_KEPT = "This note was also changed in another place, so both texts were kept."
NOT_SAVED = "That could not be saved. Check that this Mac's disk is not full, then try again."


class TurnedOut(QWidget):
    answered = Signal(str)          # GOOD, NOT_RIGHT or NO_ANSWER, as pressed
    help_wanted = Signal(str)       # the key of a print that is not right
    failed = Signal()               # something about this print could not be saved after all

    def __init__(self, recorder, neither="No answer"):
        super().__init__()
        self._recorder = recorder
        self.key = ""
        self.turned_out = past_prints.NO_ANSWER
        self._kept = ""             # the note as it is on the disk, or on its way there
        self._seen = frozenset()    # the notes that what is on the page may replace: those that
                                    # the person has seen here, and never one they have not
        self._refused = None        # what could not be saved from here
        self._not_answered = False  # an answer could not be saved, and the page still says so
        self._on_the_way = []       # the print of each thing being saved: the list is older then

        self.question = style.role(QLabel("How did it turn out?"), "strong")
        self.buttons = {}
        row = QHBoxLayout()
        for answer, words in (*ANSWERS.items(), (past_prints.NO_ANSWER, neither)):
            button = self.buttons[answer] = QPushButton(words)
            button.clicked.connect(lambda _=False, answer=answer: self._answer(answer))
            row.addWidget(button)
        row.addStretch(1)
        self.what_wrong = QPushButton("What went wrong?")
        self.what_wrong.clicked.connect(lambda: self.help_wanted.emit(self.key))
        self.heading = style.role(QLabel("Your note"), "strong")
        self.line = QLineEdit()
        self.line.setMaxLength(LONGEST)
        self.line.setPlaceholderText("What do you want to remember?")
        self.line.setAccessibleName("Note about this print")
        self.line.returnPressed.connect(self.save)
        self.line.textChanged.connect(self._refresh)
        self.line.textEdited.connect(self._edited)
        self.keep = QPushButton("Save the note")
        self.keep.clicked.connect(self.save)
        note = QHBoxLayout()
        note.addWidget(self.line, 1)
        note.addWidget(self.keep)
        self.said = QLabel()
        self.said.setWordWrap(True)
        self.said.setTextFormat(Qt.TextFormat.PlainText)
        whole = QVBoxLayout(self)
        whole.setContentsMargins(0, 0, 0, 0)
        whole.addWidget(self.question)
        whole.addLayout(row)
        whole.addWidget(self.what_wrong, 0, Qt.AlignmentFlag.AlignLeft)
        whole.addWidget(self.heading)
        whole.addLayout(note)
        whole.addWidget(self.said)
        self._say("")
        self._refresh()

    def ask(self, key, turned_out=past_prints.NO_ANSWER, note=""):
        """About this print. The same one again never takes away what is being typed."""
        if key != self.key:
            self.save()
            self.key, self._not_answered = key, False
            self._say(NOT_SAVED if key in self._recorder.unsaved else "")
        elif key in self._on_the_way:
            return
        elif self.unsaved and (key in self._recorder.unsaved or self.line.text() != self._refused):
            note = None
        elif self._refused is not None and not self._not_answered:
            self._say("")               # it has been put right in another place
        self.turned_out = turned_out
        if note is not None:
            self._put(note)
            self._kept, self._refused = self.line.text(), None      # only a change is saved
            if key in self._recorder.unsaved:
                self._put(*self._recorder.unsaved[key])
        self._refresh()

    def _put(self, text, seen=frozenset()):
        self._seen = seen | {text}
        if text != self.line.text():
            self.line.setMaxLength(max(LONGEST, len(text)))     # never cut off what was kept
            self.line.setText(text)
            self.line.setCursorPosition(0)      # a long one shows its beginning

    def _edited(self, text):
        if text == self._kept:                  # put back as it was: nothing is left to save
            self._recorder.unsaved.pop(self.key, None)

    def forget(self):
        """The print is being deleted, so there is nothing to save any more."""
        self.key, self._kept = "", self.line.text()

    @property
    def unsaved(self):
        return bool(self.key) and self.line.text() != self._kept

    def save(self):
        if not self.unsaved:
            return
        key, before, text = self.key, self._kept, self.line.text()
        seen = self._seen
        self._seen, self._kept = seen | {text}, text
        self._on_the_way.append(key)

        def then(note):
            self._on_the_way.remove(key)
            done, both = note is not None, note not in (None, text)
            # What another place could not save is not lost by what happens to this one.
            unsaved = self._recorder.unsaved
            other = unsaved.pop(key, None)
            if other and other.text in (*seen, text):
                other = None
            if done:
                if other:
                    unsaved[key] = Refused(together(note, other.text), other.seen | {note})
                if both and key == self.key and self.line.text() == text:
                    self._put(note)
                    self._kept = note
            elif key not in self._recorder.deleted:
                unsaved[key] = Refused(together(other.text, text), other.seen | seen) if other \
                    else Refused(text, seen)            # also if another print shows by now
                if key == self.key and self._kept == text:
                    if other and self.line.text() == text:
                        self._put(*unsaved[key])
                    self._kept, self._refused = before, self.line.text()    # to be tried again
            self._went(key, done)
            if both and key == self.key:
                self._say(BOTH_KEPT)
        self._recorder.note(key, text, seen, then)
        self._refresh()

    def _answer(self, answer):
        key, before = self.key, self.turned_out
        if not key:
            return
        self.turned_out = answer
        self._on_the_way.append(key)
        self._refresh()

        def then(done):
            self._on_the_way.remove(key)
            if not done and key == self.key and self.turned_out == answer:
                self.turned_out = before
                self._not_answered = answer != before
            self._went(key, done or answer == before)   # no answer was no answer already
        self._recorder.answer(key, answer, then)
        self.answered.emit(answer)

    def _went(self, key, done):
        """Only about the print that shows. Past prints names the others."""
        if key == self.key:
            self._say("" if done and key not in self._recorder.unsaved else NOT_SAVED)
            self._refresh()
            if not done:
                self.failed.emit()

    def _say(self, words):
        self._not_answered = self._not_answered and bool(words)
        self.said.setText(words)
        self.said.setVisible(bool(words))

    def _refresh(self, *_):
        self.question.setText(f"How did it turn out? You said: {ANSWERS[self.turned_out]}."
                              if self.turned_out else "How did it turn out?")
        for answer, button in self.buttons.items():
            wanted = "main" if answer and answer == self.turned_out else ""
            if button.property("role") != wanted:
                style.role(button, wanted)
                button.style().unpolish(button)
                button.style().polish(button)
        # Never by itself: after a print the part may still be hot, and that comes first.
        self.what_wrong.setVisible(self.turned_out == past_prints.NOT_RIGHT)
        self.keep.setEnabled(self.unsaved)

    def showEvent(self, event):
        super().showEvent(event)
        self.line.setCursorPosition(0)

    def hideEvent(self, event):
        self.save()
        super().hideEvent(event)
