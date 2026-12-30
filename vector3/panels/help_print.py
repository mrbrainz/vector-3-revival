"""What went wrong?: pick what the print looks like, and try one thing at a time.

The problems, steps and words are those of went_wrong.py; this page adds no advice of its own.
It never uses the printer, so it works at any time, also during a print. Nothing is kept on the
disk: it knows the step only while the app is open, and any step can be opened.
"""
from PySide6.QtCore import QEvent, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QGroupBox, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy,
                               QVBoxLayout, QWidget)

from .. import places, style, went_wrong
from ..print_words import breakable
from .wrong_pictures import DRAWINGS, Drawing

LIST, STEP, PUT_BACK, STILL, HELPED, ALL, NONE = "list", "step", "put back", "still", "helped", "all", "none"
QUESTION = "What does the print look like?"
NEXT = "If you changed the setting, put it back before you try the next one."
LAST = "If you changed the setting, put it back."
PLA = "These tips are for PLA. With ABS, do not change the temperatures by them."
LOW = 420                   # when less than this many pixels show, the drawings are small
SMOKE = next(part for part in went_wrong.BEFORE if part[0].startswith("Smoke"))
BEFORE = tuple(part for part in went_wrong.BEFORE if part is not SMOKE)


def label(role="", text=""):
    made = style.role(QLabel(text), role)
    made.setWordWrap(True)
    made.setTextFormat(Qt.TextFormat.PlainText)
    return made


def open_page(link):
    """In the browser, and only after a click."""
    QDesktopServices.openUrl(QUrl(link))


def column(*widgets):
    made = QWidget()
    inside = QVBoxLayout(made)
    inside.setContentsMargins(0, 0, 0, 0)
    for widget in widgets:
        inside.addWidget(widget)
    return made


def row(*widgets):
    made = QWidget()
    inside = QHBoxLayout(made)
    inside.setContentsMargins(0, 0, 0, 0)
    for widget in widgets:
        inside.addWidget(widget)
    inside.addStretch(1)
    return made


class Card(QPushButton):
    """A button with a drawing and words that go on to the next line. All of it can be clicked."""

    def __init__(self, name, looks="", picture=None):
        super().__init__()
        style.role(self, "answer")
        self.setAutoDefault(False)
        self.setAccessibleName(name)
        self.setAccessibleDescription(looks)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        self.name = label("strong", name)
        words = QVBoxLayout()
        words.setSpacing(2)
        words.addStretch(1)
        words.addWidget(self.name)
        if looks:
            words.addWidget(label(text=looks))
        words.addStretch(1)
        self.picture = picture
        across = QHBoxLayout(self)
        across.setContentsMargins(13, 9, 13, 9)
        across.setSpacing(14)
        if picture is not None:
            across.addWidget(picture)
        across.addLayout(words, 1)
        for child in self.findChildren(QWidget):
            child.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def make_small(self, small):
        self.picture.make_small(small)
        self.layout().setContentsMargins(13, *((3, 13, 3) if small else (9, 13, 9)))

    def sizeHint(self):
        return self.layout().totalSizeHint()

    def minimumSizeHint(self):
        return self.layout().totalMinimumSize()


