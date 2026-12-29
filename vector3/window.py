"""The main window: a list of places, one at a time, and looking after closing safely.

Stop, the temperatures and the messages are outside the places, so they always show. The
panels are found by themselves: see panels/__init__.py to add one.
"""
from PySide6.QtCore import QPoint, Qt, QTimer, Signal
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QMainWindow, QMessageBox,
                               QPushButton, QScrollArea, QVBoxLayout, QWidget)

from . import link as L
from . import bed_height, places, ports, style
from .fake_printer import FakePort
from .panels import find_panels
from .panels.connection import ConnectionPanel
from .panels.temperatures import Temperatures

EMERGENCY = "Stop can take 15 seconds or more. Emergency: use the printer's power switch."
PRACTICE = "PRACTICE on the pretend printer. Nothing real heats or moves."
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
        self._question = None           # about heaters that may still be on
        self._print_question = None     # about ending a print

        self.danger = Banner("danger")
        self.halted = Banner("halted", "Carry on")
        self.halted.button.clicked.connect(self._carry_on)
        self.notice = Banner("notice", "OK")
        self.notice.button.clicked.connect(self.notice.hide)
        self.connection = ConnectionPanel(worker, make_port, look)
        self.temperatures = Temperatures(worker)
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
        self.leaving = LeaveQuestion()
        self.leaving.stay.clicked.connect(self._stay)
        self.leaving.leave.clicked.connect(self._leave)
        right = QVBoxLayout()
        right.addWidget(self.leaving)
        right.addWidget(scroll, 1)
        middle = QHBoxLayout()
        middle.addWidget(self.places)
        middle.addLayout(right, 1)
        whole = style.Bench()
        layout = QVBoxLayout(whole)
        layout.addWidget(self._make_bar())
        layout.addWidget(self.danger)
        layout.addWidget(self.halted)
        layout.addWidget(self.notice)
        layout.addLayout(middle, 1)
        self.setCentralWidget(whole)
        self.resize(760, 780)
        style.apply(self)
        self._settle_setup()
        self._show_place(places.PRINT if self.setup.finished else places.SET_UP)
        # Never so narrow that the right-hand side is cut off, in any place. Places that
        # have not been shown yet do not know their fonts until they are polished.
        for each in inside.findChildren(QWidget):
            each.ensurePolished()
        widest = max(page.minimumSizeHint().width() for page in self.pages.values())
        margins = column.contentsMargins()
        scroll.setMinimumWidth(widest + margins.left() + margins.right() + 12)

        self._patience = QTimer(self, singleShot=True, interval=int(close_wait * 1000))
        self._patience.timeout.connect(self._closing_is_slow)
        worker.problem.connect(self.notice.say)
        worker.state_changed.connect(self._state_changed)
        worker.stopping.connect(self._stopping)
        worker.stopped.connect(self._stopped)
        worker.restarted.connect(self._halt)
        worker.closed.connect(self._printer_closed)
        self.printing.print_ended.connect(self._print_ended)
        self.printing.guide_wanted.connect(self.show_guide)
        self.setup.guide_wanted.connect(self.show_guide)
        self.setup.carry_on_wanted.connect(self._carry_on)
        self.setup.go_to.connect(lambda name: self.show_panel(getattr(self, name)))
        self.setup.progressed.connect(self._setup_progressed)
        self.paper_test.levelled.connect(self.setup.levelled)
        self.filament.loaded.connect(self.setup.filament_loaded)
        self.filament.job_changed.connect(self._filament_changed)
        # Shortly after the news, once every panel has heard it too.
        self._status_soon = QTimer(self, singleShot=True, interval=30)
        self._status_soon.timeout.connect(self._show_statuses)
        for news in (worker.reading, worker.state_changed, worker.busy_changed, worker.claimed,
                     worker.material_changed, worker.stopping, worker.stopped, worker.restarted,
                     worker.closed, self.setup.progressed):
            news.connect(self._statuses_changed)
        self._show_statuses()
        for news in (worker.state_changed, worker.stopping, worker.stopped, worker.closed):
            news.connect(self._show_practice)

    def _setup_progressed(self):
        self._settle_setup()
        self._show_practice()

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
        if name == places.HELP:
            self.guide.open()
        self.open_place(name)

    def open_place(self, name, panel=None):
        """The one way to another place, as leaving a hot filament job ends it."""
        self._wanted = None
        if name != self.place and self.filament.hot and self.place_of(self.filament) == self.place:
            self._wanted = name, panel
        elif name != self.place:
            self._show_place(name)
        self.leaving.setVisible(self._wanted is not None)
        self.places.mark(self.place)
        if panel is not None and self._wanted is None:
            self._scroll_to(panel)

    def _show_place(self, name):
        if self.place:
            self.pages[self.place].hide()       # the filament panel turns its heat off here
        self.place = ""
        self._settle_setup()
        # The one place that can go away: its panel has just moved.
        self.place = name if name != places.SET_UP else self.place_of(self.setup)
        self.pages[self.place].show()
        self.places.mark(self.place)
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
            self.places.buttons[name].setVisible(page.layout().count() > 0)

    def _statuses_changed(self, *_):
        if not self._status_soon.isActive():
            self._status_soon.start()

    def _show_statuses(self):
        """How each place stands. Only what the app knows. Help has nothing to say."""
        for name, status in ((places.SET_UP, self.setup.standing), (places.PRINT, self.printing.standing),
                             (places.FILAMENT, self.material.standing),
                             (places.BED, "Measured" if bed_height.is_measured() else "Not measured"),
                             (places.PRINTER, self.connection.standing)):
            self.places.buttons[name].say(status)

    def _stay(self):
        self._wanted = None
        self.leaving.hide()

    def _leave(self):
        if self._wanted is not None:
            (name, panel), self._wanted = self._wanted, None
            self.leaving.hide()
            self._show_place(name)
            if panel is not None:
                self._scroll_to(panel)

    def _filament_changed(self):
        """The job may end by itself, or by Stop, while the question is there."""
        if self._wanted is not None and not self.filament.hot:
            self._stay()

    def show_guide(self):
        """Always allowed. Stop and the messages are outside the part that scrolls."""
        self.guide.open()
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
        self.halted.hide()
        self.notice.say("Turning the heaters off before closing. This can take half a minute.")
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
            self.notice.say("The print has ended, so the app stayed open. You can close it now.")

    def _printer_closed(self, warning):
        """Also arrives late, after the owner chose to keep the window open."""
        self._patience.stop()
        if warning:
            self._heat_not_off(warning)
            return
        self.danger.hide()
        if self._closing:
            self._close_now()
        else:
            self.notice.say("The heaters are now off, and the printer is disconnected.")

    def _closing_is_slow(self):
        self._heat_not_off(f"The printer has not confirmed it yet. {SWITCH_OFF}")

    def _heat_not_off(self, warning):
        self.notice.hide()
        self.danger.say(f"The heaters may still be on. {SWITCH_OFF}")
        if not self._closing:
            return
        if self._question is None:
            self._question = self._make_question()
        self._question.setInformativeText(warning)
        self._show_below_bar(self._question)

    def _show_below_bar(self, box):
        """The Mac puts it in the middle, which in a small window is over Stop."""
        box.show()
        frame, bar = box.frameGeometry(), self.bar
        under = bar.mapToGlobal(QPoint(0, bar.height() + 8))
        screen = self.screen().availableGeometry()
        left = under.x() + (bar.width() - frame.width()) // 2
        if under.y() + frame.height() > screen.bottom():        # no room there: above the window
            under.setY(max(screen.top(), self.frameGeometry().top() - frame.height()))
        box.move(max(screen.left(), min(left, screen.right() - frame.width())), under.y())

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
            self.worker.stay_open()

    def _close_now(self):
        self.safe_to_close = True
        if self._question is not None:
            self._question.hide()
        self.close()

    # ---- stops, whoever caused them --------------------------------------
    def _stopping(self, reason):
        if not (self._closing or self.danger.isVisible()):
            self.notice.say(f"{reason} Turning the heaters off. This can take 15 seconds or more.")

    def _stopped(self, result):
        if self._closing:
            # _printer_closed has the last word, unless closing had already given up.
            if result.heaters_off and not self.worker.close_in_progress():
                self._printer_closed("")
            return
        self.notice.hide()
        if result.heaters_off:
            self.danger.hide()
            if self.worker.link.state == L.DISCONNECTED:
                self.halted.hide()
                self.notice.say(f"{result.message} The printer is not connected.")
            else:
                self._halt(result.message)
        else:
            self.halted.hide()
            self.danger.say(result.message)

    def _halt(self, why):
        self.halted.say(f"{why} Nothing more happens until you press Carry on.")

    def _carry_on(self):
        if self.worker.carry_on():
            self.halted.hide()

    def _state_changed(self, state):
        if state == L.DISCONNECTED and self.halted.isVisible():
            self.halted.hide()                  # there is nothing to carry on with
            self.notice.say("The printer is not connected any more. Its heaters were off.")
        # Connecting again restarts the printer, which settles an old warning.
        if state == L.READY and not (self.worker.supervisor.danger
                                     or self.worker.close_in_progress()):
            self.danger.hide()
