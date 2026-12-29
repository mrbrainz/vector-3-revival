"""The picture of the part: what is drawn, where, and that it never gets in the way."""
import math
import threading
import time
from array import array
from dataclasses import replace

import pytest
from app_helpers import run_until
from PySide6.QtCore import QCoreApplication, QEvent, QObject, QSize, qInstallMessageHandler
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication
from test_filecheck import CUBE, GOOD
from test_mid_air import POST, SUPPORT, part
from test_printjob import LONG, Running, boss, job_from, port  # noqa: F401
from test_start_and_end import FILE

from vector3 import preview as V
from vector3 import printjob as P
from vector3.filecheck import Part, check_file, check_lines

SIZE = QSize(400, 300)
COLOURS = V.Colours(QColor(255, 200, 0), QColor(120, 120, 120), QColor(225, 230, 240))


def lines_of(text):
    return check_lines(text.splitlines(keepends=True), "PLA").part


def huge(part, times):
    """The same lines over and over, numbered on, as a very big file would have."""
    each, lines = part.PER_LINE, array("f")
    last = part.lines[-each]
    for at in range(times):
        more = array("f", part.lines)
        for number in range(0, len(more), each):
            more[number] += at * last
        lines.extend(more)
    return replace(part, lines=lines)


@pytest.fixture(scope="module")
def cube():
    return check_file(CUBE, "PLA").part


@pytest.fixture
def preview():
    QApplication.instance() or QApplication([])
    made = V.Preview()
    made.pictures = []
    made.changed.connect(made.pictures.append)
    yield made
    made._artist.end()


def shown(preview, part, **options):
    before = len(preview.pictures)
    preview.show(part, options.get("size", SIZE), options.get("ratio", 1.0), COLOURS)
    run_until(lambda: len(preview.pictures) > before)
    return preview.pictures[-1]


def filled(preview, line):
    before = len(preview.pictures)
    preview.fill(line)
    run_until(lambda: len(preview.pictures) > before)
    return preview.pictures[-1]


def settle(seconds=0.3):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        QApplication.processEvents()
        time.sleep(0.005)


def spots(picture, wanted):
    """Where the picture has such a colour: (left, top, right, bottom), and how many."""
    found = [(x, y) for y in range(picture.height()) for x in range(picture.width())
             if picture.pixelColor(x, y).alpha() == 255 and wanted(picture.pixelColor(x, y))]
    if not found:
        return None, 0
    across, down = zip(*found)
    return (min(across), min(down), max(across), max(down)), len(found)


def yellow(colour):
    return colour.red() > 2 * colour.blue() + 60


def grey(colour):
    return colour.red() == colour.green() == colour.blue() and colour.red() <= 120


# ---- what is kept from the file ---------------------------------------------------
def test_the_check_is_the_same_and_keeps_the_lines(cube):
    result = check_file(CUBE, "PLA")
    assert len(result.part) == len(cube) > 13_000
    assert result == replace(result, part=None) and "part" not in repr(result)
    assert (cube.width, cube.depth) == (140, 140)


def test_nothing_to_draw():
    assert check_lines(["G28\n"], "PLA").part is None


def test_the_numbers_are_those_of_the_lines_that_are_sent(tmp_path):
    """The app adds and moves lines at the start: both sides count after that."""
    job = job_from(tmp_path, FILE)
    assert job.early
    commands = {step.line: step.command for step in job.steps if step.command}
    lines = job.check.part.lines
    numbers = lines[::Part.PER_LINE]
    feeding = [step.line for step in job.steps if step.feeds]
    assert list(numbers) == feeding
    assert all(f"X{x:g} " in commands[number] for number, x in
               zip(numbers, lines[3::Part.PER_LINE]))


# ---- the picture ------------------------------------------------------------------
@pytest.mark.parametrize("ratio", [1.0, 2.0])
def test_the_size_asked_for(preview, cube, ratio):
    picture = shown(preview, cube, ratio=ratio)
    assert (picture.width(), picture.height()) == (400 * ratio, 300 * ratio)
    assert picture.devicePixelRatio() == ratio
    assert picture.pixelColor(0, 0).alpha() == 0


