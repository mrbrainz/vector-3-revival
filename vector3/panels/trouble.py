"""The page that takes the place of everything but the top bar while heat may still be on.

It is not a panel in the list. The window decides when it comes and goes: this only says it.
There is no button to say that the printer is off, as the app cannot check that.
"""
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QFrame, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget

from .. import style
from ..safety import POWER_SWITCH

SWITCH_OFF = "Switch the printer off now"
HOW = "Use its own power switch. The heat may still be on."
HOW_STUCK = "Use its own power switch. The app cannot turn this heat off."
AS_HOT = "Treat the nozzle and the bed as hot."
TRYING = "The app keeps trying to turn the heat off."
BY_ITSELF = "When it has cooled, switch it on again. The app then connects by itself."
STUCK = "it kept getting hotter with the heat set to off."
LEAVE_IT_OFF = ("Leave it off until it has cooled. If this page is still here 10 seconds after you "
                "switched it off, pull the USB cable out.")
STAY_BESIDE_IT = ("When it has cooled, plug the USB cable in, switch the printer on and stay beside it. The "
                  "app then connects by itself.")
STAY_AND_CONNECT = ("When it has cooled, plug the USB cable in, switch the printer on, stay beside it and "
                    "connect again.")
BROKEN = ("If it gets hot by itself again, switch it off and do not use it: a part in the printer is "
          "broken.")
WATCH_IT = ("The heat is off now. Watch the temperatures for a few minutes. If they rise by themselves, "
            "switch the printer off and do not use it.")
CONNECT = "When it has cooled, switch it on and connect again."
NOT_CONNECTED = "Could not connect. Check that the USB cable is plugged in and the printer is switched on."
CONNECTING = "Connecting. This can take half a minute."


def label(words="", role=""):
    made = style.role(QLabel(words), role)
    made.setWordWrap(True)
    made.setTextFormat(Qt.TextFormat.PlainText)
    return made


class DangerPage(QFrame):
    connect_wanted = Signal()

    def __init__(self, worker):
        super().__init__()
        self._worker = worker
        self.heading = label(SWITCH_OFF, "alarm")
        self.how, self.as_hot = label(HOW, "strong"), label(AS_HOT, "strong")
        self.happened, self.news = label(), label("", "strong")
        self.trying, self.after, self.broken = label(TRYING), label(), label(BROKEN)
        self.was_stuck = False          # in this danger, a heater stayed on by itself
        self.again = QPushButton("Connect and check again")
        self.again.setAutoDefault(False)
        self.again.clicked.connect(self._again)
        inside = QWidget(objectName="inside")
        rest = QVBoxLayout(inside)
        rest.setContentsMargins(0, 0, 0, 0)
        for each in (self.happened, self.trying, self.news, self.after, self.broken):
            rest.addWidget(each)
        rest.addWidget(self.again, 0, Qt.AlignmentFlag.AlignLeft)
        rest.addStretch(1)
        self._scroll = QScrollArea(widgetResizable=True, frameShape=QFrame.Shape.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll.setWidget(inside)
        self._scroll.viewport().setAutoFillBackground(False)
        inside.setAutoFillBackground(False)
        whole = QVBoxLayout(self)
        whole.setContentsMargins(18, 14, 18, 14)
        for each in (self.heading, self.how, self.as_hot):      # never scrolled away
            whole.addWidget(each)
        whole.addWidget(self._scroll, 1)
        self._clock = QTimer(self, interval=300)    # the app's tries begin and end without news
        self._clock.timeout.connect(self._refresh)
        self.hide()

    def say(self, happened):
        """`happened`: the first thing that went wrong, or "" if that is not known."""
        self._why = happened
        if self.isHidden():
            self.tell("")
            self.was_stuck = False
        self._refresh()
        self.show()
        self._clock.start()

    def tell(self, news):
        """What would be in the strip at the top otherwise, such as why connecting failed."""
        if "Could not confirm the heaters are off" in news:
            news = ""                       # which is what the whole page says
        if news.startswith("Could not open"):
            news = NOT_CONNECTED            # that one names a file, which helps nobody here
        for said in (POWER_SWITCH, "The heaters may still be on."):
            news = news.replace(said, "")
        news = " ".join(news.split())
        self.news.setText(news)
        self.news.setVisible(bool(news))

    def hideEvent(self, event):
        super().hideEvent(event)
        if not event.spontaneous():
            self._clock.stop()

    def _again(self):
        self.heading.setFocus()             # the button is about to go grey
        self.again.setEnabled(False)
        self.tell(CONNECTING)
        self.connect_wanted.emit()

    def _refresh(self):
        """Either the app itself keeps trying, or the person has to connect, or it is a heater
        that stays on, which only the power switch can end."""
        trying, stuck = self._worker.retrying, self._worker.heater_stuck
        self.was_stuck = self.was_stuck or stuck
        why = STUCK if self.was_stuck else self._why
        self.happened.setText(f"What happened: {why}" if why else "")
        self.happened.setVisible(bool(why))
        self.how.setText(HOW_STUCK if stuck else HOW)
        if self.again.hasFocus() and (trying or self._worker.doing):
            self.heading.setFocus()         # else Qt gives the keyboard to another button
        self.trying.setVisible(trying and not self.was_stuck)
        self.after.setText(
            LEAVE_IT_OFF if stuck else
            (STAY_BESIDE_IT if trying else STAY_AND_CONNECT) if self.was_stuck else
            BY_ITSELF if trying else CONNECT)
        self.broken.setVisible(self.was_stuck and not stuck)
        self.again.setVisible(not trying)
        self.again.setEnabled(not self._worker.doing and not self._worker.close_in_progress())
