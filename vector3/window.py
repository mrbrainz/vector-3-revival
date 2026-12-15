"""The main window: stacks the panels and looks after closing safely.

To add an area, write a widget in panels/ and add it to the list in __init__.
"""
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QMainWindow, QMessageBox,
                               QPushButton, QScrollArea, QVBoxLayout, QWidget)

from .fake_printer import FakePort
from .panels.connection import ConnectionPanel
from .panels.material import MaterialPanel
from .panels.temperatures import TemperaturesPanel

SWITCH_OFF = "Switch the printer off at its power switch now."


class Banner(QFrame):
    """A coloured strip of text, hidden while there is nothing to say."""

    def __init__(self, colour, button_text=None):
        super().__init__()
        self.setStyleSheet(f"Banner {{ background: {colour}; border-radius: 6px; }}"
                           "Banner QLabel { color: white; font-weight: bold; }")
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
    def __init__(self, worker, make_port=FakePort, close_wait=20.0):
        super().__init__()
        self.setWindowTitle("Vector 3")
        self.worker = worker
        self.safe_to_close = False      # heaters confirmed off, or the owner chose to
        self._closing = False
        self._question = None

        self.danger = Banner("#b3261e")
        self.halted = Banner("#9a5b00", "Carry on")
        self.halted.button.clicked.connect(self._carry_on)
        self.notice = Banner("#4a5568", "OK")
        self.notice.button.clicked.connect(self.notice.hide)
        self.connection = ConnectionPanel(worker, make_port)
        self.temperatures = TemperaturesPanel(worker)
        self.material = MaterialPanel(worker)
        self.panels = [self.connection, self.temperatures, self.material]

        column = QVBoxLayout()
        for panel in self.panels:
            column.addWidget(panel)
        column.addStretch(1)
        inside = QWidget()
        inside.setLayout(column)
        scroll = QScrollArea(widgetResizable=True, frameShape=QFrame.Shape.NoFrame)
        scroll.setWidget(inside)
        emergency = QLabel("In an emergency, use the printer's own power switch. "
                           "Nothing in this app can replace it.")
        emergency.setWordWrap(True)
        whole = QWidget()
        layout = QVBoxLayout(whole)
        layout.addWidget(self.danger)
        layout.addWidget(self.halted)
        layout.addWidget(self.notice)
        layout.addWidget(scroll, 1)
        layout.addWidget(emergency)
        self.setCentralWidget(whole)
        self.resize(620, 560)

        self._patience = QTimer(self, singleShot=True, interval=int(close_wait * 1000))
        self._patience.timeout.connect(self._closing_is_slow)
        worker.problem.connect(self.notice.say)
        worker.stopping.connect(self._stopping)
        worker.stopped.connect(self._stopped)
        worker.restarted.connect(self._halt)
        worker.closed.connect(self._printer_closed)

    # ---- closing ---------------------------------------------------------
    def closeEvent(self, event):
        if self.safe_to_close:
            event.accept()
            return
        event.ignore()
        if self._closing:
            return
        self._closing = True
        self.halted.hide()
        self.notice.say("Turning the heaters off before closing. This can take half a minute.")
        self._patience.start()
        self.worker.close_printer()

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
        self._question.open()

    def _make_question(self):
        box = QMessageBox(self)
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
            self.notice.say(f"{reason} Turning the heaters off...")

    def _stopped(self, result):
        if self._closing:
            return                      # _printer_closed has the last word
        self.notice.hide()
        if result.heaters_off:
            self.danger.hide()
            self._halt(result.message)
        else:
            self.halted.hide()
            self.danger.say(result.message)

    def _halt(self, why):
        self.halted.say(f"{why} Nothing more happens until you press Carry on.")

    def _carry_on(self):
        if self.worker.carry_on():
            self.halted.hide()