def drawing_of(part, wide=400, high=300, front=False):
    QApplication.instance() or QApplication([])          # letters need one
    order = V._Order(1, part, wide, high, 1.0, COLOURS, V._front() if front else None)
    return V._Drawing(order, lambda: False)


def test_real_size_and_place():
    """A box of 10 x 10 x 20 mm at X100 Y40."""
    from test_mid_air import box
    drawing = drawing_of(lines_of(part([[("External perimeter", box(100, 40, 10, 10))]] * 100)))
    scale, across, down = (each / drawing._finer for each in (drawing._scale, drawing._across, drawing._down))
    corners = [V._flat(x, y, z) for x in (100, 110) for y in (40, 50) for z in (0, 20)]
    wanted = (across + scale * min(x for x, _ in corners), down + scale * min(y for _, y in corners),
              across + scale * max(x for x, _ in corners), down + scale * max(y for _, y in corners))
    where, _ = spots(drawing.picture(None), yellow)
    assert where == pytest.approx(wanted, abs=2.5)


def test_lit_from_above_and_not_mirrored(cube):
    """X counts to the right and Y away from us. Top brightest, front darker, right side darkest."""
    drawing = drawing_of(cube, 800, 600)
    picture = drawing.picture(None)
    xs, ys = cube.lines[1::cube.PER_LINE], cube.lines[2::cube.PER_LINE]
    solid = [at for at in range(len(cube)) if not cube.lines[at * cube.PER_LINE + 7]]
    left, right = min(xs[at] for at in solid), max(xs[at] for at in solid)
    front, back = min(ys[at] for at in solid), max(ys[at] for at in solid)
    assert right - left == pytest.approx(20, abs=1) == back - front

    def brightness(x, y, z):
        across, down = V._flat(x, y, z)
        return picture.pixelColor(round((drawing._across + drawing._scale * across) / drawing._finer),
                                  round((drawing._down + drawing._scale * down) / drawing._finer)).value()
    top = brightness(left + 2, front + 2, 20)           # beside the letters
    before = brightness(left + 2, front, 10)
    beside = brightness(right, back - 2, 10)
    assert top == 255 and top - 25 > before and before - 40 > beside


def test_walls_are_even_on_an_ordinary_screen_too():
    """At one dot a point, and small, each layer is thinner than a dot. Walls were speckled."""
    from test_mid_air import box
    drawing = drawing_of(lines_of(part([[("External perimeter", box(60, 40, 20, 20))]] * 100)), 300, 195)
    picture = drawing.picture(None)
    for corner, along in (((60, 40), (1, 0)), ((80, 40), (0, 1))):          # front, right side
        seen = set()
        for at in range(4, 17):
            for z in range(4, 17):
                across, down = V._flat(corner[0] + at * along[0], corner[1] + at * along[1], z)
                seen.add(picture.pixelColor(
                    round((drawing._across + drawing._scale * across) / drawing._finer),
                    round((drawing._down + drawing._scale * down) / drawing._finer)).value())
        assert max(seen) - min(seen) < 15


def test_the_bed_and_the_part_fill_the_picture(cube):
    from test_mid_air import box
    tall = lines_of(part([[("External perimeter", box(60, 60, 10, 10))]] * 550))
    for made, wide, high in ((cube, 480, 300), (tall, 480, 300), (cube, 200, 400)):
        picture = drawing_of(made, wide, high, front=True).picture(None)
        (left, top, right, bottom), _ = spots(picture, lambda colour: True)
        assert min(left, top, wide - right, high - bottom) >= 1         # nothing is cut off
        assert right - left > 0.95 * wide or bottom - top > 0.95 * high
    assert spots(drawing_of(cube, 480, 300).picture(None), lambda colour: True)[0][2] > 460


def test_front_is_written_in_front_of_the_bed(preview, cube):
    bare = drawing_of(cube).picture(None)
    written = shown(preview, cube)
    new = [(x, y) for x in range(400) for y in range(300)
           if written.pixelColor(x, y) != bare.pixelColor(x, y)]
    assert len(new) > 50
    assert all(bare.pixelColor(x, y).alpha() == 0 for x, y in new)      # not on the bed or the part


