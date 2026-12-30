"""Choosing the plastic, which sets how hot the printer may get. The Filament page takes this in."""
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QButtonGroup, QLabel, QPushButton, QRadioButton, QScrollArea,
                               QVBoxLayout, QWidget)

from .. import places, plastics, style

# Going from the hotter plastic back to the cooler one can block the nozzle, so that is asked first.
FROM, TO = "ABS", "PLA"
NOT_SURE = "If you are not sure, look at the label on the spool."
WAS_IT_LAST = f"If {FROM} was in the printer last, choose {FROM} first, even if you want to load {TO}."
IS_IT_OUT = (f"The heat for {TO} does not melt {FROM}, so what is left would block the nozzle. If it is not "
             f"out yet, stay on {FROM}: unload the {FROM}, load the {TO}, and push it through until it runs "
             "clean. If the app stops at 100 mm and it is not clean yet, load once more.")


class MaterialPanel(QWidget):
    def __init__(self, worker):
        super().__init__()
        self._worker = worker
        self._group = QButtonGroup(self)
        self.buttons = {}
        self._chosen = ""
        both = QVBoxLayout(self)
        both.setContentsMargins(0, 6, 0, 6)
        self.choice, self.question = QWidget(), QWidget()       # one or the other shows
        for box in (self.choice, self.question):
            QVBoxLayout(box).setContentsMargins(0, 0, 0, 0)
            both.addWidget(box)
        layout = self.choice.layout()
        self.heading = style.role(QLabel("Which plastic is in the printer?", wordWrap=True), "subheading")
        layout.addWidget(self.heading)
        layout.addWidget(QLabel(NOT_SURE, wordWrap=True))
        self.was_it_last = QLabel(WAS_IT_LAST, wordWrap=True)
        layout.addWidget(self.was_it_last)
        for material in worker.limits.materials.values():
            text = f"{material.name}: nozzle up to {material.nozzle:g} °C, bed up to {material.bed:g} °C"
            if not material.unlocked:
                text = f"{material.name}: not available yet"
            button = QRadioButton(text)
            button.clicked.connect(lambda _=False, name=material.name: self._choose(name))
            self._group.addButton(button)
            self.buttons[material.name] = button
            layout.addWidget(button)
            if not material.unlocked:       # limits.toml says so, and nothing else does
                layout.addWidget(QLabel("It needs a hotter nozzle, which has not been tested.",
                                        wordWrap=True, indent=24))
        self.notes = {}     # what to know about the chosen one
        for about in (plastics.fumes, plastics.bed):
            self.notes[about] = QLabel(wordWrap=True)
            layout.addWidget(self.notes[about])

        layout = self.question.layout()
        self.asking = style.role(QLabel(f"Is the {FROM} out of the nozzle?", wordWrap=True), "subheading")
        layout.addWidget(self.asking)
        layout.addWidget(QLabel(IS_IT_OUT, wordWrap=True))
        self.stay = QPushButton(f"No: stay on {FROM}")
        self.clean = QPushButton(f"Yes: choose {TO}")
        for button, pressed in ((self.stay, self._stay), (self.clean, self._clean)):
            button.setAutoDefault(False)
            button.clicked.connect(pressed)
            layout.addWidget(button, 0, Qt.AlignmentFlag.AlignLeft)
        self.question.hide()

        worker.material_changed.connect(self._show)
        worker.busy_changed.connect(self._show_busy)
        worker.claimed.connect(self._refresh)
        self._doing = ""
        self._show("")

    def _choose(self, name):
        chosen = self._worker.link.gate.material
        if chosen and (chosen.name, name) == (FROM, TO):
            self._show(FROM)            # nothing has changed yet
            self._ask(True)
        else:
            self._worker.choose_material(name)

    def _ask(self, asking):
        ours = self.isAncestorOf(self.window().focusWidget())
        self.choice.setVisible(not asking)
        self.question.setVisible(asking)
        if ours or asking:
            (self.asking if asking else self.heading).setFocus()    # on no answer, so Return does nothing

        if asking:
            self._scroll_into_view()
            QTimer.singleShot(0, self, self._scroll_into_view)      # the page may still be growing

    def _scroll_into_view(self):
        """Both answers in sight, also in a small window."""
        if not self.clean.isVisible():
            return                          # answered, or gone to another place
        area = self.parentWidget()
        while area is not None and not isinstance(area, QScrollArea):
            area = area.parentWidget()
        if area is not None:
            area.widget().layout().activate()
            area.ensureWidgetVisible(self.clean)

    def _stay(self):
        self._ask(False)

    def _clean(self):
        self._ask(False)
        self._worker.choose_material(TO)

    def hideEvent(self, event):
        """Gone to another card or place without an answer: the plastic stays what it was."""
        super().hideEvent(event)
        if not event.spontaneous() and not self.question.isHidden():     # not when only minimised
            self._ask(False)

    def _show(self, name):
        """Show what the safety gate is really using, even if it said no."""
        if name != self._chosen and not self.question.isHidden():
            self._ask(False)
        self._chosen = name
        self._group.setExclusive(False)
        for each, button in self.buttons.items():
            button.setChecked(each == name)
        self._group.setExclusive(True)
        self.was_it_last.setVisible(not name and self._unlocked(FROM))
        for about, label in self.notes.items():
            label.setText(about(name))
            label.setVisible(bool(label.text()))
        self._refresh()

    @property
    def standing(self):
        """One short line for the list of places: what the safety gate is really using."""
        material = self._worker.link.gate.material
        return material.name if material else "Not chosen"

    def _unlocked(self, name):
        material = self._worker.limits.materials.get(name)
        return bool(material and material.unlocked)

    def _show_busy(self, doing):
        self._doing = doing
        self._refresh()

    def _refresh(self, *_):
        free = not self._doing and not self._worker.in_the_way()
        if not free and self.isAncestorOf(self.window().focusWidget()):
            (self.heading if self.question.isHidden() else self.asking).setFocus()
            # Else Qt gives the keyboard to STOP, and Space would press it
        for name, button in self.buttons.items():
            button.setEnabled(free and self._unlocked(name))
        self.clean.setEnabled(free)


PANEL, ORDER, PLACE = MaterialPanel, 20, places.FILAMENT
