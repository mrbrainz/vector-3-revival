"""How the app behaves: things that are chosen once and seldom changed. See preferences.py.

No heat limit, bed height or Stop test is here, not even to read.
"""
from PySide6.QtWidgets import QCheckBox, QGroupBox, QVBoxLayout

from .. import chosen, places, preferences
from .connection import label

AT_START = "Automatically connect to the printer on startup if detected"
WHAT_IT_DOES = ("This is for the printer you chose before, from the next time you open the app. Connecting "
                "restarts it, but nothing heats or moves. If it is not plugged in or not switched on, the "
                "app opens as usual.")
NO_PRINTER = "You have not chosen a printer yet. You do that once, under Printer."
NOT_SAVED = "This setting could not be saved, so nothing has changed."


class SettingsPanel(QGroupBox):
    def __init__(self, worker):
        super().__init__("Connecting")
        self.at_start = QCheckBox(AT_START)
        self.at_start.clicked.connect(self._keep)
        words = label()
        words.setText(WHAT_IT_DOES)
        self.no_printer = label()
        self.no_printer.setText(NO_PRINTER)
        self.not_saved = label("strong")
        self.not_saved.setText(NOT_SAVED)
        column = QVBoxLayout(self)
        for each in (self.at_start, words, self.no_printer, self.not_saved):
            column.addWidget(each)
        self._refresh()

    def showEvent(self, event):
        super().showEvent(event)
        if not event.spontaneous():
            self._refresh()

    def _refresh(self, failed=False):
        """What the box shows is what is in the file."""
        self.at_start.setChecked(preferences.connect_at_start())
        self.no_printer.setVisible(chosen.remembered() is None)
        self.not_saved.setVisible(failed)

    def _keep(self, on):
        """At once. It counts from the next time that the app opens."""
        try:
            preferences.set_connect_at_start(on)
        except OSError:
            self._refresh(failed=True)
        else:
            self._refresh()


PANEL, ORDER, PLACE = SettingsPanel, 85, places.SETTINGS
