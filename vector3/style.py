"""How the app looks: a maker's workbench. All colours, type and icons are here.

Widgets say what they are with role(widget, "heading") and so on, and never set
their own fonts or colours. Roles: heading, subheading, number, strong (labels), small,
reading (a temperature in the top bar), line (small words there), main (the button a
person most likely wants next) and answer (one of the numbered answers on a card).

Red belongs to Stop and to danger. Use it for nothing else.
"""
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QGuiApplication, QIcon, QPainter, QPalette, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import (QFrame, QLabel, QPushButton, QSizePolicy, QStyle, QStyleOptionButton,
                               QStylePainter, QWidget)

TICK = (Path(__file__).parent / "assets" / "tick.svg").as_posix()
TEXT_FONT, TITLE_FONT = "Avenir Next", "DIN Condensed"      # both come with macOS
INK, CREAM = "#24231f", "#f7f4ea"
DIM = "#b5b0a3"             # an old reading, on the dark bar

LIGHT = dict(bench="#e7e5e0", pegs="#d5d2ca", panel="#faf9f6", line="#c3beb3", edge="#86806f",
             text=INK, soft="#625e54", accent="#f2b400", hover="#fff3cc", bar="#f2b400", head="#2b2a27",
             stop_edge="#ffffff", extra="#9b958a", bed="#e7e5e0", field="#ffffff")
DARK = dict(bench="#1d1d1c", pegs="#2b2b29", panel="#2a2a28", line="#4b4944", edge="#8f8a7d",
            text="#f1eee6", soft="#b5b0a3", accent="#ffc526", hover="#423c28", bar="#8a6400", head="#121211",
            stop_edge="#ffffff", extra="#8f8a7d", bed="#3a3a36", field="#1d1d1c")
STOP, STOP_PRESSED = "#c62015", "#7a1710"
BANNERS = {"danger": "#b3261e", "halted": "#8a5200", "notice": "#4d493f"}   # all with white text


def is_dark():
    return QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark


def colours():
    return DARK if is_dark() else LIGHT


def picture_colours():
    """For the picture of the part: the part, its brim and supports, and the bed."""
    c = colours()
    return tuple(QColor(c[name]) for name in ("accent", "extra", "bed"))


def role(widget, name):
    widget.setProperty("role", name)
    return widget


def change_role(widget, name):
    """The same for one that is on the screen already."""
    if (widget.property("role") or "") != name:
        role(widget, name)
        widget.style().unpolish(widget)
        widget.style().polish(widget)


def apply(window):
    """Style the window and everything in it, and keep up with light and dark mode."""
    restyle(window)
    QGuiApplication.styleHints().colorSchemeChanged.connect(window.restyle)


def restyle(window):
    c = colours()
    palette = QPalette(window.palette())
    for part, colour in ((QPalette.ColorRole.Window, c["bench"]), (QPalette.ColorRole.Base, c["panel"]),
                         (QPalette.ColorRole.WindowText, c["text"]), (QPalette.ColorRole.Text, c["text"]),
                         (QPalette.ColorRole.Highlight, c["accent"]),
                         (QPalette.ColorRole.HighlightedText, INK)):
        palette.setColor(part, QColor(colour))
    window.setPalette(palette)
    window.setStyleSheet(sheet(c))


