"""The picture of the part on the Print page: shown, filled in, and never in the way."""
import pytest
from app_helpers import go, printer, run_until, where
from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication, QWidget
from test_print_page import BAD, GOOD, in_reach
from test_printing_panel import at, choose, ended, ready  # noqa: F401  (a fixture)
from test_printjob import BODY

from vector3 import places, print_words, style
from vector3 import printjob as P
from vector3.filecheck import Summary
from vector3.panels import picture

HUE = QColor("#00ff00")


class StandIn(QObject):
    """As preview.py promises, but a picture comes only when draw() is called."""
    changed = Signal(object)
    broken = False

    def __init__(self, parent=None):
        super().__init__(parent)
        self.calls = []

    def _note(self, *call):
        self.calls.append(call)
        if StandIn.broken:
            raise RuntimeError("broken on purpose")

    def show(self, part, size, ratio, colours):
        self._note("show", part, size, ratio, colours)

    def fill(self, line):
        self._note("fill", line)

    def clear(self):
        self._note("clear")

    def named(self, name):
        return [call for call in self.calls if call[0] == name]

    def draw(self, image=True):
        if image is True:
            _, _, size, ratio, _ = self.named("show")[-1]
            image = QImage(size * ratio, QImage.Format.Format_ARGB32)
            image.setDevicePixelRatio(ratio)
            image.fill(HUE)
        self.changed.emit(image)


@pytest.fixture
def drawn(monkeypatch, request):
    """The Print page with the stand-in, and a part in every file. (window, path, stand-in)"""
    monkeypatch.setattr(StandIn, "broken", False)
    monkeypatch.setattr(picture, "Preview", StandIn)
    real, parts = P.load, []

    def load(*what):
        job = real(*what)
        parts.append(None if "no part" in request.node.name else object())
        object.__setattr__(job.check, "part", parts[-1])
        return job
    monkeypatch.setattr(P, "load", load)
    window, path = request.getfixturevalue("ready")
    go(window, places.PRINT)
    return window, path, window.printing.picture._preview


def shown(window, path):
    choose(window, path)
    run_until(lambda: window.printing.picture._asked)


def press_print(window):
    panel = window.printing
    panel.accept.click(), panel.clear_bed.click()
    run_until(panel.print.isEnabled)
    panel.print.click()
    assert panel.running
    return panel


def colour_in(window, canvas):
    window._scroll.ensureWidgetVisible(canvas)
    QApplication.processEvents()
    image = canvas.grab().toImage()
    return image.pixelColor(int(20 * image.devicePixelRatio()), int(20 * image.devicePixelRatio()))


# ---- shown ---------------------------------------------------------------------
def test_the_page_is_there_before_the_picture(drawn):
    window, path, stand = drawn
    panel = window.printing
    shown(window, path)
    assert panel.seen.isVisible() and panel.seen.image is None and panel.seen.words == ""
    room = panel.seen.size()
    assert room.height() == panel.seen.picture_size().height() > 150
    _, part, size, _, colours = stand.named("show")[-1]
    assert part is panel._job.check.part and size == panel.seen.picture_size()
    assert [c.name() for c in colours] == [c.name() for c in style.picture_colours()]
    stand.draw()
    assert colour_in(window, panel.seen) == HUE and panel.seen.size() == room        # nothing jumps
    assert panel.seen.accessibleName() == "Preview of part.gcode on the bed"
    assert len(stand.named("show")) == 1
    order = [panel.findings, panel.seen, panel.clear_bed, panel.print]
    tops = [where(window, each).top() for each in order]
    assert tops == sorted(tops)


def test_a_slow_picture_says_so_and_print_can_be_pressed(drawn, monkeypatch):
    window, path, stand = drawn
    panel = window.printing
    panel.picture._slow.setInterval(150)
    shown(window, path)
    run_until(lambda: panel.seen.words == "Drawing the part...")
    press_print(window)
    at(panel, P.PRINTING)
    stand.draw()                                        # at last
    assert panel.filling.image is not None and panel.estimate.text() == print_words.ESTIMATE
    assert ended(panel).kind == P.FINISHED


@pytest.mark.parametrize("why", ["none came", "no part"])
def test_no_picture_says_so_and_closes_up(drawn, why):
    window, path, stand = drawn
    panel = window.printing
    if why == "none came":
        shown(window, path)
        stand.draw(None)
    else:
        choose(window, path)
        assert not stand.named("show")
    assert panel.no_picture.isVisible() and not panel.seen.isVisible()
    assert panel.no_picture.text() == "No preview for this file. You can still print it."
    window.worker.claim("The test job")
    run_until(lambda: panel.no_picture.text() == "No preview for this file.")      # it cannot now
    window.worker._claim.release()
    run_until(lambda: "still print" in panel.no_picture.text())
    press_print(window)
    at(panel, P.PRINTING)
    assert panel.estimate.text() == "No preview for this file." and not panel.filling.isVisible()
    assert ended(panel).kind == P.FINISHED


