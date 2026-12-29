"""The picture of the part on the Print page. Never part of a decision: whether it is late,
missing or broken, the file check and the print go on as if it were not there.

preview.py draws it, on a thread of its own. This decides when to ask, and shows what comes.
"""
import logging
import time

from PySide6.QtCore import QEvent, QObject, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QLabel, QSizePolicy

from .. import style
from ..preview import Colours, Preview

HIGH = 0.65                 # of its width: the shape of the bed as preview.py shows it
ROOMY, SMALL = 420, 300     # how wide it is at most, and that in a narrow window
NARROW = 680                # a window less wide than this is a narrow one
DRAWING = "Drawing the part..."
SLOW = 1000                 # ms before saying so
SETTLED = 200               # ms after the last change of size, before it is drawn again
FILL_EVERY = 1000           # ms, at least, between two fills

WAITING, SHOWN, NOTHING = "waiting", "shown", "nothing"


class Canvas(QLabel):
    """Where it is painted: a space that keeps its size while the picture is on its way."""
    changed = Signal()      # it may have to be drawn again

    def __init__(self):
        super().__init__()
        self.image, self.words = None, ""
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(round(SMALL * HIGH))

    def picture_size(self):
        """Goes by the window, never by its own width: the height decides whether the page has a
        scrollbar, which takes some of that width, and so it could go to and fro for ever."""
        wide = SMALL if self.window().width() < NARROW else ROOMY
        return QSize(wide, round(wide * HIGH))

    def eventFilter(self, window, event):
        """Its own width can stay the same while the window's changes: a scrollbar came or went."""
        if event.type() == QEvent.Type.Resize:
            self.setFixedHeight(self.picture_size().height())
        return False

    def showEvent(self, event):
        self.window().installEventFilter(self)
        self.setFixedHeight(self.picture_size().height())
        super().showEvent(event)

    def put(self, image, words=""):
        self.image, self.words = image, words
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        area = QRect(self.rect().topLeft(), self.picture_size())
        if self.image is not None:
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            painter.drawImage(area, self.image)         # stretched, while the window changes size
        elif self.words:
            painter.setPen(self.palette().color(self.foregroundRole()))
            painter.drawText(area, Qt.AlignmentFlag.AlignCenter, self.words)

    def event(self, event):
        if event.type() in (QEvent.Type.Resize, QEvent.Type.Show, QEvent.Type.StyleChange,
                            QEvent.Type.PaletteChange, QEvent.Type.DevicePixelRatioChange):
            self.changed.emit()
        return super().event(event)


class Picture(QObject):
    """One drawing, shown on whichever canvas can be seen."""
    news = Signal()                 # `state` has changed

    def __init__(self, parent, *canvases, make=None):
        super().__init__(parent)
        self.canvases = canvases
        self.state = NOTHING
        self._part = None
        self._asked = None          # what it was last asked to draw
        self._line = None           # filled up to here; None: all of it
        self._filled_at = None
        self._preview = self._safely(make or Preview, self)
        if self._preview is not None:
            self._preview.changed.connect(self._came)
        self._soon = QTimer(self, singleShot=True)
        self._soon.timeout.connect(self._ask)
        self._slow = QTimer(self, singleShot=True, interval=SLOW)
        self._slow.timeout.connect(self._say_slow)
        self._fill = QTimer(self, singleShot=True)
        self._fill.timeout.connect(self._fill_now)
        for canvas in canvases:
            canvas.changed.connect(self._canvas_changed)

    @staticmethod
    def _safely(work, *values):
        """Nothing about a picture may ever stop a print."""
        try:
            return work(*values)
        except Exception:
            logging.getLogger(__name__).exception("The preview failed")
            return None

    def show(self, part, name):
        """A file has passed its check. `part` is None if there is nothing to draw."""
        self.clear()
        if part is None or self._preview is None:
            return
        self._part = part
        for canvas in self.canvases:
            canvas.setAccessibleName(f"Preview of {name} on the bed")
        self._become(WAITING)
        self._slow.start()
        self._soon.start(0)                 # once the page has its size

    def clear(self):
        """Another file, or none."""
        for timer in (self._soon, self._slow, self._fill):
            timer.stop()
        self._part = self._asked = self._line = self._filled_at = None
        if self._preview is not None:
            self._safely(self._preview.clear)
        self._put(None)
        self._become(NOTHING)

    def fill(self, line):
        """While printing: solid up to here. At most once a second, and never back."""
        if self._part is None:
            return
        self._line = max(line, self._line or 0)
        if not self._fill.isActive():
            passed = FILL_EVERY if self._filled_at is None else \
                int((time.monotonic() - self._filled_at) * 1000)
            self._fill.start(max(0, FILL_EVERY - passed))

    def _fill_now(self):
        if self._part is not None and self._asked is not None and self._line is not None:
            self._filled_at = time.monotonic()
            self._safely(self._preview.fill, self._line)

    def _canvas_changed(self):
        if self._part is not None and self.state != NOTHING:
            self._soon.start(SETTLED if self._asked else 0)

    def _ask(self):
        canvas = next((each for each in self.canvases if each.isVisible()), None)
        if canvas is None or self._part is None:
            return                          # nobody is looking: it is asked for when it shows
        size, ratio = canvas.picture_size(), canvas.devicePixelRatioF()
        colours = Colours(*style.picture_colours())
        wanted = size, ratio, [colour.name() for colour in colours]
        if wanted == self._asked or size.isEmpty():
            return
        self._asked = wanted
        self._safely(self._preview.show, self._part, size, ratio, colours)
        if self._line is not None:
            self._fill_now()                # a new part starts all solid

    def _came(self, image):
        if self._part is None:
            return
        self._slow.stop()
        self._put(image)
        self._become(NOTHING if image is None else SHOWN)

    def _say_slow(self):
        if self.state == WAITING:
            self._put(None, DRAWING)

    def _put(self, image, words=""):
        for canvas in self.canvases:
            canvas.put(image, words)

    def _become(self, state):
        if state != self.state:
            self.state = state
            self.news.emit()