def sheet(c):
    banners = "".join(f'Banner[kind="{kind}"] {{ background: {colour}; }}'
                      for kind, colour in BANNERS.items())
    return f"""
    QWidget {{ font-family: "{TEXT_FONT}"; font-size: 13px; color: {c['text']}; }}
    QMainWindow, QDialog {{ background: {c['bench']}; }}
    QScrollArea, #inside {{ background: transparent; }}
    QLabel {{ background: transparent; }}
    QLabel:disabled {{ color: {c['soft']}; }}

    QGroupBox {{ font-family: "{TITLE_FONT}"; font-size: 17px; font-weight: bold;
        background: {c['panel']}; border: 1px solid {c['line']}; border-radius: 6px;
        margin-top: 27px; padding: 6px; }}
    QGroupBox::title {{ subcontrol-origin: margin; subcontrol-position: top left; left: 10px;
        top: 4px; padding: 5px 9px 1px 9px; color: {INK}; background: {c['accent']}; }}

    QLabel[role="heading"] {{ font-family: "{TITLE_FONT}"; font-size: 27px; font-weight: bold; }}
    QLabel[role="subheading"] {{ font-family: "{TITLE_FONT}"; font-size: 22px; font-weight: bold; }}
    QLabel[role="number"] {{ font-family: "{TITLE_FONT}"; font-size: 48px; font-weight: bold; }}
    QLabel[role="strong"] {{ font-weight: bold; }}
    QLabel[role="small"] {{ font-size: 11px; }}

    QPushButton {{ background: {c['panel']}; border: 1px solid {c['edge']}; border-radius: 6px;
        padding: 6px 13px; font-weight: 600; }}
    QPushButton:hover {{ background: {c['hover']}; }}
    QPushButton[role="main"], QMessageBox QPushButton:default {{ background: {c['accent']}; border-color: {c['accent']}; color: {INK}; }}
    QPushButton[role="main"]:hover {{ border-color: {c['text']}; }}
    QPushButton:pressed {{ background: {c['edge']}; }}
    QPushButton:focus {{ border: 2px solid {c['text']}; padding: 5px 12px; }}
    QPushButton[role="answer"] {{ text-align: left; padding: 9px 13px; }}
    QPushButton[role="answer"]:focus {{ padding: 8px 12px; }}
    QPushButton:disabled {{ background: transparent; border: 1px dashed {c['line']}; color: {c['soft']}; }}
    QPushButton[role="stop"] {{ background: {STOP}; color: white; font-family: "{TITLE_FONT}";
        font-size: 28px; font-weight: bold; border: 3px solid {c['stop_edge']}; border-radius: 8px;
        padding: 5px 0 0 0; }}
    QPushButton[role="stop"]:pressed {{ background: {STOP_PRESSED}; }}

    QRadioButton, QCheckBox {{ background: transparent; spacing: 8px; padding: 3px 0; }}
    QRadioButton:disabled, QCheckBox:disabled {{ color: {c['soft']}; }}
    QRadioButton::indicator {{ width: 12px; height: 12px; border: 2px solid {c['edge']};
        border-radius: 8px; background: {c['panel']}; }}
    QCheckBox::indicator {{ width: 14px; height: 14px; border: 2px solid {c['edge']};
        border-radius: 4px; background: {c['panel']}; }}
    QRadioButton::indicator:checked, QCheckBox::indicator:checked {{ background: {c['accent']};
        border-color: {c['text']}; }}
    QCheckBox::indicator:checked {{ image: url("{TICK}"); }}
    QRadioButton::indicator:focus, QCheckBox::indicator:focus {{ border-color: {c['text']}; }}
    QRadioButton::indicator:disabled, QCheckBox::indicator:disabled {{ border-color: {c['line']}; }}

    QLineEdit {{ background: {c['field']}; color: {c['text']}; border: 1px solid {c['edge']};
        border-radius: 5px; padding: 5px 7px; selection-background-color: {c['accent']};
        selection-color: {INK}; }}
    QLineEdit:focus {{ border: 2px solid {c['text']}; padding: 4px 6px; }}

    QProgressBar {{ min-height: 20px; border: 1px solid {c['edge']}; border-radius: 5px;
        background: {c['bench']}; text-align: center; font-weight: bold; }}
    QProgressBar::chunk {{ background: {c['bar']}; border-radius: 4px; }}

    QScrollBar:vertical {{ width: 10px; background: transparent; }}
    QScrollBar::handle:vertical {{ background: {c['edge']}; border-radius: 5px; min-height: 30px; }}
    QScrollBar:horizontal {{ height: 10px; background: transparent; }}
    QScrollBar::handle:horizontal {{ background: {c['edge']}; border-radius: 5px; min-width: 30px; }}
    QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{
        width: 0; height: 0; background: transparent; }}

    DangerPage {{ background: {BANNERS['danger']}; border-radius: 6px; }}
    DangerPage QLabel {{ color: white; font-size: 15px; }}
    DangerPage QLabel[role="alarm"] {{ font-family: "{TITLE_FONT}"; font-size: 36px; font-weight: bold; }}
    DangerPage QPushButton {{ background: white; border-color: white; color: {INK}; }}
    DangerPage QPushButton:disabled {{ background: transparent; border-color: white; color: white; }}
    Banner {{ border-radius: 6px; }} {banners}
    Banner QLabel {{ color: white; font-weight: bold; }}
    Banner QPushButton {{ background: white; border-color: white; color: {INK}; }}
    Banner QPushButton:hover {{ background: #efe9da; }}

    TopBar {{ background: {c['head']}; border-radius: 6px; }}
    TopBar QLabel {{ color: {CREAM}; }}
    TopBar QLabel:disabled {{ color: {DIM}; }}
    TopBar QLabel[role="line"] {{ font-size: 11px; }}
    TopBar QLabel[role="reading"] {{ font-family: "{TITLE_FONT}"; font-size: 32px; font-weight: bold; }}
    TopBar QLabel[role="practice"] {{ background: {c['accent']}; color: {INK}; font-weight: bold;
        border-radius: 4px; padding: 4px 9px; }}

    PlaceList {{ background: transparent; }}
    QPushButton[role="place"], QPushButton[role="place"]:focus {{ padding: 0; }}
    QPushButton[role="place"]:checked {{ background: {c['accent']}; border-color: {c['accent']}; color: {INK}; }}
    QPushButton[role="place"]:checked:focus {{ border-color: {c['text']}; }}

    QFrame[role="drop"] {{ border: 2px dashed {c['edge']}; border-radius: 8px; padding: 14px; }}
    JobStrip {{ background: {c['panel']}; border: 2px solid {c['accent']}; border-radius: 6px; }}
    LeaveQuestion {{ background: {c['panel']}; border: 3px solid {c['accent']}; border-radius: 6px; }}
    """