def test_a_refused_file_has_no_picture_and_no_words_about_it(drawn):
    window, path, stand = drawn
    panel = window.printing
    path.write_text(BAD)
    choose(window, path)
    QApplication.processEvents()
    assert not panel._job.check.ok and not stand.named("show")
    assert not panel.seen.isVisible() and not panel.no_picture.isVisible()


def test_a_picture_belongs_to_the_file_on_the_page(drawn):
    window, path, stand = drawn
    panel = window.printing
    shown(window, path)
    stand.draw()
    panel.load(str(path))
    assert stand.calls[-1] == ("clear",) and panel.seen.image is None
    stand.draw(QImage(10, 10, QImage.Format.Format_ARGB32))     # late, though it never should be
    assert panel.seen.image is None
    run_until(lambda: panel._job is not None and len(stand.named("show")) == 2)
    assert stand.named("show")[-1][1] is panel._job.check.part


def test_drawn_again_for_another_size_or_light_and_dark(drawn, monkeypatch):
    window, path, stand = drawn
    panel = window.printing
    shown(window, path)
    stand.draw()
    window.resize(1, 1)
    for _ in range(3):
        QApplication.processEvents()
    assert panel.seen.image is not None                         # stretched meanwhile
    run_until(lambda: len(stand.named("show")) == 2)
    small = stand.named("show")[-1][2]
    assert small.width() == 300 and small.height() == 195
    monkeypatch.setattr(style, "is_dark", lambda: not_dark)
    not_dark = True
    window.restyle()
    run_until(lambda: len(stand.named("show")) == 3)
    assert stand.named("show")[-1][4][2].name() == style.DARK["bed"]
    window.resize(900, 800)
    run_until(lambda: len(stand.named("show")) == 4)
    assert stand.named("show")[-1][2].width() == 420


# ---- filled in ---------------------------------------------------------------------
def test_it_fills_in_and_never_goes_back(drawn, monkeypatch):
    window, path, stand = drawn
    panel = window.printing
    shown(window, path)
    stand.draw()
    monkeypatch.setattr(picture, "FILL_EVERY", 100)
    press_print(window)
    run_until(lambda: stand.named("fill"))
    assert stand.named("fill")[0] == ("fill", 0)                # all of it is still to come
    for line in (5, 9, 7, 12, 30, 28):
        panel.picture.fill(line)
    run_until(lambda: stand.named("fill")[-1] == ("fill", 30))
    lines = [line for _, line in stand.named("fill")]
    assert lines == sorted(lines) and 5 not in lines            # only the newest of a second
    assert len(stand.named("show")) == 1                        # the same size: not drawn again
    tops = [where(window, each).top() for each in (panel.cancel, panel.lid, panel.filling)]
    assert tops == sorted(tops)
    window.stop.click()
    ended(panel)
    assert not panel.filling.isVisible()


def test_fills_are_a_second_apart(drawn):
    window, path, stand = drawn
    shown(window, path)
    it = window.printing.picture
    it.fill(1)
    run_until(lambda: len(stand.named("fill")) == 1)
    it.fill(2)
    assert it._fill.isActive() and 800 <= it._fill.remainingTime() <= 1100     # Qt may be 5% late


def test_opening_the_page_during_a_print_shows_it_filled(drawn):
    window, path, stand = drawn
    go(window, places.BED)
    choose(window, path)
    press_print(window)
    window.printing.picture.fill(40)
    for _ in range(5):
        QApplication.processEvents()
    assert not stand.named("show")                              # nobody was looking
    go(window, places.PRINT)
    run_until(lambda: stand.named("show"))
    assert stand.calls[-1][0] == "fill" and stand.calls[-1][1] >= 40


# ---- never in the way ------------------------------------------------------------------
@pytest.mark.parametrize("when", ["from the start", "while printing"])
def test_a_broken_preview_changes_nothing(drawn, monkeypatch, when):
    window, path, stand = drawn
    panel = window.printing
    monkeypatch.setattr(StandIn, "broken", when == "from the start")
    choose(window, path)
    assert panel._job.check.ok
    press_print(window)
    monkeypatch.setattr(StandIn, "broken", True)
    at(panel, P.PRINTING)
    assert ended(panel).kind == P.FINISHED


def test_a_preview_that_cannot_even_be_made(monkeypatch):
    QApplication.instance() or QApplication([])

    def make(parent):
        raise RuntimeError("no thread to be had")
    it = picture.Picture(None, picture.Canvas(), make=make)
    it.show(object(), "part.gcode")
    it.fill(3)
    it.clear()
    assert it.state == picture.NOTHING


def test_the_smallest_window(drawn):
    window, path, stand = drawn
    panel = window.printing
    window.resize(1, 1)
    shown(window, path)
    stand.draw()
    in_reach(window, panel.print, panel.accept, panel.clear_bed, panel.other)
    press_print(window)
    at(panel, P.PRINTING)
    in_reach(window, panel.cancel)
    assert window._scroll.horizontalScrollBar().maximum() == 0
    window._scroll.verticalScrollBar().setValue(0)
    QApplication.processEvents()
    assert where(window, window._scroll).contains(where(window, panel.cancel))     # without scrolling


