"""Choosing the plastic, which sets how hot the printer may get."""
from PySide6.QtWidgets import QButtonGroup, QGroupBox, QLabel, QRadioButton, QVBoxLayout

from .. import places


class MaterialPanel(QGroupBox):
    def __init__(self, worker):
        super().__init__("Material")
        self._worker = worker
        self._group = QButtonGroup(self)
        self.buttons = {}
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Which plastic is in the printer? This sets how hot it may get."))
        for material in worker.limits.materials.values():
            text = f"{material.name}: nozzle up to {material.nozzle:g} °C, bed up to {material.bed:g} °C"
            if not material.unlocked:
                text = f"{material.name}: locked, as this app has not been tested that hot"
            button = QRadioButton(text)
            button.clicked.connect(lambda _=False, name=material.name: worker.choose_material(name))
            self._group.addButton(button)
            self.buttons[material.name] = button
            layout.addWidget(button)
        self.reason = QLabel(wordWrap=True)
        layout.addWidget(self.reason)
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
        reason = self._worker.in_the_way()
        self.reason.setText(places.not_said_yet(reason))
        self.reason.setVisible(bool(self.reason.text()))
        for name, button in self.buttons.items():
            button.setEnabled(not self._doing and not reason
                              and self._worker.limits.materials[name].unlocked)


PANEL, ORDER, PLACE = MaterialPanel, 20, places.FILAMENT