def test_what_is_to_come_shows_in_front_of_what_is_there():
    """A small wall that will stand at the front of a finished plate, as the door's clip does."""
    from test_mid_air import box
    plate = [("Solid infill", [(x, 40 + y / 4) for y in range(160) for x in ((40, 80), (80, 40))[y % 2]])]
    made = lines_of(part([plate] * 5 + [[("External perimeter", box(50, 40, 20, 0.4))]] * 50))
    drawing, each = drawing_of(made), made.PER_LINE
    done = next(made.lines[at * each] for at in range(len(made)) if made.lines[at * each + 5] > 1.05) - 1
    across, down = V._flat(60, 40, 5)
    spot = [round((start + drawing._scale * value) / drawing._finer)
            for start, value in ((drawing._across, across), (drawing._down, down))]
    there, coming = drawing_of(made).picture(math.inf), drawing.picture(done)
    beside = V._flat(75, 40, 5)
    plain = coming.pixelColor(round((drawing._across + drawing._scale * beside[0]) / drawing._finer),
                              round((drawing._down + drawing._scale * beside[1]) / drawing._finer)).value()
    assert there.pixelColor(*spot).value() < coming.pixelColor(*spot).value() < plain


def test_part_yellow_and_the_rest_grey(preview):
    picture = shown(preview, lines_of(part([[*POST, SUPPORT]] * 20)))
    (part_left, *_), many = spots(picture, yellow)
    (support_left, *_), greys = spots(picture, grey)
    assert many > 50 and greys > 50


def test_a_file_without_line_types_still_draws(preview):
    bare = "\n".join(line.partition(";")[0] for line in GOOD.splitlines())
    _, many = spots(shown(preview, lines_of(bare)), yellow)
    assert many > 10


def test_a_spiral_vase_has_a_closed_wall(preview):
    """It climbs all the time, so no two lines have the same height."""
    around = [(70 + 15 * math.cos(at / 6), 70 + 15 * math.sin(at / 6)) for at in range(38 * 60)]
    text = part([[("External perimeter", [(85, 70), (85, 70.1)])]])
    climb = "".join(f"G1 X{x:.3f} Y{y:.3f} Z{0.2 + at / 38 * 0.2:.3f} E{4 + at / 10:.2f} F900\n"
                    for at, (x, y) in enumerate(around))
    text = text.replace("G1 Z5.2 F150\n", climb + "G1 Z30 F150\n")
    made = lines_of(text)
    assert len(made) > 2000
    drawing = drawing_of(made)
    picture = drawing.picture(None)
    across, down = V._flat(70 + 15 * math.sin(V.TURNED), 70 - 15 * math.cos(V.TURNED), 6)
    x, y = (round((start + drawing._scale * value) / drawing._finer)
            for start, value in ((drawing._across, across), (drawing._down, down)))
    column = [picture.pixelColor(x, y + up) for up in range(-8, 9)]
    print([colour.value() for colour in column])
    assert all(yellow(colour) and colour.alpha() == 255 for colour in column)
    assert max(colour.value() for colour in column) < 235       # a wall, not many bright tops