class Bench(QWidget):
    """The background: a pegboard."""

    def paintEvent(self, event):
        painter = QPainter(self)
        c, area = colours(), event.rect()
        painter.fillRect(area, QColor(c["bench"]))
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(c["pegs"]))
        for x in range(area.left() // 24 * 24 + 12, area.right() + 5, 24):
            for y in range(area.top() // 24 * 24 + 12, area.bottom() + 5, 24):
                painter.drawEllipse(QPointF(x, y), 2.5, 2.5)


class PlaceButton(QPushButton):
    """A place in the list: its name, and a small line that says how it stands."""
    WIDE, HIGH = 106, 40            # fixed, so that nothing jumps when the line changes

    def __init__(self, name):
        super().__init__(name)
        role(self, "place")
        self.status = ""
        self.setCheckable(True)
        self.setAutoDefault(False)
        self.setFixedSize(self.WIDE, self.HIGH)

    def say(self, status):
        if status != self.status:
            self.status = status
            self.setAccessibleDescription(status)
            self.update()

    def fonts(self):
        name, line = QFont(self.font()), QFont(self.font())
        name.setPixelSize(13)
        name.setWeight(QFont.Weight.DemiBold)
        line.setPixelSize(11)
        line.setWeight(QFont.Weight.Normal)
        return name, line

    def paintEvent(self, event):
        option = QStyleOptionButton()
        self.initStyleOption(option)
        option.text = ""
        painter = QStylePainter(self)
        painter.drawControl(QStyle.ControlElement.CE_PushButton, option)
        c, (name, line) = colours(), self.fonts()
        area = self.rect().adjusted(11, 4, -4, -4)
        left = Qt.AlignmentFlag.AlignLeft
        painter.setPen(QColor(INK if self.isChecked() else c["text"]))
        painter.setFont(name)
        painter.drawText(area, left | (Qt.AlignmentFlag.AlignTop if self.status else
                                       Qt.AlignmentFlag.AlignVCenter), self.text())
        if self.status:
            painter.setPen(QColor(INK if self.isChecked() else c["soft"]))
            painter.setFont(line)
            painter.drawText(area, left | Qt.AlignmentFlag.AlignBottom, self.status)


class ShortLabel(QLabel):
    """One line that leaves out its middle if there is no room, so a file name keeps its
    start and its ending. It never asks for room, however long the text is."""

    def __init__(self):
        super().__init__()
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)

    def shown(self):
        return self.fontMetrics().elidedText(self.text(), Qt.TextElideMode.ElideMiddle, self.width())

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setPen(self.palette().color(self.foregroundRole()))
        painter.drawText(self.rect(), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self.shown())


class TopBar(QFrame):
    """The bar that is always at the top. It never scrolls away: Stop is in it."""


def nozzle(size, sharpness=2, tile=False):
    """The app's picture: a nozzle laying down layers. `tile` puts it on a dark square."""
    picture = QPixmap(size * sharpness, size * sharpness)
    picture.setDevicePixelRatio(sharpness)
    picture.fill(Qt.GlobalColor.transparent)
    painter = QPainter(picture)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.scale(size / 44, size / 44)
    if tile:
        painter.setBrush(QColor(LIGHT["head"]))
        painter.drawRoundedRect(QRectF(4, 4, 36, 36), 8, 8)
        painter.translate(22, 22)
        painter.scale(0.64, 0.64)
        painter.translate(-22, -22.5)
    painter.setBrush(QColor(CREAM))
    painter.drawRoundedRect(QRectF(13, 3, 18, 13), 2, 2)
    painter.drawPolygon(QPolygonF([QPointF(15, 17.5), QPointF(29, 17.5), QPointF(24.5, 25),
                                   QPointF(19.5, 25)]))
    painter.setPen(QPen(QColor(LIGHT["accent"]), 3.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    for y, left, right in ((29, 10, 22), (34, 7, 37), (39, 7, 37)):
        painter.drawLine(QPointF(left, y), QPointF(right, y))
    painter.end()
    return picture


def app_icon():
    return QIcon(nozzle(512, sharpness=1, tile=True))
