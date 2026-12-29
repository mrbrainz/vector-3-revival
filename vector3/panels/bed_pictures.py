"""The drawings on the cards of the Bed page: what to do with the hood, the paper and the
knobs, how the paper can feel, and the bed seen from above."""
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from .. import style
from ..paper_test import DRAGS, LOOSE, POINTS, STUCK

HOOD_UP, HOOD_DOWN, PAPER, SHEETS, PENCIL, KNOB = "hood up", "hood down", "paper", "sheets", "pencil", "knob"


def _pen(colour, width=2.0):
    return QPen(QColor(colour), width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                Qt.PenJoinStyle.RoundJoin)


def _arrow(painter, start, end, size=5):
    """A line with a head. Only straight across or straight up and down."""
    painter.drawLine(start, end)
    across = start.y() == end.y()
    back = size if (start.x() > end.x() if across else start.y() > end.y()) else -size
    for side in (-size, size):
        painter.drawLine(end, end + (QPointF(back, side) if across else QPointF(side, back)))


def _nozzle(painter, x, tip, c, wide=30, high=34):
    """Its tip is at (x, tip)."""
    painter.setPen(_pen(c["text"]))
    painter.setBrush(QColor(c["panel"]))
    half, top = wide / 2, tip - high
    painter.drawPolygon(QPolygonF([QPointF(x - half, top), QPointF(x + half, top),
                                   QPointF(x + half, tip - high * .42), QPointF(x + 5, tip),
                                   QPointF(x - 5, tip), QPointF(x - half, tip - high * .42)]))


def _bed(painter, area, c):
    painter.setPen(_pen(c["text"]))
    painter.setBrush(QColor(c["bed"]))
    painter.drawRoundedRect(area, 2, 2)


class Picture(QWidget):
    """What to do now, from the side."""

    def __init__(self):
        super().__init__()
        self.kind = HOOD_UP
        self.sheets = 1                     # as many as there are drawn
        self.setFixedSize(150, 136)

    def paintEvent(self, _):
        painter, c = QPainter(self), style.colours()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.kind in (HOOD_UP, HOOD_DOWN):
            self._printer(painter, c, self.kind == HOOD_UP)
        else:
            self._gap(painter, c)

    @staticmethod
    def _printer(painter, c, up):
        painter.setPen(_pen(c["text"]))
        painter.setBrush(QColor(c["bed"]))
        painter.drawRoundedRect(QRectF(31, 84, 80, 44), 4, 4)
        hood = [QPointF(0, 0), QPointF(0, -22), QPointF(-14, -32), QPointF(-66, -32), QPointF(-80, -22),
                QPointF(-80, 0)]
        painter.save()
        painter.translate(111, 84)          # the hinge is at the back
        painter.rotate(36 if up else 0)
        painter.setBrush(QColor(c["panel"]))
        painter.drawPolygon(QPolygonF(hood))
        painter.restore()
        painter.setPen(_pen(c["accent"], 3.5))
        _arrow(painter, *((QPointF(16, 78), QPointF(16, 42)) if up else (QPointF(16, 42), QPointF(16, 78))), 6)

    def _gap(self, painter, c):
        """The nozzle, the bed, and what goes between them."""
        pencil = self.kind == PENCIL
        bed, sheets = 92 if pencil else 86, self.sheets if self.kind == SHEETS else 1
        _nozzle(painter, 70, bed - (24 if pencil else 4 + 6 * sheets), c, 38, 44)
        _bed(painter, QRectF(12, bed, 116, 14), c)
        if self.kind == KNOB:
            painter.drawRect(QRectF(37, bed + 14, 6, 9))
            painter.setBrush(QColor(c["accent"]))
            painter.drawRoundedRect(QRectF(24, bed + 23, 32, 12), 3, 3)
            painter.setPen(_pen(c["accent"], 3))
            _arrow(painter, QPointF(74, bed + 29), QPointF(100, bed + 29))
            _arrow(painter, QPointF(100, bed + 29), QPointF(74, bed + 29))
        if pencil:                          # its end, as it lies flat
            painter.setPen(_pen(c["text"], 1.5))
            painter.setBrush(QColor(c["accent"]))
            painter.drawPolygon(QPolygonF([QPointF(70 + x, bed - 10.5 + y) for x, y in
                                           ((-10, 0), (-5, -9), (5, -9), (10, 0), (5, 9), (-5, 9))]))
            painter.setBrush(QColor(c["text"]))
            painter.drawEllipse(QPointF(70, bed - 10.5), 2.5, 2.5)
            return
        painter.setPen(_pen(c["accent"], 3))
        for sheet in range(sheets):         # apart, and each a little shorter, so they can be counted
            y = bed - 5 - 6 * sheet
            painter.drawLine(QPointF(4 + 8 * sheet, y), QPointF(104, y))
        if self.kind != KNOB:
            painter.setPen(_pen(c["accent"], 3))
            _arrow(painter, QPointF(112, bed - 6), QPointF(140, bed - 6), 6)


