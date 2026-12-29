"""Draws the part of a checked print file on the bed, on a thread of its own.

    preview = Preview(parent)
    preview.changed.connect(slot)       # slot(picture): a QImage, or None for "no picture"

    preview.show(job.check.part, size, ratio, colours)
                                        # the whole part. Returns at once; `changed` comes later
    preview.fill(line)                  # while printing: solid up to here, the rest faint.
                                        # fill(None): the whole part solid again
    preview.clear()                     # another file, or none. Nothing is sent

How this and the page (panels/printing.py) meet:
- `size` is a QSize in window points and `ratio` the screen's devicePixelRatioF(). The picture
  has exactly that size, with its ratio set and a clear background, ready to paint.
- Call show() again for a new size or for light and dark. The same part keeps its fill point;
  a new one starts solid.
- Many calls quickly are fine: only the newest is drawn, and a picture of an earlier file never
  arrives after show() or clear().
- `changed` arrives on the window's thread, and nothing is ever raised. None comes only if the
  part cannot be drawn at all, or takes too long. If one fill fails, nothing is sent: keep the
  last picture. fill() and clear() are safe when nothing is shown.
- A drawing never holds up closing the app.

"Filled up to here" is counted by line number in the lines that are SENT, after the app has
added and moved its own (file_height.py, early_raise.py). The check reads those same lines, and
printjob.Progress.line counts the same way, so nothing needs converting. It is an estimate: the
printer can be a few seconds behind what was sent, and nobody sees the real print.

The view is fixed, from the front and a little to the right, in real size and place on the bed.
The bed and the whole part fill the picture as far as its shape allows: a bed with a low part is
0.62 times as high as it is wide.
"""
import logging
import math
import threading
import time
import weakref
from array import array
from contextlib import contextmanager
from typing import NamedTuple

from PySide6.QtCore import QCoreApplication, QLineF, QObject, QPointF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen, QPolygonF, QTransform

TURNED, FROM_ABOVE = math.radians(28), math.radians(38)     # where we look from
MARGIN = 0.015          # of the picture, left free all round
DOTS = 4                # for each point in the window. It is drawn like that and then shrunk to
                        # what the screen has, or walls look speckled: a layer is that thin
FAINT, FAINT_DARK = 0.25, 0.36      # how solid the part is where it is still to come
TOO_LONG = 15.0         # seconds for a whole drawing, and then there is no picture
MOST_LINES = 150_000    # in a drawing. For more, layers are left out
AT_ONCE = 500           # lines dealt with before it may be somebody else's turn
WORK, REST = 0.004, 0.0005      # seconds: so long at a time, and then a real pause
# Lit from above: how much darker than the top (100) the walls are.
LEAST, FRONT, RIGHT, SHADE = 108, 120, 165, 5       # SHADE: in steps of this
SAME_LAYER = 0.05       # mm. A spiral vase climbs all the time
USUAL_LAYER, USUAL_WIDTH = 0.2, 0.45    # mm, if the file does not say
GRID = 20               # mm between the lines on the bed
LETTERS = 8             # mm, how big "Front" is written
LOOK_EVERY = 40         # ms between looks for a finished picture, while one is being drawn
GOODBYE = 0.3           # seconds at most that closing the app gives the drawing thread


class Colours(NamedTuple):
    """Filled in by style.py."""
    part: QColor
    extra: QColor       # brim, supports and other lines that are not the part
    bed: QColor


class Preview(QObject):
    """The window's side. It fetches the pictures: the drawing thread never touches this or any
    other window object, as one that is just being deleted would crash the app."""
    changed = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._part, self._asked = None, 0
        self._artist = _Artist()
        self._look = QTimer(self, interval=LOOK_EVERY)
        self._look.timeout.connect(self._fetch)
        weakref.finalize(self, self._artist.end)
        app = QCoreApplication.instance()
        if app:
            app.aboutToQuit.connect(self._quit)

    def show(self, part, size, ratio, colours):
        self._asked += 1
        same, self._part = part is not None and part is self._part, part
        if part is None or size.isEmpty():
            self._artist.ask(None, nothing=self._asked)
        else:
            order = _Order(self._asked, part, size.width(), size.height(), ratio, colours, _front())
            self._artist.ask(order, keep_fill=same)
        self._look.start()

    def fill(self, line):
        self._artist.fill(line)
        if self._part is not None:
            self._look.start()

    def clear(self):
        self._asked += 1
        self._part = None
        self._artist.ask(None)

    def _fetch(self):
        finished, busy = self._artist.take()
        if not busy:
            self._look.stop()
        if finished and finished[0] == self._asked:
            self.changed.emit(finished[1])

    def _quit(self):
        self._artist.end(wait=GOODBYE)


