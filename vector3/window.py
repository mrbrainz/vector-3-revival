"""The main window: a list of places, one at a time, and looking after closing safely.

Stop, the temperatures and the messages are outside the places, so they always show. The
panels are found by themselves: see panels/__init__.py to add one.
"""
from PySide6.QtCore import QEvent, QPoint, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QGuiApplication, QKeySequence
from PySide6.QtWidgets import (QFileDialog, QFrame, QHBoxLayout, QLabel, QMainWindow, QMenuBar,
                               QMessageBox, QPushButton, QScrollArea, QVBoxLayout, QWidget)

from . import link as L
from . import chooser, computer, places, ports, print_words, style
from .fake_printer import FakePort
from .moves import NO_ANSWER
from .panels import find_panels
from .panels.connection import ConnectionPanel
from .panels.setup import LEVEL
from .panels.temperatures import Temperatures
from .panels.trouble import WATCH_IT, DangerPage
from .printjob import BY_YOU
from .record import CLOSING

EMERGENCY = "Stop can take 15 seconds or more. Emergency: use the printer's power switch."
PRACTICE = "PRACTICE on the pretend printer. Nothing real heats or moves."
# What a print keeps from being used, in each place. Everything can still be read.
IN_USE = {
    places.SET_UP: "The Stop test comes back when the print is done.",
    places.FILAMENT: "The nozzle is in use. Loading, unloading and changing the plastic come back "
                     "when the print is done.",
    places.BED: "The bed is in use. The paper test, levelling and moving the bed come back when the "
                "print is done.",
}
SEE_THE_PRINT_PAGE = "{}. The Print page says what happened. Press Carry on to use the printer again."
UNTIL_CARRY_ON = "Nothing more happens until you press Carry on."
OFF_NOW = "The heaters are off now."
NOT_ANY_MORE = "The printer is not connected any more. Its heaters were off."
SWITCH_OFF = "Switch the printer off at its power switch now."


class Banner(QFrame):
    """A coloured strip of text, hidden while there is nothing to say."""

    def __init__(self, kind, button_text=None):
        super().__init__()
        self.setProperty("kind", kind)      # its colour is in style.py
        self.label = QLabel()
        self.label.setWordWrap(True)
        self.label.setTextFormat(Qt.TextFormat.PlainText)
        layout = QHBoxLayout(self)
        layout.addWidget(self.label, 1)
        if button_text:
            self.button = QPushButton(button_text)
            layout.addWidget(self.button)
        self.hide()

    def say(self, text):
        self.label.setText(text)
        self.show()


class LeaveQuestion(QFrame):
    """Asked in the page, above it and never over Stop, before a hot job is left."""

    def __init__(self):
        super().__init__()
        heading = style.role(QLabel("Leave and turn the heat off?"), "subheading")
        words = QLabel("The nozzle is being heated to move filament. Leaving ends that job.")
        for label in (heading, words):
            label.setWordWrap(True)
        self.stay = style.role(QPushButton("Stay here"), "main")
        self.leave = QPushButton("Leave, heat off")
        buttons = QHBoxLayout()
        for button in (self.stay, self.leave):
            button.setAutoDefault(False)
            buttons.addWidget(button)
        buttons.addStretch(1)
        layout = QVBoxLayout(self)
        layout.addWidget(heading)
        layout.addWidget(words)
        layout.addLayout(buttons)
        self.hide()


class JobStrip(QFrame):
    """Above the page, in the other places: what is going on, and the way back to it."""
    back = Signal(str)                  # the place to go to

    def __init__(self):
        super().__init__()
        self._place = ""
        self.doing = style.role(QLabel(), "strong")
        self.why = QLabel()
        for label in (self.doing, self.why):
            label.setWordWrap(True)
            label.setTextFormat(Qt.TextFormat.PlainText)
        self.button = QPushButton()
        self.button.setAutoDefault(False)
        style.role(self.button, "")
        self.button.clicked.connect(lambda: self.back.emit(self._place))
        top = QHBoxLayout()
        top.addWidget(self.doing, 1)
        top.addWidget(self.button)
        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(self.why)
        self.hide()

    @property
    def finished(self):
        """Its button is the yellow one."""
        return not self.isHidden() and self.button.property("role") == "main"

    def say(self, doing, why, button, place, urgent=False, finished=False):
        """`why`: what cannot be used here meanwhile, or ""."""
        self._place = place
        for widget, role in ((self.doing, "subheading" if urgent else "strong"),
                             (self.button, "main" if finished else "")):
            if widget.property("role") != role:
                style.role(widget, role)
                widget.style().polish(widget)
        self.doing.setText(doing)
        self.why.setText(why)
        self.why.setVisible(bool(why))
        self.button.setText(button)
        self.show()