def test_filling_up(preview, cube):
    whole = shown(preview, cube)
    _, everything = spots(whole, yellow)
    _, none = spots(filled(preview, 0), yellow)
    middle = cube.lines[len(cube) // 2 * cube.PER_LINE]
    where, half = spots(filled(preview, middle), yellow)
    assert none == 0 < half < everything and where[1] > spots(whole, yellow)[0][1]
    last = cube.lines[-cube.PER_LINE]
    assert spots(filled(preview, last), yellow)[1] == everything
    assert spots(filled(preview, middle), yellow)[1] == half        # back again, as in a new print
    assert filled(preview, None) == whole


def test_step_by_step_is_the_same_as_at_once(preview, cube):
    shown(preview, cube)
    last = int(cube.lines[-cube.PER_LINE])
    for line in range(0, last // 2, last // 20):
        filled(preview, line)
    by_steps = filled(preview, last // 2)
    preview.clear()
    shown(preview, cube)
    assert filled(preview, last // 2) == by_steps


def test_the_fill_point_stays_for_the_same_part_only(preview, cube):
    shown(preview, cube)
    filled(preview, 0)
    assert spots(shown(preview, cube, size=QSize(300, 300)), yellow)[1] == 0
    assert spots(shown(preview, replace(cube)), yellow)[1] > 0


# ---- it never gets in the way ------------------------------------------------------
def test_only_the_newest_arrives(preview, cube):
    big = huge(cube, 10)
    preview.show(big, SIZE, 1.0, COLOURS)
    settle(0.05)
    for wide in range(200, 260, 10):
        preview.show(cube, QSize(wide, 200), 1.0, COLOURS)
    run_until(lambda: preview.pictures)
    settle()
    assert [picture.width() for picture in preview.pictures] == [250]


def test_nothing_arrives_after_clear(preview, cube):
    preview.fill(5), preview.clear()                    # nothing shown yet
    preview.show(huge(cube, 5), SIZE, 1.0, COLOURS)
    settle(0.05)
    preview.clear(), preview.fill(7)
    settle()
    assert preview.pictures == []


def test_no_picture(preview, cube, monkeypatch):
    assert shown(preview, None) is None
    preview.fill(3)
    assert shown(preview, cube, size=QSize(0, 0)) is None
    with monkeypatch.context() as broken:
        broken.setattr(V, "_layers", lambda *_: 1 / 0)
        assert shown(preview, cube) is None
    monkeypatch.setattr(V, "TOO_LONG", 0.0)
    assert shown(preview, replace(cube)) is None
    monkeypatch.undo()
    assert shown(preview, replace(cube)) is not None    # and it still works afterwards


def test_a_fill_that_fails_sends_nothing(preview, cube, monkeypatch):
    shown(preview, cube)
    monkeypatch.setattr(V._Drawing, "picture", lambda *_: 1 / 0)
    preview.fill(100)
    settle()
    assert len(preview.pictures) == 1


@pytest.mark.parametrize("how", ["quit", "deleted"])
def test_closing_does_not_wait_for_it(cube, how):
    app = QApplication.instance() or QApplication([])
    preview, pictures = V.Preview(), []
    preview.changed.connect(pictures.append)
    preview.show(huge(cube, 40), SIZE, 1.0, COLOURS)
    settle(0.05)
    thread, began = preview._artist._thread, time.monotonic()
    if how == "quit":
        app.aboutToQuit.emit()
    else:
        preview.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        del preview
    assert time.monotonic() - began < V.GOODBYE + 0.1
    thread.join(2)
    assert not thread.is_alive()
    settle(0.1)
    assert pictures == [] and thread.daemon


def test_deleting_it_again_and_again_while_it_draws(cube):
    """The drawing thread once reached for a window that was just being deleted: a crash."""
    app = QApplication.instance() or QApplication([])
    for at in range(60):
        parent = QObject()
        preview = V.Preview(parent)
        preview.changed.connect(lambda picture: None)
        preview.show(cube, QSize(100, 80), 1.0, COLOURS)
        time.sleep(at % 12 / 100)               # so that some are just ready
        preview.fill(500)
        app.processEvents()
        parent.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        del parent, preview
        app.processEvents()


def test_others_get_their_turn_while_it_draws(cube):
    """time.sleep(0) looked polite, but the others hardly ever got a turn."""
    big, turns, drawn = huge(cube, 40), [], threading.Event()

    def draw():
        drawing_of(big)
        drawn.set()
    drawing_of(cube)
    thread, began = threading.Thread(target=draw), time.monotonic()
    thread.start()
    while not drawn.is_set():
        time.sleep(0.001)
        turns.append(time.monotonic())
    thread.join()
    waits = [b - a for a, b in zip([began, *turns], turns)]
    lost, whole = sum(wait for wait in waits if wait > 0.05), turns[-1] - began
    print(f"{len(turns)} turns in {whole:.1f} s, long waits {lost:.2f} s, longest {max(waits):.3f} s")
    assert lost < 0.3 * whole               # it was more than half


@pytest.fixture
def qt_says():
    """What Qt grumbles about, as far as it is about painting. It can come before a crash."""
    said = []
    before = qInstallMessageHandler(lambda kind, where, text: "aint" in text and said.append(text))
    yield said
    qInstallMessageHandler(before)


@pytest.mark.parametrize("problem", [V._Stale, TimeoutError])
def test_a_drawing_that_is_dropped_half_way_lets_go_of_its_pictures(cube, qt_says, problem):
    """Wherever it is dropped. A new size, or light and dark, during a print does that."""
    drawing, stop_at = drawing_of(cube, 100, 65), [math.inf]
    steps = []

    def breathe():
        steps.append(1)
        if len(steps) > stop_at[0]:
            raise problem
    drawing._breathe = breathe
    drawing.picture(cube.lines[-cube.PER_LINE] * 3 / 4)
    whole = len(steps)
    assert whole > 20
    for stop in (0, 1, whole // 2, whole - 1):
        drawing._printed, drawing._done = drawing._blank(), 0
        steps.clear()
        stop_at[0] = stop
        with pytest.raises(problem):
            drawing.picture(cube.lines[-cube.PER_LINE] * 3 / 4)
    assert qt_says == []


def test_nothing_that_paints_is_left_open(cube, qt_says, monkeypatch):
    """Whatever goes wrong: each painting call fails in turn, once."""
    QApplication.instance() or QApplication([])
    order = V._Order(1, cube, 100, 65, 1.0, COLOURS, V._front())
    calls = "drawPolygon", "drawLine", "fillPath", "drawLines", "drawImage"
    for name in calls:
        with monkeypatch.context() as broken:
            class Painter(V.QPainter):
                pass
            setattr(Painter, name, lambda *_: 1 / 0)
            broken.setattr(V, "QPainter", Painter)
            with pytest.raises(ZeroDivisionError):
                V._Drawing(order, lambda: False).picture(None)
    assert qt_says == []


def test_new_sizes_all_the_time_during_a_print(preview, cube, qt_says):
    preview.show(cube, SIZE, 2.0, COLOURS)
    preview.fill(int(cube.lines[-cube.PER_LINE]) * 3 // 4)
    for at in range(60):
        preview.show(cube, QSize(300 + at, 200 + at), 2.0, COLOURS)
        settle(at % 12 / 100)
    assert qt_says == []


def test_a_very_big_file(preview, cube):
    big = huge(cube, 40)
    assert len(big) > 520_000
    began, slowest = time.monotonic(), 0.0
    preview.show(big, SIZE, 2.0, COLOURS)
    while not preview.pictures:
        before = time.monotonic()
        QApplication.processEvents()
        time.sleep(0.001)
        slowest = max(slowest, time.monotonic() - before)
        assert before - began < 20
    assert preview.pictures[0] is not None
    assert slowest < 0.5                                # the window stays alive meanwhile


# ---- beside a print ----------------------------------------------------------------
def test_progress_says_which_line_was_sent(tmp_path, port, boss):  # noqa: F811
    job = job_from(tmp_path, FILE)
    running = Running(boss, job)
    assert running.wait().kind == P.FINISHED
    sent = [news.line for news in running.news]
    last_plastic = max(step.line for step in job.steps if step.feeds)
    assert sent[0] == 0 and sent == sorted(sent) and sent[-1] >= last_plastic


def test_stop_is_as_quick_while_a_very_big_file_is_drawn(tmp_path, port, boss, preview, cube):  # noqa: F811
    from test_printjob import END, START, wait_for
    job = job_from(tmp_path, START + LONG + END)

    def seconds_to_stop():
        running = Running(boss, job)
        wait_for(lambda: running.phase() == P.PRINTING)
        began = time.monotonic()
        result = boss.stop()
        took = time.monotonic() - began
        assert result.heaters_off and running.wait().kind == P.STOPPED
        assert port.printer.nozzle.target == port.printer.bed.target == 0
        boss.carry_on()
        return took
    alone = seconds_to_stop()
    big, busy = huge(cube, 40), threading.Event()

    def keep_drawing():
        while not busy.is_set():
            preview._artist.ask(V._Order(1, replace(big), 800, 600, 2.0, COLOURS))
            busy.wait(1.0)
    drawing = threading.Thread(target=keep_drawing)
    drawing.start()
    try:
        time.sleep(0.2)
        assert preview._artist._thread.is_alive()
        beside = seconds_to_stop()
    finally:
        busy.set()
        drawing.join()
    print(f"stop took {alone:.2f} s alone, {beside:.2f} s while drawing")
    assert beside < alone + 0.5