# ---- the drawing thread -------------------------------------------------------
class _Order(NamedTuple):
    asked: int
    part: object
    width: int
    height: int
    ratio: float
    colours: Colours
    front: QPainterPath | None = None       # the word "Front"


class _Stale(Exception):
    """Nobody wants this drawing any more."""


class _Artist:
    """Draws the newest order. Knows nothing of the window, so it may outlive it."""

    def __init__(self):
        self._news = threading.Condition()      # guards all below
        self._order = self._fill = None
        self._finished = None                   # (which show, picture) until it is taken
        self._changes = self._dealt_with = 0
        self._ended = False
        self._thread = None

    def ask(self, order, keep_fill=False, nothing=None):
        """`nothing`: the number of a show for which there is nothing to draw."""
        with self._news:
            self._order = order
            self._finished = None if nothing is None else (nothing, None)
            if not keep_fill:
                self._fill = None
            self._wake()

    def take(self):
        """(What is finished or None, is there more to come?)"""
        with self._news:
            finished, self._finished = self._finished, None
            busy = self._order is not None and self._dealt_with != self._changes and not self._ended
            return finished, busy

    def fill(self, line):
        with self._news:
            if line != self._fill:
                self._fill = line
                if self._order:
                    self._wake()

    def end(self, wait=0.0):
        with self._news:
            self._ended, self._order = True, None
            self._news.notify()
        if wait and self._thread:
            self._thread.join(wait)

    def _wake(self):
        self._changes += 1
        if self._thread is None and self._order and not self._ended:
            self._thread = threading.Thread(target=self._run, name="preview", daemon=True)
            self._thread.start()
        self._news.notify()

    def _run(self):
        seen, drawing = 0, None
        while True:
            with self._news:
                while not self._ended and seen == self._changes:
                    self._news.wait()
                if self._ended:
                    return
                seen, order, fill = self._changes, self._order, self._fill
            if order is None:
                drawing = None                  # lets go of the file's lines
                continue
            new = drawing is None or drawing.order is not order
            try:
                if new:
                    drawing = None
                    drawing = _Drawing(order, lambda order=order: self._order is not order)
                picture = drawing.picture(fill)
                finished = order.asked, picture
            except _Stale:
                continue
            except Exception:
                logging.getLogger(__name__).warning("no picture", exc_info=True)
                finished = (order.asked, None) if new else None     # or the page keeps the last one
            with self._news:
                if self._order is order:
                    self._finished = finished or self._finished
                    self._dealt_with = seen