class PlaceList(QWidget):
    """The list down the side. It only says what was pressed; the window decides."""
    pressed = Signal(str)

    def __init__(self):
        super().__init__()
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        self.buttons = {}
        for name in places.PLACES:
            button = self.buttons[name] = style.PlaceButton(name)
            button.clicked.connect(lambda _=False, name=name: self.pressed.emit(name))
            column.addWidget(button)
        column.addStretch(1)
        # Room for all of them from the start, so the window never grows when one comes or goes.
        self.setMinimumHeight(len(self.buttons) * style.PlaceButton.HIGH
                              + (len(self.buttons) - 1) * column.spacing())

    def mark(self, current):
        """Also undoes the tick that a click puts on a place that did not open."""
        for name, button in self.buttons.items():
            button.setChecked(name == current)


class MainWindow(QMainWindow):
    def __init__(self, worker, make_port=FakePort, look=ports.look, close_wait=20.0):
        super().__init__()
        self.setWindowTitle("Vector 3")
        self.worker = worker
        self.safe_to_close = False      # heaters confirmed off, or the owner chose to
        self._closing = False
        self._halted_by = ""            # why nothing more happens until Carry on, if so
        self._halted_short = ""         # the same without the heat, if the page says that
        self._still_on = ""             # why the heat had to go off, while that has not worked yet
        self._question = None           # about heaters that may still be on
        self._print_question = None     # about ending a print

        self.danger = DangerPage(worker)
        self.danger.connect_wanted.connect(self._connect_again)
        self.halted = Banner("halted", "Carry on")
        self.halted.button.clicked.connect(self._carry_on)
        self.notice = Banner("notice", "OK")
        self.notice.button.clicked.connect(self.notice.hide)
        self.not_saved = Banner("notice", "OK")         # a strip of its own: other news never takes it away
        self.not_saved.button.clicked.connect(self.not_saved.hide)
        self.not_kept = Banner("notice", "OK")          # and one for how much filament is left
        self.connection = ConnectionPanel(worker, make_port, look)
        self.temperatures = Temperatures(worker)
        self.connection.another_printer.connect(self.temperatures.forget)
        self.panels = [self.connection]
        self.pages = {name: QWidget() for name in places.PLACES}
        for page in self.pages.values():
            QVBoxLayout(page).setContentsMargins(0, 0, 0, 0)
            page.hide()
        self._put(self.connection, places.PRINTER)
        for name, place, panel in find_panels():
            made = panel(worker)
            setattr(self, name, made)           # window.filament and so on
            self.panels.append(made)
            self._put(made, place)

        self.filament.take_in(self.material)
        self.filament.jam_wanted.connect(self.jam.open)
        self.jam.alone.connect(self.filament.setHidden)     # one or the other
        self.jam.alone.connect(self.spool.stay_away)

        column = QVBoxLayout()
        for page in self.pages.values():
            column.addWidget(page)
        column.addStretch(1)
        inside = QWidget(objectName="inside")
        inside.setLayout(column)
        self._scroll = scroll = QScrollArea(widgetResizable=True, frameShape=QFrame.Shape.NoFrame)
        scroll.setWidget(inside)
        scroll.viewport().setAutoFillBackground(False)      # the pegboard shows through
        inside.setAutoFillBackground(False)
        self.places = PlaceList()
        self.places.pressed.connect(self._place_pressed)
        self.place = ""                 # the one that shows
        self._wanted = None             # (place, panel) to open after the question
        self._test_news = ""            # how a Stop test ended, while that is news
        self._errand = None             # (step, place): sent there by a step of Set up
        self.leaving = LeaveQuestion()
        self.leaving.stay.clicked.connect(self._stay)
        self.leaving.leave.clicked.connect(self._leave)
        self.strip = JobStrip()
        self.strip.back.connect(self._back_to_job)
        self.setAcceptDrops(True)       # print files, on the Print page only
        right = QVBoxLayout()
        right.addWidget(self.not_saved)
        right.addWidget(self.not_kept)
        right.addWidget(self.strip)
        right.addWidget(self.leaving)
        right.addWidget(scroll, 1)
        self.below = QWidget()          # all that makes room for the danger page
        middle = QHBoxLayout(self.below)
        middle.setContentsMargins(0, 0, 0, 0)
        middle.addWidget(self.places)
        middle.addLayout(right, 1)
        whole = style.Bench()
        layout = QVBoxLayout(whole)
        layout.addWidget(self._make_bar())
        layout.addWidget(self.danger, 1)
        layout.addWidget(self.halted)
        layout.addWidget(self.notice)
        layout.addWidget(self.below, 1)
        self.setCentralWidget(whole)
        self.printing.record_with(self.past.recorder)
        self.filament.used.connect(self.past.recorder.used)
        self.jam.used.connect(self.past.recorder.used)
        self.spool.record_with(self.past.recorder)
        self.filament.loaded.connect(self._ask_which_spool)
        self.filament.job_changed.connect(lambda: self.spool.stay_away(self.filament.under_way))
        self.printing.past_wanted.connect(self._open_past)
        self.help_print.listen_to(self.past.recorder)
        self.help_print.print_wanted.connect(self._open_past)
        self.help_print.place_wanted.connect(self._place_wanted)
        self.help_print.guide_wanted.connect(self.show_guide)
        self.help_print.alone.connect(self.guide.setHidden)
        for asked in (self.printing.turned_out, self.past.turned_out):
            asked.help_wanted.connect(self._what_went_wrong)
        if computer.MAC:
            self._make_menu()
        self.resize(760, 780)
        style.apply(self)
        self._settle_setup()
        self._show_place(places.PRINT if self.setup.finished else places.SET_UP)
        self._rest_keyboard()                   # else the first in line gets it: STOP
        # Never so narrow that the right-hand side is cut off, in any place. Places that
        # have not been shown yet do not know their fonts until they are polished.
        for each in (*inside.findChildren(QWidget), *self.danger.findChildren(QWidget)):
            each.ensurePolished()
        widest = max(page.minimumSizeHint().width() for page in self.pages.values())
        margins = column.contentsMargins()
        scroll.setMinimumWidth(widest + margins.left() + margins.right() + 12)

        self._patience = QTimer(self, singleShot=True, interval=int(close_wait * 1000))
        self._patience.timeout.connect(self._closing_is_slow)
        worker.problem.connect(self._tell)
        worker.not_saved.connect(self.not_saved.say)
        self.spool.not_kept.connect(lambda words: self.not_kept.say(words) if words else self.not_kept.hide())
        self.not_kept.button.clicked.connect(self.not_kept.hide)
        self.not_kept.button.clicked.connect(self.spool.was_read)
        worker.state_changed.connect(self._state_changed)
        worker.stopping.connect(self._stopping)
        worker.stopped.connect(self._stopped)
        worker.restarted.connect(self._restarted)
        worker.closed.connect(self._printer_closed)
        self.printing.print_ended.connect(self._print_ended)
        self.printing.guide_wanted.connect(self.show_guide)
        self.printing.chooser_opened.connect(self._place_chooser)
        self.setup.carry_on_wanted.connect(self._carry_on)
        self.printing.carry_on_wanted.connect(self._carry_on)
        self.printing.progressed.connect(self._show_halted)
        self.setup.go_to.connect(self._go_to)
        self.setup.practise.connect(self.connection.start)
        self.setup.turned.connect(self._setup_turned)
        self.setup.counting.connect(self._show_strip)
        self.setup.told.connect(self._stop_test_over)
        self.slicer.go_to.connect(lambda name: self.show_panel(getattr(self, name)))
        self.slicer.ready.connect(self.setup.slicer_ready)
        self.slicer.leads.connect(lambda _: self._show_yellow())
        self.paper_test.slicer_needed.connect(self.slicer.call_for)
        self.setup.progressed.connect(self._setup_progressed)
        self.paper_test.levelled.connect(self.setup.levelled)
        self.filament.loaded.connect(self.setup.filament_loaded)
        self.filament.job_changed.connect(self._filament_changed)
        self.jam.job_changed.connect(self._filament_changed)
        # Shortly after the news, once every panel has heard it too.
        self._status_soon = QTimer(self, singleShot=True, interval=30)
        self._status_soon.timeout.connect(self._show_statuses)
        for news in (worker.reading, worker.state_changed, worker.busy_changed, worker.claimed,
                     worker.material_changed, worker.stopping, worker.stopped, worker.restarted,
                     worker.closed, self.setup.progressed, self.printing.progressed, self.past.standing_changed, self.past.recorder.left,
                     self.paper_test.job_changed):
            news.connect(self._statuses_changed)
        self._show_statuses()
        for news in (worker.state_changed, worker.stopping, worker.stopped, worker.closed):
            news.connect(self._show_practice)

    def _setup_progressed(self):
        self._settle_setup()
        self._show_practice()
        self._forget_test_news()
        self._show_strip()
        self._show_halted()

    def _setup_turned(self):
        if self.setup.isVisible():
            self._scroll_to(self.setup)

    def _go_to_step(self, panel):
        """To where a step of Set up is done. The way back shows until the person goes elsewhere."""
        step = self.setup.errand
        self.show_panel(panel)
        if step and self.place == self.place_of(panel) != self.place_of(self.setup):
            self._errand = step, self.place
            self._show_strip()

    def _back_to_job(self, place):
        self.open_place(place, self.setup if place == self.place_of(self.setup) else None)

    def _stop_test_over(self, how, why):
        """Said once: by the page in Set up, or here for somebody in another place."""
        if self.danger.isVisible() or self._closing:
            return
        if self.place != self.place_of(self.setup):
            self._test_news = how
            self._tell(how)
        elif why and self.notice.label.text() == why:
            self.notice.hide()

    def _forget_test_news(self):
        """Set up says it too, and in the next test "The heat is off" would not be true."""
        if self._test_news and (self.setup.test is not None or self.place == self.place_of(self.setup)):
            if self.notice.label.text() == self._test_news:
                self.notice.hide()
            self._test_news = ""

    def restyle(self, *_):
        """The Mac changed between light and dark mode."""
        style.restyle(self)

    def _make_bar(self):
        """Never scrolls and is never disabled: temperatures, Stop, and PRACTICE."""
        self.stop = style.role(QPushButton("STOP"), "stop")
        self.stop.setFixedSize(150, 54)
        self.stop.clicked.connect(lambda: self.worker.stop_printer())
        self.practice = style.role(QLabel(PRACTICE), "practice")
        emergency = QLabel(EMERGENCY)
        for label in (self.practice, emergency):
            label.setWordWrap(True)
        self.practice.hide()
        top = QHBoxLayout()
        top.addWidget(self.temperatures)
        top.addStretch(1)
        top.addWidget(self.stop)
        self.bar = style.TopBar()
        layout = QVBoxLayout(self.bar)
        layout.addLayout(top)
        layout.addWidget(emergency)
        layout.addWidget(self.practice)
        return self.bar

    def _make_menu(self):
        """The Mac puts this one in the app's own menu, where people look for it, and hides
        the menu made here. It has no parent, so that it takes no room in the window."""
        self.menu = QMenuBar()
        self.open_settings = QAction("Settings...", self)
        self.open_settings.setMenuRole(QAction.MenuRole.PreferencesRole)
        self.open_settings.setShortcut(QKeySequence.StandardKey.Preferences)
        self.open_settings.triggered.connect(self._open_settings)
        self.menu.addMenu("Vector 3").addAction(self.open_settings)

    def _open_settings(self):
        if self.danger.isHidden():          # that page and STOP are all there is then
            self._place_pressed(places.SETTINGS)

    def _show_practice(self, *_):
        """Only when it is certain. The Stop test lets go of the printer for a moment."""
        port = self.worker.supervisor.port
        self.practice.setVisible(
            bool(port) and not ports.is_real(port)
            and (self.worker.link.state != L.DISCONNECTED or self.worker.supervisor.danger
                 or self.setup.test is not None))

    # ---- places ------------------------------------------------------------
    def _put(self, panel, place):
        self.pages[place].layout().addWidget(panel)

    def place_of(self, panel):
        return next(name for name, page in self.pages.items() if page.isAncestorOf(panel))

    def _place_pressed(self, name):
        # A message or the paper test has just sent the person to that card.
        self.open_place(name, self.slicer if name == places.SETTINGS and self.slicer.called_for else None)

    def _go_to(self, name):
        if name == "slicer":
            self.slicer.call_for()
        elif name == "filament":
            self.jam.put_away()
        self._go_to_step(getattr(self, name))

    def _place_wanted(self, name):
        """From the help, which sends people to one of two cards on the Filament page."""
        if name == places.JAM:
            self.jam.open()
            name = places.FILAMENT
        elif name == places.FILAMENT:
            self.jam.put_away()
        self.open_place(name)

    @property
    def _hot_job(self):
        """Moving filament, or clearing a jam: leaving the page ends it."""
        return self.filament.hot or self.jam.hot

    def _open_past(self, key):
        self.past.open(key)
        self.open_place(places.PAST)

    def _what_went_wrong(self, key):
        self.help_print.open(key)
        self.show_panel(self.help_print)

    def open_place(self, name, panel=None):
        """The one way to another place, as leaving a hot filament job, or a jam, ends it."""
        self._wanted = None
        if name != self.place and self._hot_job and self.place_of(self.filament) == self.place:
            self._wanted = name, panel
        elif name != self.place:
            self._show_place(name)
        self._ask_to_leave(self._wanted is not None)
        self.places.mark(self.place)
        if panel is not None and self._wanted is None:
            self._scroll_to(panel)

    def focusNextPrevChild(self, forward):
        """A button gets the keyboard only when a person goes there with Tab, STOP above all.

        Qt also comes here by itself, when what had the keyboard has just been hidden or gone
        grey. The next in line would get it, and the Space bar would then press that: STOP, or
        "End the test"."""
        now = self.focusWidget()
        if now is None or now.isVisibleTo(self) and now.isEnabled():
            return super().focusNextPrevChild(forward)
        self._rest_keyboard(now)
        return True

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.ActivationChange and self.focusWidget() is None:
            self._rest_keyboard()               # else the first in line gets it on coming back: STOP

    def _rest_keyboard(self, after=None):
        """Where it presses nothing: the heading of the same panel, if that still shows. Tab
        goes on from there."""
        while after is not None:
            heading = getattr(after, "heading", None)
            if isinstance(heading, QLabel) and heading.isVisibleTo(self):
                heading.setFocus()
                return
            after = after.parentWidget()
        (self._scroll if self._scroll.isVisibleTo(self) else self.bar).setFocus()

    def _show_place(self, name):
        if self.place:
            self.pages[self.place].hide()       # a hot job with the filament turns its heat off here
        self.place = ""
        self._settle_setup()
        # The one place that can go away: its panel has just moved.
        self.place = name if name != places.SET_UP else self.place_of(self.setup)
        if self._errand and self._errand[1] != self.place:
            self._errand = None
        self._forget_test_news()
        self.pages[self.place].show()
        self.places.mark(self.place)
        self._show_strip()
        self._show_halted()
        self._scroll.verticalScrollBar().setValue(0)

    def _settle_setup(self):
        """Set up is a place until it is done, then part of Printer. Never moved while the
        person is looking at it, or during a Stop test."""
        now = self.place_of(self.setup)
        if now != self.place and self.setup.test is None:
            wanted = places.PRINTER if self.setup.finished else places.SET_UP
            if wanted != now:
                self._put(self.setup, wanted)
                self.setup.show()
        for name, page in self.pages.items():
            self.places.buttons[name].setVisible(
                page.layout().count() > 0 and (computer.MAC or name != places.SETTINGS))

    def _statuses_changed(self, *_):
        if not self._status_soon.isActive():
            self._status_soon.start()

    def _show_statuses(self):
        """How each place stands. Only what the app knows. Help has nothing to say."""
        for name, status in ((places.SET_UP, self.setup.standing), (places.PRINT, self.printing.standing),
                             (places.FILAMENT, self.spool.standing(self.material.standing)),
                             (places.BED, self.paper_test.standing),
                             (places.PAST, self.past.standing), (places.PRINTER, self.connection.standing)):
            self.places.buttons[name].say(status)
        self._show_strip()

    def _show_strip(self):
        self._say_strip()
        self._show_yellow()

    def _show_yellow(self):
        """One yellow button in each place: the next thing for whoever came there. Once a step of
        Set up is done, that is the one in the strip, back to the steps."""
        done = self.strip.finished
        levels = bool(self._errand and self._errand[0] == LEVEL)
        self.slicer.may_lead(not done)
        self.connection.lead(not done)
        self.paper_test.lead("" if done else "level" if levels else "start")

    def _say_strip(self):
        """One strip and one sentence, not a reason in every panel. Only one job goes on at a time."""
        setup = self.place_of(self.setup)
        if self.setup.going_on and self.place != setup:
            self.strip.say(self.setup.going_on, "", "Back to the Stop test", setup, urgent=bool(self.setup.asks))
            return
        if self.paper_test.going_on and self.place != places.BED:
            self.strip.say(self.paper_test.going_on, "", self.paper_test.way_back, places.BED)
            return
        if not self.printing.running or self.place == places.PRINT:
            if self._errand and not self.worker.in_the_way():       # a job needs the room itself
                words, done = self.setup.how_far(self._errand[0])
                self.strip.say(words, "", "Back to the steps", setup, finished=done)
            else:
                self.strip.hide()
            return
        here = places.SET_UP if self.place == self.place_of(self.setup) else self.place
        self.strip.say(self.printing.going_on, IN_USE.get(here, ""), "Back to the print", places.PRINT)

    # ---- a print file dragged on to the Print page ---------------------------
    def _dragged(self, event):
        files = [url.toLocalFile() for url in event.mimeData().urls()]
        return files if self.below.isVisible() and self.place == places.PRINT and self.printing.can_take(files) else []

    def dragEnterEvent(self, event):
        self._take(event)

    def dragMoveEvent(self, event):
        self._take(event)

    def _take(self, event):
        if self._dragged(event):
            event.setDropAction(Qt.DropAction.CopyAction)
            event.accept()
        else:
            event.ignore()              # the Mac shows it going back

    def dropEvent(self, event):
        files = self._dragged(event)
        self._take(event)
        if files:
            self.printing.drop(files)

    def _ask_to_leave(self, asked):
        self.leaving.setVisible(asked)
        self.filament.keys_off = self.jam.keys_off = asked      # a key answers one question at a time

    def _stay(self):
        self._wanted = None
        self._ask_to_leave(False)

    def _leave(self):
        if self._wanted is not None:
            (name, panel), self._wanted = self._wanted, None
            self._ask_to_leave(False)
            self._show_place(name)
            if panel is not None:
                self._scroll_to(panel)

    def _filament_changed(self):
        """The job may end by itself, or by Stop, while the question is there."""
        if self._wanted is not None and not self._hot_job:
            self._stay()

    def _ask_which_spool(self):
        if self.filament.run.real:              # practice uses none, and nothing was put on
            self.spool.which_spool(self.filament.run.melt.plastic)

    def show_guide(self):
        """Always allowed. Stop and the messages are outside the part that scrolls."""
        self.help_print.show_list()             # the guide hides while a problem is open
        self.show_panel(self.guide)

    def show_panel(self, panel):
        self.open_place(self.place_of(panel), panel)

    def _scroll_to(self, panel):
        # Later, once there is room for it.
        def scroll():
            if panel.isVisible():
                self._scroll.verticalScrollBar().setValue(
                    panel.mapTo(self._scroll.widget(), QPoint(0, 0)).y())
        QTimer.singleShot(0, self, scroll)

    # ---- closing ---------------------------------------------------------
    def closeEvent(self, event):
        if self.safe_to_close:
            self.printing.turned_out.save()     # a note that is still being typed
            self.past.finish()
            event.accept()
            return
        event.ignore()
        if self._closing:
            return
        if self.printing.running:
            self._ask_about_print()
        else:
            self.close_without_asking()

    def close_without_asking(self):
        """Heaters off, then close. For signals: nobody may be there to answer."""
        if self._closing:
            return
        self._closing = True
        if self._print_question is not None:
            self._print_question.hide()
        self._halt("")
        self._tell("Turning the heaters off before closing. This can take half a minute.")
        self._patience.start()
        self.worker.close_printer()

    def _ask_about_print(self):
        """The print carries on until this is answered, and Stop stays within reach."""
        if self._print_question is None:
            box = self._print_question = QMessageBox(self)
            box.setWindowModality(Qt.WindowModality.NonModal)
            box.setIcon(QMessageBox.Icon.Warning)
            box.setWindowTitle("A print is going on")
            box.setText("Closing the app ends the print.")
            box.setInformativeText("It cannot be continued afterwards. The heaters are turned off first.")
            self.keep_printing = box.addButton("Keep printing", QMessageBox.ButtonRole.RejectRole)
            self.end_print = box.addButton("End the print and close",
                                           QMessageBox.ButtonRole.DestructiveRole)
            box.setDefaultButton(self.keep_printing)
            box.setEscapeButton(self.keep_printing)
            box.buttonClicked.connect(self._answered_about_print)
        self._show_below_bar(self._print_question)
        self._print_question.raise_()
        self._print_question.activateWindow()

    def _answered_about_print(self, button):
        if button is self.end_print:
            self.close_without_asking()

    def _print_ended(self):
        """Stay open: closing now could hide how the print went."""
        if self._print_question is not None and self._print_question.isVisible():
            self._print_question.hide()
            self._tell("The print has ended, so the app stayed open. You can close it now.")
        if self.printing.went_wrong and not self._closing:
            self.open_place(places.PRINT)       # what happened, and what to do with the plastic
            if not self.danger.isVisible():
                self.printing.ended.setFocus()  # so that Space and Return press nothing
        self._show_halted()

    def _printer_closed(self, warning):
        """Also arrives late, after the owner chose to keep the window open."""
        self._patience.stop()
        if warning:
            self._heat_not_off(warning)
            return
        self._danger_over()
        if self._closing:
            self._close_now()
        else:
            self._tell("The heaters are now off, and the printer is disconnected.")

    def _closing_is_slow(self):
        self._heat_not_off(f"The printer has not confirmed it yet. {SWITCH_OFF}")

    def _heat_not_off(self, warning):
        self.notice.hide()
        self._still_on = self._still_on or CLOSING
        self._show_danger()
        if not self._closing:
            return
        if self._question is None:
            self._question = self._make_question()
        self._question.setInformativeText(warning)
        self._show_below_bar(self._question)

    def _clear_spot(self, size):
        """Where a box of this size is not over Stop."""
        def on_screen(widget):
            return QRect(widget.mapToGlobal(QPoint(0, 0)), widget.size())
        return chooser.clear_spot(size, self.screen().availableGeometry(), self.frameGeometry(),
                                  on_screen(self.bar), on_screen(self.stop))

    def _show_below_bar(self, box):
        """The Mac puts it in the middle, which in a small window is over Stop."""
        box.show()
        box.move(self._clear_spot(box.frameGeometry().size()))

    def _place_chooser(self, dialog, tries=60):
        """The file chooser opens a moment later, and only then can it be moved."""
        def where(width, height):
            spot = self._clear_spot(QSize(width, height))
            return spot.x(), spot.y()
        if QGuiApplication.platformName() != "cocoa":       # Qt's own chooser does as it is told
            dialog.move(self._clear_spot(dialog.frameGeometry().size()))
        elif not chooser.move_native(where, QGuiApplication.primaryScreen().geometry().height()) and tries:
            QTimer.singleShot(20, dialog, lambda: self._place_chooser(dialog, tries - 1))

    def _make_question(self):
        box = QMessageBox(self)
        box.setWindowModality(Qt.WindowModality.NonModal)   # keeps Stop within reach
        box.setIcon(QMessageBox.Icon.Critical)
        box.setWindowTitle("Heaters may still be on")
        box.setText("The app could not turn the heaters off.")
        self.keep_open = box.addButton("Keep the app open", QMessageBox.ButtonRole.RejectRole)
        self.close_anyway = box.addButton("I have switched the printer off: close",
                                          QMessageBox.ButtonRole.DestructiveRole)
        box.setDefaultButton(self.keep_open)
        box.setEscapeButton(self.keep_open)
        box.buttonClicked.connect(self._answered)
        return box

    def _answered(self, button):
        if button is self.close_anyway:
            self._close_now()
        else:
            self._closing = False
            self.danger.tell("")                # it said that the app was closing
            self.worker.stay_open()

    def _close_now(self):
        self.safe_to_close = True
        if self._question is not None:
            self._question.hide()
        self.close()

    # ---- heat that may still be on ----------------------------------------
    def _tell(self, news):
        if self.danger.isVisible():
            self.danger.tell(news)
        else:
            self.notice.say(news)

    def _show_danger(self):
        """Only this page and the top bar, until the heat is known to be off."""
        first = "" if self._still_on == CLOSING else print_words.what_happened(self._still_on)
        if self.danger.isVisible():
            self.danger.say(first)
            return
        self._stay()                            # the questions, which mean nothing now
        if self._print_question is not None:
            self._print_question.hide()
        for chooser_box in self.findChildren(QFileDialog):
            chooser_box.reject()
        self.notice.hide()
        self.halted.hide()
        self.danger.setMinimumSize(self.below.minimumSizeHint())    # the window keeps its size
        self.bar.setFocus()
        self.below.hide()                       # first, or the window grows to hold both
        self.danger.say(first)
        self.danger.heading.setFocus()          # so that Space and Return press nothing

    def _danger_over(self):
        """The same place as before, with everything in it."""
        if self.below.isHidden():
            if self.danger.was_stuck and self.printing.tells_stop:
                self.printing.watch_the_heat(WATCH_IT)      # else the strip or the notice says it
            self.bar.setFocus()                 # not a button, as above
            self.danger.hide()
            self.below.show()
            self._show_halted()

    def _connect_again(self):
        why_not = self.connection.connect_again()
        if why_not:
            self.danger.tell(why_not)

    # ---- stops, whoever caused them --------------------------------------
    def _stopping(self, reason):
        if not (self._closing or self.danger.isVisible()):
            self._tell(f"{reason} Turning the heaters off. This can take 15 seconds or more.")

    def _stopped(self, result):
        if self._closing:
            # _printer_closed has the last word, unless closing had already given up.
            if result.heaters_off and not self.worker.close_in_progress():
                self._printer_closed("")
            return
        self.notice.hide()
        if not result.heaters_off:
            self._halt("")
            self._still_on = self._still_on or result.reason
            self._show_danger()
            return
        why, short = result.message, result.reason
        if self._still_on:
            why = short = self._off_at_last()
        self._danger_over()
        if self.worker.link.state != L.DISCONNECTED:
            self._halt(why, short)
            return
        self._halt("")
        if not (self.printing.running or self.printing.tells_stop):     # else that page says it
            self._tell(f"{why} The printer is not connected.")

    def _off_at_last(self):
        """Not the reason of the last try, which was only that the heat was still on."""
        if self.danger.was_stuck:
            self._still_on = ""
            return WATCH_IT
        first, self._still_on = print_words.what_happened(self._still_on), ""
        if first == CLOSING:
            return OFF_NOW
        return f"{OFF_NOW} What happened: {first[:1].lower()}{first[1:]}"

    def _restarted(self, why):
        if not (self.printing.running or self.printing.same_restart() or self.printing.lost_by_restart):
            self.printing.carried_on()          # news since that print
        self._halt(why)

    def _halt(self, why, short=""):
        self._halted_by, self._halted_short = why, short or why
        self._show_halted()

    def _show_halted(self):
        """Said once: on the Print page if a print ended by it, else in the strip."""
        by_print = self.printing.running or self.printing.tells_stop
        on_page = bool(self._halted_by and self.printing.tells_stop and not self.printing.running
                       and self.place == places.PRINT)
        self.printing.hold(on_page)
        # The Stop test asked for this one, and carries on by itself.
        if not self._halted_by or on_page or self.danger.isVisible() or self.setup.own_stop:
            self.halted.hide()
        else:
            twice = self.place == places.PRINT and self.printing.says_heat_is_off
            why = self._halted_short if twice else self._halted_by
            went = self.printing.how_it_went or (
                "The print was stopped" if why.startswith(BY_YOU) else "The print has failed")
            self.halted.say(SEE_THE_PRINT_PAGE.format(went) if by_print else f"{why} {UNTIL_CARRY_ON}")

    def _carry_on(self):
        if self.worker.carry_on():
            self.printing.carried_on()
            self._halt("")

    def _state_changed(self, state):
        if state == L.DISCONNECTED and self._halted_by:
            on_page = self.printing.tells_stop and self.place == places.PRINT
            self._halt("")                      # there is nothing to carry on with
            if not on_page:                     # which says it too
                self._tell(NOT_ANY_MORE)
        if state == L.READY and not self.worker.link.gate.stopped:
            self.printing.carried_on()          # connecting again did the same
            self._still_on = ""
        # Connecting again restarts the printer, which settles an old warning.
        if state == L.READY and not (self.worker.supervisor.danger
                                     or self.worker.close_in_progress()):
            watch = self.danger.isVisible() and self.danger.was_stuck
            self._danger_over()
            if watch and not self.worker.link.gate.stopped:
                self.notice.say(WATCH_IT)       # the person has connected: nothing to carry on
            if self.notice.label.text() in (NOT_ANY_MORE, NO_ANSWER):
                self.notice.hide()              # no longer so, and nothing is left to do
