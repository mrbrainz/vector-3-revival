"""Choosing the plastic, which sets how hot the printer may get. The Filament page takes this in."""
from PySide6.QtWidgets import QButtonGroup, QLabel, QRadioButton, QVBoxLayout, QWidget

from .. import places, style


class MaterialPanel(QWidget):
    def __init__(self, worker):
        super().__init__()
        self._worker = worker
        self._group = QButtonGroup(self)
        self.buttons = {}
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 6, 0, 6)
        self.heading = style.role(QLabel("Which plastic is in the printer?", wordWrap=True), "subheading")
        layout.addWidget(self.heading)
        layout.addWidget(QLabel("If you are not sure, look at the label on the spool.", wordWrap=True))
        for material in worker.limits.materials.values():
            text = f"{material.name}: nozzle up to {material.nozzle:g} °C, bed up to {material.bed:g} °C"
            if not material.unlocked:
                text = f"{material.name}: not available yet"
            button = QRadioButton(text)
            button.clicked.connect(lambda _=False, name=material.name: worker.choose_material(name))
            self._group.addButton(button)
            self.buttons[material.name] = button
            layout.addWidget(button)
            if not material.unlocked:       # limits.toml says so, and nothing else does
                layout.addWidget(QLabel("It needs a hotter nozzle, which has not been tested.",
                                        wordWrap=True, indent=24))
        worker.material_changed.connect(self._show)
        worker.busy_changed.connect(self._show_busy)
        worker.claimed.connect(self._refresh)
        self._doing = ""
        self._refresh()

    def _show(self, name):
        """Show what the safety gate is really using, even if it said no."""
        self._group.setExclusive(False)
        for each, button in self.buttons.items():
            button.setChecked(each == name)
        self._group.setExclusive(True)

    @property
    def standing(self):
        """One short line for the list of places: what the safety gate is really using."""
        material = self._worker.link.gate.material
        return material.name if material else "Not chosen"

    def _show_busy(self, doing):
        self._doing = doing
        self._refresh()

    def _refresh(self, *_):
        if (self._doing or self._worker.in_the_way()) and self.isAncestorOf(self.window().focusWidget()):
            self.heading.setFocus()     # else Qt gives the keyboard to STOP, and Space would press it
        for name, button in self.buttons.items():
            button.setEnabled(not self._doing and not self._worker.in_the_way()
                              and self._worker.limits.materials[name].unlocked)


PANEL, ORDER, PLACE = MaterialPanel, 20, places.FILAMENT
