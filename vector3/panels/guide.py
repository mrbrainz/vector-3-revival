"""From model to print: the whole way in short, and what to do again after a change.

Only words, so it opens at any time: without a printer, or during a print. It is part of
the window, not a box of its own, so it never covers Stop or a message.
"""
from PySide6.QtCore import QProcess, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QGroupBox, QHBoxLayout, QLabel, QPushButton, QVBoxLayout,
                               QWidget)

from .. import bed_height, places, style

TITLE = "From model to print"
STEPS = (
    ("Before your first print",
     "Follow First-time setup. Set up is first in the list until it is done, then it is under Printer. "
     "It proves that STOP works on your printer; "
     "until then the app will not heat it. Then you tape and level the bed and do the paper test. That "
     "finds the bed height and "
     "puts it in the profile: the settings PrusaSlicer needs for this printer."),
    ("What STOP does",
     "STOP turns the heaters and motors off. It can take 15 seconds or more. In an emergency, use the "
     "printer's own power switch: nothing in this app can replace it."),
    ("1. Get a model",
     "Download or draw one. PrusaSlicer opens STL and 3MF files. Start with something small that "
     "has a flat bottom."),
    ("2. Import the profile into PrusaSlicer",
     "Choose File, Import, Import Config, and pick the file below. The quick way: press Copy its "
     "location, then in PrusaSlicer's file window press Command+Shift+G, paste, and press Return. "
     "The end of this guide says when to do it again."),
    ("3. Place the part",
     "Add your model and turn its flattest side down onto the bed. All of it must fit on the bed: "
     "{width:g} mm wide, {depth:g} mm deep, and no more than 120 mm high."),
    ("4. Slice and export",
     "Press Slice now, look at the layers, then press Export G-code. This makes the print file. "
     "Its name ends in .gcode."),
    ("5. Check it in this app",
     "Connect under Printer. Choose PLA under Filament, Material. Then open Print and choose your file. The "
     "app checks it and shows the bed height it will use. Read any warnings."),
    ("6. Load the filament",
     "If none is loaded, use Load filament, under Filament. It takes you through it."),
    ("7. Print, and watch the first layer",
     "Clear the bed, close the hood and press Print. Stay beside the printer. The first lines "
     "should be lightly squashed and stuck down. If they come loose, or the nozzle scrapes, press "
     "STOP. If it digs into the bed, use the printer's power switch."),
    ("8. Let it cool, then take it off",
     "The app turns the heaters off at the end. Keep the power on, and wait until the nozzle is "
     "under 50 °C and the bed under 30 °C. The app tells you when, under Print. Then lift "
     "the hood and ease the part off. Use a plastic scraper if it sticks. Say how it turned out, and "
     "write a note if you like: both are kept under Past prints."),
)
CHANGES = (
    ("New bed height, or the nozzle set higher or lower",
     "For prints sent from this app: nothing. It puts its current height in as it sends the file, "
     "and tells you if it could not. Other programs, such as Pronterface, use the height in the "
     "file: for those, import the profile, slice and export again."),
    ("The profile changed in any other way",
     "Import it, slice and export again. Files you made earlier keep the old settings."),
    ("You changed settings inside PrusaSlicer",
     "Slice and export again. Your changes stay in PrusaSlicer and do not come back to the "
     "app's profile. Save them there under a name of your own, as importing the profile again brings "
     "back its settings."),
    ("New tape, or the bed levelled",
     "Do the paper test again. Then it is the same as a new bed height."),
)
Z_OFFSET = (
    "Do not use Z offset in PrusaSlicer",
    "It can move the nozzle too low before the first line. Use the buttons Nozzle {step:g} mm higher "
    "and Nozzle {step:g} mm lower under Bed, Paper test instead, after the print, with the "
    "heaters off.")
MISSING = "The profile is not there yet. Do the paper test first."


def words(text, role=""):
    made = style.role(QLabel(text), role)
    made.setWordWrap(True)
    made.setTextFormat(Qt.TextFormat.PlainText)
    return made


def show_in_finder(path):
    """Points at the file in Finder. Never opens it."""
    QProcess.startDetached("/usr/bin/open", ["-R", str(path)])


class GuidePanel(QGroupBox):
    def __init__(self, worker):
        super().__init__(TITLE)
        limits = worker.limits
        self.about = words("How to get from a model to a finished print, and what to do again "
                           "after a change.")
        self.toggle = QPushButton()
        self.toggle.clicked.connect(lambda: self.open(not self.is_open))
        top = QHBoxLayout()
        top.addWidget(self.about, 1)
        top.addWidget(self.toggle, 0, Qt.AlignmentFlag.AlignTop)

        self.place = words("")
        self.copy = QPushButton("Copy its location")
        self.copy.clicked.connect(self._copy)
        self.find = QPushButton("Show it in Finder")
        self.find.clicked.connect(lambda: show_in_finder(bed_height.PROFILE))
        buttons = QHBoxLayout()
        buttons.addWidget(self.copy)
        buttons.addWidget(self.find)
        buttons.addStretch(1)

        self.inside = QWidget()
        column = QVBoxLayout(self.inside)
        column.setContentsMargins(0, 0, 0, 0)

        def add(heading, text):
            column.addSpacing(6)
            column.addWidget(words(heading, "strong"))
            column.addWidget(words(text.format(width=limits.x_max, depth=limits.y_max,
                                               step=bed_height.STEP)))
        for heading, text in STEPS:
            add(heading, text)
            if "Import Config" in text:
                column.addWidget(self.place)
                column.addLayout(buttons)
        column.addSpacing(12)
        column.addWidget(words("What to do again after a change", "subheading"))
        for heading, text in (*CHANGES, Z_OFFSET):
            add(heading, text)

        whole = QVBoxLayout(self)
        whole.addLayout(top)
        whole.addWidget(self.inside)
        worker.busy_changed.connect(self._refresh)      # a paper test may have made the profile
        self.open(False)

    @property
    def is_open(self):
        return not self.inside.isHidden()

    def open(self, wanted=True):
        self._refresh()
        self.inside.setVisible(wanted)
        self.toggle.setText("Close the guide" if wanted else "Open the guide")

    def _refresh(self, *_):
        there = bed_height.is_measured() and bed_height.PROFILE.exists()
        # The invisible spaces let a long path go on to the next line.
        self.place.setText(str(bed_height.PROFILE).replace("/", "/​") if there else MISSING)
        self.copy.setEnabled(there)
        self.find.setEnabled(there)
        self.copy.setText("Copy its location")

    def _copy(self):
        QGuiApplication.clipboard().setText(str(bed_height.PROFILE))
        self.copy.setText("Copied")


PANEL, ORDER, PLACE = GuidePanel, 70, places.HELP