class HelpPrintPanel(QGroupBox):
    place_wanted = Signal(str)          # one of places.py
    print_wanted = Signal(str)          # the key of a print, to be opened in Past prints
    guide_wanted = Signal()
    alone = Signal(bool)                # a problem is open, so nothing else should be on the page

    def __init__(self, worker):
        super().__init__("What went wrong?")
        self._page, self._problem, self._number = LIST, None, 0
        self._key = ""                  # the print this is about, or ""
        self._listed = None

        def button(words, pressed):
            made = QPushButton(words)
            made.setAutoDefault(False)
            made.clicked.connect(lambda: pressed())
            return made

        # Always
        self.about = label()
        self.to_print = button("Back to that print", lambda: self.print_wanted.emit(self._key))
        self.about_row = QWidget()
        beside = QHBoxLayout(self.about_row)
        beside.setContentsMargins(0, 0, 0, 0)
        beside.addWidget(self.about, 1)
        beside.addWidget(self.to_print, 0, Qt.AlignmentFlag.AlignTop)
        self.heading = label("heading")
        self.to_guide = button("Go to the guide", self.guide_wanted.emit)
        self.top = QWidget()
        beside = QHBoxLayout(self.top)
        beside.setContentsMargins(0, 0, 0, 0)
        beside.addWidget(self.heading, 1)
        beside.addWidget(self.to_guide, 0, Qt.AlignmentFlag.AlignTop)
        self.smoke, self.looks_only, self.pla = label("strong", SMOKE[0]), label("small", SMOKE[1]), label("small", PLA)
        self.first_words = column(self.smoke, self.looks_only, self.pla)
        self.first_words.layout().setSpacing(2)

        # The list
        self.cards = {}
        for problem in went_wrong.PROBLEMS:
            card = Card(problem.name, problem.looks, Drawing(problem.key) if problem.key in DRAWINGS else None)
            card.clicked.connect(lambda _=False, key=problem.key: self._open_problem(key))
            self.cards[problem.key] = card
        self.more = button("More problems", self._show_more)
        self.others = column(*(self.cards[each.key] for each in went_wrong.PROBLEMS if not each.first))
        self.none = Card("None of these")
        self.none.clicked.connect(lambda: self._show(NONE))
        self.list = column(*(self.cards[each.key] for each in went_wrong.PROBLEMS if each.first),
                           row(self.more), self.others, self.none)
        self.others.hide()

        # One step, and what comes after it
        self.count = label("strong")
        self.title_ = label("subheading")
        self.how, self.why, self.known = label(), label(), label()
        self.go = style.role(button("", self._go), "main")
        self.read = button("Read more", lambda: open_page(self.step.link))
        self.links = row(self.go, self.read)
        self.helped = button("It helped", lambda: self._show(HELPED))
        self.not_helped = button("It did not help", self._not_helped)
        self.answers = row(self.helped, self.not_helped)
        self.next = style.role(button("Go on", self._next), "main")
        self.next_row = row(self.next)
        self.then = QVBoxLayout()       # the card of the problem it leads to
        self.then_row = QWidget()
        self.then.setContentsMargins(0, 0, 0, 0)
        self.then_row.setLayout(self.then)
        self.leads = {}
        for problem in went_wrong.PROBLEMS:
            if problem.then and problem.then not in self.leads:
                card = self.leads[problem.then] = Card(f"Go to \"{went_wrong.find(problem.then).name}\"")
                card.clicked.connect(lambda _=False, key=problem.then: self._open_problem(key))
                self.then.addWidget(card)
        self.steps = QVBoxLayout()
        self.steps.setContentsMargins(0, 0, 0, 0)
        self.steps_row = QWidget()
        self.steps_row.setLayout(self.steps)
        self.step_cards = []
        for number in range(max(len(problem.steps) for problem in went_wrong.PROBLEMS)):
            card = Card("")
            card.clicked.connect(lambda _=False, number=number: self._show(STEP, number))
            self.step_cards.append(card)
            self.steps.addWidget(card)
        self.all = button("Show all the steps", lambda: self._show(ALL))
        self.back = button("Back to the list", lambda: self._show(LIST))
        self.ways = row(self.all, self.back)
        self.before = column(*(label("strong" if bold else "", bold or text) if not (bold and text) else
                               column(label("strong", bold), label(text=text)) for bold, text in BEFORE))

        whole = QVBoxLayout(self)
        for widget in (self.about_row, self.top, self.first_words, self.list, self.count, self.title_, self.how,
                       self.why, self.known, self.links, self.answers, self.next_row, self.then_row,
                       self.steps_row, self.ways, self.before):
            whole.addWidget(widget)
        self._refresh()

    @property
    def _around(self):
        """The window's part that scrolls."""
        around = self.parentWidget()
        while around is not None and not isinstance(around, QScrollArea):
            around = around.parentWidget()
        return around

    def showEvent(self, event):
        super().showEvent(event)
        if self._around is not None:
            self._around.viewport().installEventFilter(self)    # the same one again changes nothing
            self._fit()

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Resize:
            self._fit()
        return False

    def _fit(self):
        """In a low window the drawings are small, so that more than one problem is in sight."""
        small = self._around.viewport().height() < LOW
        for card in self.cards.values():
            if card.picture is not None and card.picture.small != small:
                card.make_small(small)

    # ---- which print it is about -------------------------------------------
    def listen_to(self, recorder):
        recorder.listed.connect(self._take)

    def _take(self, listed):
        """The print may have been deleted meanwhile, but the help stays as it is."""
        self._listed = {one.key: one.file for one in listed.prints}
        if self._key and self._key not in self._listed:
            self._key = ""
        self._show_about()

    def open(self, key):
        """About this print. The same one again goes on where it was."""
        if key != self._key:
            self._key = key
            self._show(LIST)
        self._show_about()

    def _show_about(self):
        name = (self._listed or {}).get(self._key, "")
        self.about.setText(f"About your print {breakable(name)}" if name else "About the print that just ended")
        self.about_row.setVisible(bool(self._key))
        if self._page == HELPED:
            self.how.setVisible(bool(self._key))

    # ---- what was pressed --------------------------------------------------
    @property
    def step(self):
        return went_wrong.NONE_OF_THESE if self._page == NONE else self._problem.steps[self._number]

    @property
    def _is_last(self):
        return self._number + 1 == len(self._problem.steps)

    def _open_problem(self, key):
        self._problem = went_wrong.find(key)
        self._show(STEP, 0)

    def _show_more(self):
        shown = self.others.isHidden()
        self.others.setVisible(shown)
        self.more.setText("Fewer problems" if shown else "More problems")

    def _not_helped(self):
        if self.step.sets:
            self._show(PUT_BACK)
        else:
            self._next()

    def _next(self):
        if self._is_last:
            self._show(STILL)
        else:
            self._show(STEP, self._number + 1)

    def _go(self):
        self.place_wanted.emit(places.PAST if self._page == NONE else self.step.place)

    # ---- showing it --------------------------------------------------------
    def _show(self, page, number=None):
        had_keys = self.isVisible() and self.isAncestorOf(self.window().focusWidget())
        self._page = page
        self._number = self._number if number is None else number
        if had_keys:                    # else Qt gives the keyboard to another button, or to Stop
            self.heading.setFocus()
        self._refresh()
        self.alone.emit(page != LIST)
        QTimer.singleShot(0, self, self._to_top)

    def show_list(self):
        if self._page != LIST:
            self._show(LIST)

    def _to_top(self):
        around = self._around
        if around is not None and self.isVisible():
            around.verticalScrollBar().setValue(self.mapTo(around.widget(), self.rect().topLeft()).y())

    def _refresh(self):
        page, problem = self._page, self._problem
        a_step = page in (STEP, NONE)
        self.heading.setText({LIST: QUESTION, NONE: "None of these"}.get(page) or problem.name)
        self.list.setVisible(page == LIST)
        self.to_guide.setVisible(page == LIST)
        self.first_words.setVisible(page in (LIST, STEP, NONE))
        self.looks_only.setVisible(page in (LIST, NONE))
        self.pla.setVisible(page in (LIST, STEP))
        self.before.setVisible(page in (LIST, STEP, ALL))

        step = self.step if page != LIST else None
        words = {self.count: "", self.title_: "", self.how: "", self.why: "", self.known: ""}
        if page == STEP:
            words[self.count] = ("Try this first" if self._number == 0 else
                                 f"Step {self._number + 1} of {len(problem.steps)}")
        if a_step:
            words[self.title_], words[self.how] = step.title, step.how
            words[self.why] = f"Why: {step.why}" if step.why else ""
            words[self.known] = " ".join(filter(None, (f"{step.known}.", step.known_more)))
        elif page == PUT_BACK:
            words[self.how] = LAST if self._is_last else NEXT
        elif page == STILL:
            words[self.how] = f"Still no better: {problem.still}"
        elif page == HELPED:
            words[self.title_] = "Good. Keep that setting." if step.sets else "Good."
            words[self.how] = "Write it in the note of this print." if self._key else ""
        elif page == ALL:
            words[self.count] = "All the steps, in the order to try them"
        for widget, text in words.items():
            widget.setText(text)
            widget.setVisible(bool(text))

        place = (places.PAST if page == NONE else step.place) if a_step else ""
        self.go.setText(f"Go to {place}")
        self.go.setVisible(bool(place))
        self.read.setVisible(bool(a_step and step.link))
        self.links.setVisible(bool(place or a_step and step.link))
        self.answers.setVisible(page == STEP)
        self.next_row.setVisible(page == PUT_BACK)
        self.then_row.setVisible(page == STILL and bool(problem.then))
        for key, card in self.leads.items():
            card.setVisible(page == STILL and key == problem.then)
        self.steps_row.setVisible(page == ALL)
        for number, card in enumerate(self.step_cards):
            there = page == ALL and number < len(problem.steps)
            card.setVisible(there)
            if there:
                card.name.setText(f"{number + 1}. {problem.steps[number].title}")
                card.setAccessibleName(card.name.text())
        self.all.setVisible(page in (STEP, STILL, PUT_BACK))
        self.ways.setVisible(page != LIST)
        self._show_about()


PANEL, ORDER, PLACE = HelpPrintPanel, 68, places.HELP
