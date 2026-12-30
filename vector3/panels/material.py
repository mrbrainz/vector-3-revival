"""Choosing the plastic, which sets how hot the printer may get. The Filament page takes this in."""
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QButtonGroup, QLabel, QPushButton, QRadioButton, QScrollArea,
                               QVBoxLayout, QWidget)

from .. import places, plastics, style

# Going from the hotter plastic back to the cooler one can block the nozzle, so that is asked first.
FROM, TO = "ABS", "PLA"
NOT_SURE = "If you are not sure, look at the label on the spool."
WAS_LAST = {
    FROM: f"{FROM} was in the printer last. Choose {FROM} first, even if you want to load {TO}.",
    TO: f"{TO} was in the printer last.",
}
IS_IT_OUT = (f"The heat for {TO} does not melt {FROM}, so what is left would block the nozzle. If it is not "
             f"out yet, {{stay}}: unload the {FROM}, load the {TO}, and push it through until it runs "
             "clean. If the app stops at 100 mm and it is not clean yet, load once more.")
IS_IT_OUT_HEADING = f"Is the {FROM} out of the nozzle?"
# Nobody knows what was in it: a new printer, or the file is damaged or could not be saved.
MAYBE_HEADING = f"Could there be {FROM} in the nozzle?"
MAYBE = (f"The app does not know yet which plastic was last in this printer. The heat for {TO} does not melt "
         f"{FROM}, so {FROM} that is left in the nozzle would block it. If only {TO} has been used in this "
         "printer, the answer is no.")
NOW_CLEAN = (f"Load your {TO} with {FROM} chosen, and push it through until it runs clean. "
             f"Then choose {TO}.")


NO_PRINTER = None, True         # none chosen and none connected: nothing can heat, and connecting asks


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
        # Only one shows. With ABS last, the spool beside the printer is often already the PLA, so
        # what the label says comes after that.
        self.abs_was_last = style.role(QLabel(WAS_LAST[FROM], wordWrap=True), "strong")
        self.was_it_last = QLabel(WAS_LAST[TO], wordWrap=True)
        for label in (self.abs_was_last, QLabel(NOT_SURE, wordWrap=True), self.was_it_last):
            layout.addWidget(label)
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
        self.asking = style.role(QLabel(IS_IT_OUT_HEADING, wordWrap=True), "subheading")
        layout.addWidget(self.asking)
        self.is_it_out = QLabel(wordWrap=True)
        layout.addWidget(self.is_it_out)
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
        worker.state_changed.connect(self._refresh)     # another printer, another plastic
        self._doing = ""
        self._asked_of = None       # which nozzle the question is about
        self._not_sure = None       # the nozzle that may have ABS in it, as the person said
        self._show("")

    def _choose(self, name):
        chosen, nozzle = self._material, self._worker.which_nozzle
        last = self._worker.last_plastic
        if name == TO and FROM in (chosen, last):
            stay = f"stay on {FROM}" if chosen == FROM else f"choose {FROM}"
            self._put(chosen, IS_IT_OUT_HEADING, IS_IT_OUT.format(stay=stay), f"No: {stay}", f"Yes: choose {TO}")
        elif name == TO != last and self._unlocked(FROM) and nozzle != NO_PRINTER:
            self._put(chosen, MAYBE_HEADING, MAYBE, f"Yes, or not sure: choose {FROM}", f"No: choose {TO}")
        else:
            self._worker.choose_material(name, nozzle)

    def _put(self, chosen, heading, words, stay, clean):
        """The question. The first button always means ABS, and the second one PLA."""
        self._show(chosen)              # nothing has changed yet
        self._asked_of = self._worker.which_nozzle
        for widget, text in ((self.asking, heading), (self.is_it_out, words), (self.stay, stay),
                             (self.clean, clean)):
            widget.setText(text)
        self._ask(True)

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
        if self._worker.which_nozzle != self._asked_of:
            return                          # another printer: its own question comes
        if self.asking.text() == MAYBE_HEADING:
            self._not_sure = self._asked_of
        if self._material != FROM and self._unlocked(FROM):
            self._worker.choose_material(FROM, self._asked_of)

    def _clean(self):
        self._ask(False)
        if self._worker.which_nozzle != self._asked_of:
            return
        self._worker.came_clean(TO)
        self._worker.choose_material(TO, self._asked_of)

    def hideEvent(self, event):
        """Gone to another card or place without an answer: the plastic stays what it was."""
        super().hideEvent(event)
        if not event.spontaneous() and not self.question.isHidden():     # not when only minimised
            self._ask(False)

    def _show(self, name):
        """Show what the safety gate is really using, even if it said no."""
        if name != self._chosen and not self.question.isHidden():
            self._ask(False)
        if name != FROM and self._chosen == FROM:
            self._not_sure = None
        self._chosen = name
        self._group.setExclusive(False)
        for each, button in self.buttons.items():
            button.setChecked(each == name)
        self._group.setExclusive(True)
        for about, label in self.notes.items():
            label.setText(about(name))
            label.setVisible(bool(label.text()))
        self._refresh()

    @property
    def to_do(self):
        """For somebody who was not sure: what to do now, until filament has gone in. The Filament page
        says it above its buttons, as this may be out of sight in a small window."""
        not_sure = self._not_sure is not None and self._not_sure == self._worker.which_nozzle
        return NOW_CLEAN if not_sure and self._chosen == FROM != self._worker.last_plastic else ""

    @property
    def standing(self):
        """One short line for the list of places: what the safety gate is really using."""
        return self._material or "Not chosen"

    @property
    def _material(self):
        material = self._worker.link.gate.material
        return material.name if material else ""

    def _unlocked(self, name):
        material = self._worker.limits.materials.get(name)
        return bool(material and material.unlocked)

    def _show_busy(self, doing):
        self._doing = doing
        self._refresh()

    def _refresh(self, *_):
        nozzle = self._worker.which_nozzle
        if not self.question.isHidden() and nozzle != self._asked_of:
            self._ask(False)            # it was about another printer, or it is no longer connected
        free = not self._doing and not self._worker.in_the_way()
        if not free and self.isAncestorOf(self.window().focusWidget()):
            (self.heading if self.question.isHidden() else self.asking).setFocus()
            # Else Qt gives the keyboard to STOP, and Space would press it
        for name, button in self.buttons.items():
            button.setEnabled(free and self._unlocked(name))
        for button in (self.stay, self.clean):
            button.setEnabled(free)
        matters = not self._chosen and self._unlocked(FROM)
        last = self._worker.last_plastic if matters else ""
        self.abs_was_last.setVisible(matters and last == FROM)
        self.was_it_last.setVisible(matters and last == TO)     # not known: PLA asks


PANEL, ORDER, PLACE = MaterialPanel, 20, places.FILAMENT
