"""The drawings of "What went wrong?": one for each problem that shows first. Each shows the one
thing to look for, with a ring around it. The words always stand beside it."""
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from .. import style

WIDE, HIGH, LAYER = 160, 110, 5


class Pencil:
    def __init__(self, painter, c, small=False):
        self.p, self.c, self.small = painter, c, small
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

    def pen(self, colour, wide, style=Qt.PenStyle.SolidLine):
        self.p.setBrush(Qt.BrushStyle.NoBrush)
        self.p.setPen(QPen(QColor(self.c[colour]), wide, style, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))

    def line(self, *points):
        path = QPainterPath(QPointF(*points[0]))
        for at in points[1:]:
            path.lineTo(*at) if len(at) == 2 else path.cubicTo(*at)
        self.p.drawPath(path)

    def bed(self, y=98):
        self.pen("text", 2)
        self.line((8, y), (152, y))

    def layers(self, left, right, top, bottom=94.5, faint=False):
        self.pen("accent", 3.6)
        if faint:                           # still to come, as in the picture of the part
            self.p.setOpacity(0.28)
        y = bottom
        while y >= top:
            self.line((left, y), (right, y))
            y -= LAYER
        self.p.setOpacity(1)

    def nozzle(self, x, tip):
        """Its tip is at (x, tip)."""
        self.p.setPen(Qt.PenStyle.NoPen)
        self.p.setBrush(QColor(self.c["edge"]))
        self.p.drawRoundedRect(QRectF(x - 11, tip - 24, 22, 14), 2, 2)
        self.p.drawPolygon(QPolygonF([QPointF(x - 8, tip - 8.5), QPointF(x + 8, tip - 8.5),
                                      QPointF(x + 2.5, tip), QPointF(x - 2.5, tip)]))

    def ring(self, x, y, across, down):
        self.pen("text", 1.8, Qt.PenStyle.DashLine)
        self.p.drawEllipse(QPointF(x, y), across, down)


def stick(d):
    d.bed()
    d.layers(14, 62, 94)
    d.pen("accent", 3.6)
    d.line((62, 94.5), (78, 94.5, 88, 92, 94, 80), (99, 68, 86, 62, 82, 71), (78, 81, 96, 84, 108, 74))
    d.nozzle(110, 72)
    d.ring(91, 77, 24, 21)


def mid_air(d):
    d.bed()
    d.layers(16, 40, 44)
    d.layers(16, 142, 18, 39.5)
    d.pen("accent", 2)
    for x, low in ((56, 62), (74, 78), (92, 66), (110, 84), (128, 64)):
        d.line((x - 9, 42), (x - 7, low + 8, x + 9, low + 8, x + 8, 42))
    d.ring(93, 62, 48, 27)


def bottom(d):
    """From underneath: one letter as it should be, and one that is filled in."""
    p, c = d.p, d.c
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(c["accent"]))
    p.drawRoundedRect(QRectF(16, 4, 128, 80), 6, 6)
    font = QFont(style.TEXT_FONT)
    font.setPixelSize(58)
    font.setWeight(QFont.Weight.Bold)
    for letter, x in (("A", 32), ("B", 86)):
        shape = QPainterPath()
        shape.addText(x, 65, font, letter)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(c["panel"]))
        p.drawPath(shape)
    d.pen("accent", 6)                      # squeezed in from the sides
    p.drawPath(shape)
    for a, b in (((90, 33), (104, 39)), ((92, 55), (112, 51)), ((108, 29), (118, 41))):
        d.line(a, b)
    d.ring(105, 44, 27, 30)
    if d.small:
        return                              # too small to read, and the words say it
    p.setPen(QColor(c["text"]))
    p.drawText(QRectF(0, 88, WIDE, 20), Qt.AlignmentFlag.AlignCenter, "Seen from below")


def strings(d):
    d.bed()
    d.layers(16, 44, 26)
    d.layers(116, 144, 26)
    d.pen("accent", 1)
    for a, b, sag in ((30, 33, 8), (38, 47, 12), (52, 45, 9), (59, 66, 14), (72, 70, 7), (80, 84, 5)):
        d.line((46, a), (68, a + sag, 92, b + sag, 114, b))
    d.ring(80, 58, 29, 36)


def gaps(d):
    d.bed()
    d.pen("accent", 3.6)
    missing = {3: ((62, 84),), 5: ((96, 108),), 6: ((54, 92),), 7: ((48, 70), (84, 102)), 8: ((60, 98),),
               9: ((72, 88),), 12: ((28, 40),)}
    for row in range(15):
        y, x = 94.5 - row * LAYER, 22
        for left, right in missing.get(row, ()):
            d.line((x, y), (left, y))
            x = right
        d.line((x, y), (138, y))
    d.ring(76, 60, 38, 24)


def nothing(d):
    """It stopped partway: the nozzle goes on where the rest should be, without plastic."""
    d.bed()
    d.layers(46, 114, 72)
    d.layers(46, 114, 34, 69.5, faint=True)
    d.nozzle(80, 31)
    d.ring(80, 69, 46, 11)


DRAWINGS = dict(stick=stick, mid_air=mid_air, bottom=bottom, strings=strings, gaps=gaps, nothing=nothing)


class Drawing(QWidget):
    def __init__(self, key):
        super().__init__()
        self.draw = DRAWINGS[key]
        self.make_small(False)

    def make_small(self, small):
        """Half the size, for a low window."""
        self.small = small
        self.setFixedSize(*(size // 2 if small else size for size in (WIDE, HIGH)))
        self.update()

    def paintEvent(self, _):
        painter = QPainter(self)
        if self.small:
            painter.scale(0.5, 0.5)
        self.draw(Pencil(painter, style.colours(), self.small))