# ---- one drawing --------------------------------------------------------------
class _Drawing:
    """The whole part once, then what has been printed with a faint copy of it on top."""

    def __init__(self, order, stale):
        self.order, self._stale = order, stale
        self._finer = max(2, math.ceil(DOTS / order.ratio))     # times larger than asked for
        self._end, self._breathed = time.monotonic() + TOO_LONG, 0.0
        self._layers, box, high = _layers(order.part, self._breathe)
        self._half = high * math.cos(FROM_ABOVE) / 2
        self._scale, self._across, self._down = self._place(box)
        self._bed = self._blank()
        self._draw_bed(order.part)
        self._whole = self._blank()
        self._draw(self._whole, self._layers)
        self._printed, self._done = self._blank(), 0        # whole layers only

    def picture(self, fill):
        self._end = time.monotonic() + TOO_LONG
        printed = None if fill is None else self._up_to(fill)
        out = QImage(self._bed)
        with _painting(out) as painter:
            if printed is not None:
                painter.drawImage(0, 0, printed)
                # What is still to come goes on top of, or in front of, what is there.
                dark = self.order.colours.bed.lightness() < 128
                painter.setOpacity(FAINT_DARK if dark else FAINT)
            painter.drawImage(0, 0, self._whole)
        out = out.scaled(out.width() // self._finer, out.height() // self._finer,
                         Qt.AspectRatioMode.IgnoreAspectRatio,
                         Qt.TransformationMode.SmoothTransformation)
        out.setDevicePixelRatio(self.order.ratio)
        return out

    def _up_to(self, fill):
        if self._done and self._layers[self._done - 1].last > fill:
            self._printed, self._done = self._blank(), 0
        done = self._done
        while done < len(self._layers) and self._layers[done].last <= fill:
            done += 1
        self._draw(self._printed, self._layers[self._done:done])
        self._done = done
        if done == len(self._layers) or self._layers[done].first > fill:
            return self._printed
        begun = QImage(self._printed)
        self._draw(begun, [self._layers[done]], fill)
        return begun

    def _breathe(self):
        """Between pieces of work: let the others go first, and see if this is still wanted.

        sleep(0) is not enough: Python gives this thread its turn back before anybody who waits
        has woken up. Others, Stop too, once waited a third of a second for that.
        """
        now = time.monotonic()
        if now - self._breathed > WORK:
            time.sleep(REST)
            self._breathed = time.monotonic()
        if self._stale():
            raise _Stale
        if now > self._end:
            raise TimeoutError("the drawing took too long")

    def _blank(self):
        wide, high = (self._finer * round(side * self.order.ratio)
                      for side in (self.order.width, self.order.height))
        image = QImage(wide, high, QImage.Format.Format_ARGB32_Premultiplied)
        if image.isNull():
            raise MemoryError("no room for the picture")
        image.fill(Qt.GlobalColor.transparent)
        return image

    def _place(self, box):
        """How many dots a mm is, and where 0, 0 goes, so that the box just fits."""
        left, high, right, low = box
        image = self._blank()
        room = 1 - 2 * MARGIN
        scale = min(image.width() * room / (right - left), image.height() * room / (low - high))
        return (scale, image.width() / 2 - scale * (left + right) / 2,
                image.height() / 2 - scale * (high + low) / 2)

    @contextmanager
    def _painter(self, image):
        """Draws in mm, as _flat() gives them."""
        with _painting(image) as painter:
            painter.translate(self._across, self._down)
            painter.scale(self._scale, self._scale)
            yield painter

    def _points(self, points):
        """In mm, what will be so many points in the window."""
        return points * self.order.ratio * self._finer / self._scale

    def _draw_bed(self, part):
        def spot(x, y):
            return QPointF(*_flat(x, y, 0))
        with self._painter(self._bed) as painter:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            bed, extra = self.order.colours.bed, self.order.colours.extra
            light = bed.lightness() > 90
            edge = bed.darker(135) if light else bed.lighter(165)
            painter.setPen(QPen(edge, self._points(1)))
            painter.setBrush(bed)
            w, d = part.width, part.depth
            painter.drawPolygon(QPolygonF([spot(0, 0), spot(w, 0), spot(w, d), spot(0, d)]))
            edge.setAlphaF(0.45)
            painter.setPen(QPen(edge, self._points(0.5)))
            for at in range(GRID, math.ceil(w), GRID):
                painter.drawLine(spot(at, 0), spot(at, d))
            for at in range(GRID, math.ceil(d), GRID):
                painter.drawLine(spot(0, at), spot(w, at))
            if self.order.front:
                # As if it lay on the table, just in front of the bed.
                word = self.order.front.boundingRect()
                size = LETTERS / word.height()
                (ax, ay), (bx, by) = _flat(size, 0, 0), _flat(0, -size, 0)
                start = _flat((w - size * word.width()) / 2, -2.5, 0)
                painter.setTransform(QTransform(ax, ay, bx, by, *start), True)
                painter.fillPath(self.order.front.translated(-word.left(), -word.top()),
                                 extra.darker(125) if light else extra)

    def _draw(self, image, layers, up_to=math.inf):
        """These layers, or the lines in them up to and including number `up_to`."""
        least, least_extra = 1.4 / self._scale, self._points(1)     # thinner ones look broken
        colours = self.order.colours
        with self._painter(image) as painter:
            for layer in layers:
                strokes = [(look, [QLineF(*ends[at:at + 4])
                                   for at, number in zip(range(0, len(ends), 4), numbers)
                                   if number <= up_to]) for look, ends, numbers in layer.strokes]
                for top in (False, True):
                    # The middle of a side is half a layer below the top.
                    painter.translate(0, -self._half if top else self._half)
                    for look, lines in strokes:
                        colour = colours.extra if look.extra else colours.part
                        pen = QPen(colour if top else colour.darker(look.darker),
                                   max(least_extra if look.extra else least,
                                       look.top if top else look.whole))
                        pen.setCapStyle(Qt.PenCapStyle.SquareCap)
                        painter.setPen(pen)
                        painter.drawLines(lines)
                    self._breathe()


@contextmanager
def _painting(image):
    """Always ends, whatever is raised: an image that goes while it is painted on can crash
    Python. That happened when a new size was asked for in the middle of a drawing."""
    painter = QPainter(image)
    try:
        yield painter
    finally:
        painter.end()


def _front():
    """The word, as a shape. Made on the window's thread: the other one never touches fonts."""
    path = QPainterPath()
    font = QFont()
    font.setPixelSize(100)
    path.addText(0, 0, font, "Front")
    return path


def _flat(x, y, z):
    """Where a point on or above the bed is in the picture, in mm: (across, down)."""
    across = x * math.cos(TURNED) + y * math.sin(TURNED)
    away = y * math.cos(TURNED) - x * math.sin(TURNED)
    return across, -away * math.sin(FROM_ABOVE) - z * math.cos(FROM_ABOVE)


