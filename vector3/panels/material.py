"""Choosing the plastic, which sets how hot the printer may get."""
from PySide6.QtWidgets import QButtonGroup, QGroupBox, QLabel, QRadioButton, QVBoxLayout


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
                text = f"{material.name}: locked until the printer has been tested that hot"
            button = QRadioButton(text)
            button.setEnabled(material.unlocked)
            button.clicked.connect(lambda _=False, name=material.name: worker.choose_material(name))
            self._group.addButton(button)
            self.buttons[material.name] = button
            layout.addWidget(button)
        worker.material_changed.connect(self._show)
        worker.busy_changed.connect(self._show_busy)

    def _show(self, name):
        """Show what the safety gate is really using, even if it said no."""
        self._group.setExclusive(False)
        for each, button in self.buttons.items():
            button.setChecked(each == name)
        self._group.setExclusive(True)

    def _show_busy(self, doing):
        for name, button in self.buttons.items():
            button.setEnabled(not doing and self._worker.limits.materials[name].unlocked)


PANEL, ORDER = MaterialPanel, 20
