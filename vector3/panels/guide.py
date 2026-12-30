"""From model to print: the whole way in short, and what to do again after a change.

Only words, so it opens at any time: without a printer, or during a print. It is part of
the window, not a box of its own, so it never covers Stop or a message.
"""
from PySide6.QtCore import QProcess, Qt
from PySide6.QtWidgets import QGroupBox, QLabel, QVBoxLayout, QWidget

from .. import bed_height, computer, places, style

TITLE = "From model to print"
STEPS = (
    ("Before your first print",
     "Follow First-time setup. Set up is first in the list until it is done, then it is under Printer. "
     "It proves that STOP works on your printer; "
     "until then the app will not heat it. Then you tape and level the bed and do the paper test. That "
     "finds the bed height and "
     "puts it in the settings that PrusaSlicer needs for this printer."),
    ("What STOP does",
     "STOP turns the heaters and motors off. It can take 15 seconds or more. In an emergency, use the "
     "printer's own power switch: nothing in this app can replace it."),
    ("1. Get a model",
     "Download or draw one. PrusaSlicer opens STL and 3MF files. Start with something small that "
     "has a flat bottom."),
    ("2. Set up PrusaSlicer",
     "Once: open Set up PrusaSlicer, under Settings. The app gives PrusaSlicer the settings for your "
     "printer. Then open PrusaSlicer and choose the printer Vector 3 at the right."),
    ("3. Place the part",
     "Add your model and turn its flattest side down onto the bed. All of it must fit on the bed: "
     "{width:g} mm wide, {depth:g} mm deep, and no more than 120 mm high."),
    ("4. Slice and export",
     "Press Slice now, look at the layers, then press Export G-code. This makes the print file. "
     "Its name ends in .gcode."),
    ("5. Check it in this app",
     "Connect under Printer. Choose PLA under Filament. Then open Print and choose your file. The "
     "app checks it and shows the bed height it will use. Read any warnings."),
    ("6. Load the filament",
     "If none is loaded, use Load filament, under Filament. It takes you through it. Say there how much "
     "is on the spool: the app then keeps count, and tells you before a print if it may not be enough."),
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
     "file: for those, open Set up PrusaSlicer again, then slice and export again."),
    ("The app has better settings for PrusaSlicer",
     "It tells you when it opens. Open Set up PrusaSlicer again, then slice and export again. Files you "
     "made earlier keep the old settings."),
    ("Nothing comes out, or the filament is stuck",
     "Do not pull hard: it can snap inside the print head. Open Filament and press Clear a jam. It takes you "
     "through it."),
    ("You want to print ABS",
     "The app's settings are for PLA. In PrusaSlicer, start from Vector 3 PLA and change these in Filament "
     "Settings: type ABS, nozzle 230 °C and bed 60 °C, both in both boxes. Under Cooling, switch off Enable "
     "auto cooling and set Bridges fan speed to 0. Save it under a new name, such as Vector 3 ABS. Slice "
     "again, and choose ABS under Filament."),
    ("You changed settings inside PrusaSlicer",
     "Slice and export again. Your changes stay in PrusaSlicer and do not come back to the "
     "app. Save them there under a name of your own, not under Vector 3."),
    ("You want your old PrusaSlicer settings back",
     "Close PrusaSlicer. In Finder choose Go, Go to Folder, and type ~/Library/Application Support/PrusaSlicer. "
     "Open Vector 3 backup there, and in it the folder with the date you want. It has up to three folders: "
     "printer, print and filament. Copy the files in each to the folder of the same name in PrusaSlicer. If "
     "Finder asks, choose Replace."),
    ("New tape, or the bed levelled",
     "Do the paper test again. Then it is the same as a new bed height."),
)
Z_OFFSET = (
    "Do not use Z offset in PrusaSlicer",
    "It can move the nozzle too low before the first line. Use the buttons Nozzle {step:g} mm higher "
    "and Nozzle {step:g} mm lower under Bed, Paper test instead, after the print, with the "
    "heaters off.")


def words(text, role=""):
    made = style.role(QLabel(text), role)
    made.setWordWrap(True)
    made.setTextFormat(Qt.TextFormat.PlainText)
    return made


def show_in_finder(path):
    """Points at the file in Finder. Never opens it."""
    QProcess.startDetached(computer.SHOW_FILE[0], [*computer.SHOW_FILE[1:], str(path)])


class GuidePanel(QGroupBox):
    def __init__(self, worker):
        super().__init__(TITLE)
        limits = worker.limits
        self.about = words("How to get from a model to a finished print, and what to do again "
                           "after a change." if computer.MAC else
                           f"{computer.PRACTICE_ONLY} What follows is for a real printer on a Mac.")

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
        column.addSpacing(12)
        column.addWidget(words("What to do again after a change", "subheading"))
        for heading, text in (*CHANGES, Z_OFFSET):
            add(heading, text)

        whole = QVBoxLayout(self)
        whole.addWidget(self.about)
        whole.addWidget(self.inside)


PANEL, ORDER, PLACE = GuidePanel, 70, places.HELP
