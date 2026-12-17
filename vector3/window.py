"""The main window: stacks the panels and looks after closing safely.

The panels are found by themselves: see panels/__init__.py to add one.
"""
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QMainWindow, QMessageBox,
                               QPushButton, QScrollArea, QVBoxLayout, QWidget)

from . import link as L
from . import ports, style
from .fake_printer import FakePort
from .panels import find_panels
from .panels.connection import ConnectionPanel
from .panels.guide import TITLE as GUIDE
from .panels.setup import TITLE as SETUP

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
        self.panels = [self.connection]
        for name, panel in find_panels():
            made = panel(worker)
            setattr(self, name, made)           # window.temperatures and so on
            self.panels.append(made)

        column = QVBoxLayout()
        header = style.Header()
        self.guide_button = QPushButton(GUIDE)
        self.guide_button.clicked.connect(self.show_guide)
        self.setup_button = QPushButton(SETUP)
        self.setup_button.clicked.connect(self.show_setup)
        for button in (self.setup_button, self.guide_button):
            header.layout().addWidget(button)
        column.addWidget(header)
        for panel in self.panels:
            column.addWidget(panel)
        column.addStretch(1)
        inside = QWidget(objectName="inside")
        inside.setLayout(column)
        self._scroll = scroll = QScrollArea(widgetResizable=True, frameShape=QFrame.Shape.NoFrame)
        scroll.setWidget(inside)
        scroll.viewport().setAutoFillBackground(False)      # the pegboard shows through
        inside.setAutoFillBackground(False)
        # Stop sits outside the scrolling part and is never disabled.
        self.stop = style.role(QPushButton("STOP"), "stop")
        self.stop.setFixedSize(150, 54)
        self.stop.clicked.connect(lambda: worker.stop_printer())
        emergency = QLabel("Stop turns the heaters and motors off. It can take 15 seconds or more. "
                           "In an emergency, use the printer's own power switch: nothing in this "
                           "app can replace it.")
        emergency.setWordWrap(True)
        footer = QHBoxLayout()
        footer.addWidget(self.stop)
        footer.addWidget(emergency, 1)
        whole = style.Bench()
        layout = QVBoxLayout(whole)
        layout.addWidget(self.danger)
        layout.addWidget(self.halted)
        layout.addWidget(self.notice)
        layout.addWidget(scroll, 1)
        layout.addLayout(footer)
        self.setCentralWidget(whole)
        self.resize(660, 780)
        style.apply(self)
        # Never so narrow that the right-hand side is cut off.
        scroll.setMinimumWidth(inside.minimumSizeHint().width() + 12)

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
        self.setup.go_to.connect(lambda name: self._scroll_to(getattr(self, name)))
        self.paper_test.levelled.connect(self.setup.levelled)
        self.filament.loaded.connect(self.setup.filament_loaded)

    def restyle(self, *_):
        """The Mac changed between light and dark mode."""
        style.restyle(self)

    def show_guide(self):
        """Always allowed. Stop and the messages are outside the part that scrolls."""
        self.guide.open()
        self._scroll_to(self.guide)

    def show_setup(self):
        self.setup.open()
        self._scroll_to(self.setup)

    def _scroll_to(self, panel):
        # Later, once there is room for it.
        QTimer.singleShot(0, lambda: self._scroll.verticalScrollBar().setValue(panel.y()))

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
        self._print_question.show()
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
        self._question.show()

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