def test_the_size_says_what_is_in_it():
    size = 58.0, 77.0, 4.4
    assert print_words.facts(Summary(size=size)) == "58 x 77 x 4.4 mm, with brim and start line."
    assert print_words.facts(Summary(size=size, size_is_model=True)) == "58 x 77 x 4.4 mm."


# ---- with the real drawing ----------------------------------------------------------------
@pytest.fixture
def really(ready):  # noqa: F811
    window, path = ready
    path.write_text(GOOD.replace(BODY, BODY * 3))
    go(window, places.PRINT)
    choose(window, path)
    run_until(lambda: window.printing.picture.state == picture.SHOWN)
    return window


def pixels(canvas):
    return bytes(canvas.image.constBits())


def test_a_practice_print_fills_in(really, monkeypatch):
    monkeypatch.setattr(picture, "FILL_EVERY", 100)
    panel = really.printing
    whole = pixels(panel.seen)
    press_print(really)
    run_until(lambda: pixels(panel.filling) != whole)           # all of it still to come
    empty, seen = pixels(panel.filling), set()
    at(panel, P.PRINTING)
    run_until(lambda: seen.add(pixels(panel.filling)) or len(seen - {empty, whole}) >= 2)
    assert ended(panel).kind == P.FINISHED


@pytest.mark.parametrize("how", ["stop", "close"])
def test_stop_and_closing_while_it_draws(really, how):
    panel = really.printing
    press_print(really)
    at(panel, P.PRINTING)
    panel.picture._asked = None
    panel.picture._ask()                                        # a whole new drawing
    if how == "stop":
        really.stop.click()
        assert ended(panel).kind == P.STOPPED
    else:
        really.close_without_asking()
        run_until(lambda: not really.isVisible(), 20)
    assert printer(really).nozzle.target == printer(really).bed.target == 0


STATES = ("ready", "waiting", "checking", "no picture", "refused", "printing", "ended")


@pytest.mark.parametrize("state", STATES)
def test_the_page_never_goes_to_and_fro(drawn, state):
    """The scrollbar takes room, and the picture's height decides whether there is one. So for
    each size of the window the picture may change its height once, and then all is still."""
    window, path, stand = drawn
    panel, canvas = window.printing, None
    if state == "refused":
        path.write_text(BAD)
    if state != "ready":
        choose(window, path)
    if state not in ("ready", "refused"):
        run_until(lambda: panel.picture._asked)
        canvas = panel.seen
    if state == "no picture":
        stand.draw(None)
        canvas = None
    elif state not in ("ready", "refused", "waiting"):
        stand.draw()
    if state in ("printing", "ended"):
        press_print(window)
        at(panel, P.PRINTING)
        canvas = panel.filling
    if state == "ended":
        window.stop.click()
        ended(panel)
        canvas = None
    if canvas is not None:
        assert canvas.isVisible()

    heights, moves = [], []
    for each in (panel, *panel.picture.canvases):
        def resized(event, each=each, before=each.resizeEvent):
            moves.append(each)
            if event.size().height() != event.oldSize().height() and each is canvas:
                heights.append(event.size().height())
            before(event)
        each.resizeEvent = resized

    def settle(width, height):
        window.resize(width, height)
        for _ in range(4):
            QApplication.processEvents()

    # Where it goes from small to big differs between screens, so look for that first.
    switch = picture.NARROW
    if canvas is not None:
        settle(1, 1)
        settle(window.width(), 1100)
        small = canvas.height()
        switch = window.width()
        while canvas.height() == small:
            switch += 1
            assert switch < 900
            settle(switch, 1100)
    widths, tall = range(switch - 5, switch + 41, 5), range(500, 1000, 24)
    wrong, bars = {}, set()
    for sizes in ([(w, h) for w in widths for h in tall], [(w, h) for h in tall for w in widths]):
        for size in (*sizes, *reversed(sizes)):         # up, and down again
            heights.clear()
            settle(*size)
            still = False
            for _ in range(8):                          # new words may move it once more
                moves.clear()
                QApplication.processEvents()
                still = still or not moves
            if len(heights) > 1 or not still:
                wrong[size] = len(heights)
            bars.add(window._scroll.verticalScrollBar().isVisible())
            if canvas is not None:
                assert canvas.width() >= canvas.height() / picture.HIGH - 1         # not cut off
    assert not wrong
    if canvas is not None:
        assert bars == {True, False}                    # or this has tried nothing


def test_no_empty_space_if_only_the_window_changes():
    """A scrollbar that goes away can give the picture just what a narrower window takes."""
    QApplication.instance() or QApplication([])
    holder = QWidget()
    canvas = picture.Canvas()
    canvas.setParent(holder)
    canvas.setFixedWidth(430)
    holder.resize(picture.NARROW + 5, 600)
    holder.show()
    QApplication.processEvents()
    assert canvas.height() == round(picture.ROOMY * picture.HIGH)
    holder.resize(picture.NARROW - 5, 600)
    QApplication.processEvents()
    assert canvas.height() == round(picture.SMALL * picture.HIGH) == canvas.picture_size().height()