class Feels(QWidget):
    """How the paper can feel: a small drawing above each answer."""

    def __init__(self, word):
        super().__init__()
        self.word = word
        self.setFixedSize(104, 44)

    def paintEvent(self, _):
        painter, c = QPainter(self), style.colours()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        bed = 35
        _nozzle(painter, 52, {LOOSE: bed - 12, DRAGS: bed - 5, STUCK: bed - 1}[self.word], c, 22, 22)
        _bed(painter, QRectF(4, bed, 96, 8), c)
        painter.setPen(_pen(c["accent"], 3))
        if self.word == STUCK:              # it stops at the nozzle, and folds up
            painter.drawPolyline(QPolygonF([QPointF(6, bed - 3.5), QPointF(27, bed - 3.5), QPointF(33, bed - 13),
                                            QPointF(39, bed - 3.5), QPointF(44, bed - 3.5)]))
        else:
            painter.drawLine(QPointF(6, bed - 3.5), QPointF(98, bed - 3.5))
        if self.word == LOOSE:
            painter.setPen(_pen(c["text"], 1.5))
            _arrow(painter, QPointF(76, bed - 14), QPointF(96, bed - 14), 4)


class BedMap(QWidget):
    """The bed from above, with the points to measure or the corners to choose from."""
    chosen = Signal(int)
    LEFT, BOTTOM = 7.5, 110.5
    SMALL = 0.72                    # beside a question, which needs the room itself

    def __init__(self):
        super().__init__()
        self.point = 0                  # where the nozzle is, or None
        self.corners = 0                # how many of the points can be chosen here
        self.done = ()                  # the numbers of those with a tick
        self.setFixedSize(150, 136)

    def _spot(self, number):
        _, x, y = POINTS[number]
        return QPointF(self.LEFT + x, self.BOTTOM - y)

    def corner_at(self, place):
        """The number of the corner that was clicked, or None."""
        for number in range(self.corners):
            away = self._spot(number) - place
            if away.x() ** 2 + away.y() ** 2 <= 18 ** 2:
                return number
        return None

    def show_choice(self, corners, done):
        self.point, self.corners, self.done = None, corners, tuple(done)
        self.setFixedSize(150, 136)
        self._refresh()

    def show_point(self, point):
        self.point, self.corners, self.done = point, 0, ()
        self.setFixedSize(round(150 * self.SMALL), round(110.5 * self.SMALL) + 20)
        self._refresh()

    def _refresh(self):
        self.setCursor(Qt.CursorShape.PointingHandCursor if self.corners else Qt.CursorShape.ArrowCursor)
        self.update()

    def mousePressEvent(self, event):
        number = self.corner_at(event.position()) if event.button() == Qt.MouseButton.LeftButton else None
        if number is None:
            super().mousePressEvent(event)
        else:
            self.chosen.emit(number)

    def paintEvent(self, _):
        painter, c = QPainter(self), style.colours()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QColor(c["text"]))
        scale = 1 if self.corners else self.SMALL
        painter.drawText(QRectF(0, 112 * scale, self.width(), 20), Qt.AlignmentFlag.AlignCenter,
                         "front, nearest you" if self.corners else "front")
        painter.scale(scale, scale)
        painter.drawRoundedRect(QRectF(self.LEFT, 0.5, 135, 110), 4, 4)
        for number in range(self.corners or len(POINTS)):
            here, spot = number == self.point, self._spot(number)
            size = 12 if self.corners else 9 if here else 5
            done = number in self.done
            painter.setPen(QColor(c["text"]))
            painter.setBrush(QColor(c["accent"]) if here or done else QColor(c["panel"]) if self.corners
                             else Qt.BrushStyle.NoBrush)
            painter.drawEllipse(spot, size, size)
            if self.corners:
                painter.setPen(QColor(style.INK if done else c["text"]))
                painter.drawText(QRectF(spot.x() - 12, spot.y() - 12, 24, 24), Qt.AlignmentFlag.AlignCenter,
                                 "✓" if done else str(number + 1))