class _Look(NamedTuple):
    """How a line of plastic is drawn."""
    extra: bool
    darker: int         # its side, against 100 for the top
    whole: float        # how wide it looks, in mm: side and top together
    top: float


class _Layer(NamedTuple):
    first: float        # line numbers
    last: float
    strokes: list       # [(_Look, x y x y of each line, their numbers)]


def _layers(part, breathe):
    """The lines as they will be drawn, (left, top, right, bottom) of it all with the bed, and
    how thick a layer is.

    A line of plastic is drawn as a little bar: first its whole shape in the colour of its
    side, then its top. In each layer all sides come before all tops, so that plastic beside a
    line hides its side, and the next layer hides the tops.

    Kept as plain numbers: Python stops everybody while it tidies up many objects.
    """
    numbers, each = part.lines, part.PER_LINE
    heights, high, used = _heights(part, breathe)
    every = max(1, math.ceil(len(part) / MOST_LINES))
    # The first and last layers stay, and so does the shape of the rest.
    wanted = {*used[::every], used[-1]}
    high *= every
    cos, sin = math.cos(TURNED), math.sin(TURNED)
    flat, up = math.sin(FROM_ABOVE), math.cos(FROM_ABOVE)
    corners = [_flat(x, y, 0) for x in (0, part.width) for y in (0, part.depth)]
    left, right = min(x for x, _ in corners), max(x for x, _ in corners)
    top, bottom = min(y for _, y in corners), max(y for _, y in corners)
    layers, begun, looks, kept = [], None, {}, {}

    def finish():
        if kept:
            layers.append(_Layer(min(numbers[0] for _, numbers in kept.values()),
                                 max(numbers[-1] for _, numbers in kept.values()),
                                 [(look, ends[4 * at:4 * (at + AT_ONCE)], numbers[at:at + AT_ONCE])
                                  for look, (ends, numbers) in kept.items()
                                  for at in range(0, len(numbers), AT_ONCE)]))
            kept.clear()

    for at in range(0, len(numbers), each):
        if at % (each * AT_ONCE) == 0:
            breathe()
        number, x0, y0, x1, y1, z, wide, extra = numbers[at:at + each]
        if heights[z] not in wanted:
            continue
        if heights[z] != begun:
            finish()
            begun = heights[z]
        lift = (z - part.bed) * up
        ax, ay = x0 * cos + y0 * sin, (x0 * sin - y0 * cos) * flat - lift
        bx, by = x1 * cos + y1 * sin, (x1 * sin - y1 * cos) * flat - lift
        left, right = min(left, ax, bx), max(right, ax, bx)
        top, bottom = min(top, ay, by), max(bottom, ay, by)
        towards = round(math.atan2(y1 - y0, x1 - x0) * 16), round(wide, 2), extra
        look = looks.get(towards)
        if look is None:
            look = looks[towards] = _look_of(towards[0] / 16, wide or USUAL_WIDTH, extra, high)
        if look not in kept:
            kept[look] = array("d"), array("d")
        kept[look][0].extend((ax, ay, bx, by))
        kept[look][1].append(number)
    finish()
    return layers, (left, top, right, bottom), high


def _heights(part, breathe):
    """({height: height of its layer}, how thick a layer is, the layers' heights)."""
    layer_of, layers, found, piece = {}, [], set(), AT_ONCE * part.PER_LINE
    for at in range(0, len(part.lines), piece):
        found.update(part.lines[at:at + piece][5::part.PER_LINE])
        breathe()
    for z in sorted(found):
        if not layers or z - layers[-1] > SAME_LAYER:
            layers.append(z)
        layer_of[z] = layers[-1]
    thick = (layers[-1] - layers[0]) / (len(layers) - 1) if len(layers) > 1 else USUAL_LAYER
    if len(layer_of) > 3 * len(layers):
        thick = USUAL_LAYER                 # climbing all the time
    return layer_of, thick, layers


def _look_of(angle, wide, extra, high):
    dx, dy = math.cos(angle), math.sin(angle)
    seen = dx * math.cos(TURNED) + dy * math.sin(TURNED)
    down = (dx * math.sin(TURNED) - dy * math.cos(TURNED)) * math.sin(FROM_ABOVE)
    long = math.hypot(seen, down)           # 1 mm of it in the picture
    top = wide * math.sin(FROM_ABOVE) / long
    side = high * math.cos(FROM_ABOVE) * abs(seen) / long
    # Which way the side we see faces: 1 is to the right, -1 to the left.
    right = dy if dy * math.sin(TURNED) + dx * math.cos(TURNED) > 0 else -dy
    darker = max(LEAST, FRONT + (RIGHT - FRONT) * right)
    return _Look(bool(extra), SHADE * round(darker / SHADE), round(top + side, 2), round(top, 2))
