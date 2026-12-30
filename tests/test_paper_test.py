"""The guided paper test: the steps on their own, then whole runs in the window."""
import random
import threading
import time

import pytest
from app_helpers import go, heat, meddle, printer, run_until
from test_bed_height import files  # noqa: F401  (temporary copies of everything saved)

from vector3 import bed_height, fake_printer, last_in, moves, paper_test, places
from vector3 import link as L
from vector3.gate import Limits
from vector3.paper_test import (BIGGEST_STEP, DRAGS, LOOSE, MOST_SHEETS, PENCIL, POINTS, STUCK, GiveUp,
                                PointSearch, Result)


# ---- the steps -------------------------------------------------------------
def feel(clear, sheets):
    """What a person would say. `clear` is the gap less one sheet of paper."""
    room = clear - (sheets - 1) * 0.1
    return DRAGS if abs(room) <= 0.051 else LOOSE if room > 0 else STUCK


@pytest.mark.parametrize("start", [1.5, 2.0, 4.5])
def test_finds_any_height_in_small_steps(start):
    """`true` is where one sheet drags, against where the app expects it (0)."""
    for hundredths in range(-40, 450, 3):
        true = hundredths / 100
        search, answers = PointSearch(start, 0.0, 0.0), 0
        while search.found is None:
            before = search.gap
            search.answer(feel(before - true, search.sheets))
            assert before - search.gap <= BIGGEST_STEP + 1e-6
            assert search.gap >= 0
            # Once above the paper, no step goes far past it.
            assert search.gap >= true - BIGGEST_STEP or before < true - BIGGEST_STEP
            answers += 1
            assert answers < 25
        assert search.found == pytest.approx(true, abs=0.11)


def test_gives_up_when_the_bed_is_far_too_low_or_stuck():
    for true, words in ((-0.8, "sheets are loose"), (30, "still stuck")):
        search = PointSearch(2.0, 0.0, 0.0)
        with pytest.raises(GiveUp, match=words):
            for _ in range(40):
                search.answer(feel(search.gap - true, search.sheets))
        assert search.sheets <= MOST_SHEETS and search.gap >= 0


def test_random_answers_never_make_a_big_step():
    dice = random.Random(1)
    for _ in range(3000):
        search = PointSearch(dice.choice((2.0, 5.0)), dice.choice((0.0, 0.3, 1.2)), 0.0)
        for _ in range(60):
            before, stuck = search.gap, search._stuck
            word = dice.choice((LOOSE, LOOSE, STUCK))
            try:
                search.answer(word)
            except GiveUp:
                break
            assert search.gap >= max(0, before - BIGGEST_STEP) - 1e-6
            if word == LOOSE and stuck is not None and stuck < before:
                assert search.gap > stuck           # never back up to where it stuck
            if search.found is not None:
                break


# ---- whole runs ------------------------------------------------------------
TILT = (0.0, 0.05, -0.05, -0.1)     # mm further away, at each point


class Person:
    """Presses the buttons, going by where the pretend bed really is."""

    def __init__(self, window, tilt=TILT):
        self.window, self.panel, self.tilt = window, window.paper_test, tilt
        self.lowest, self.answers = [99.0] * len(POINTS), 0
        self.panel.settle_seconds = 0       # what it is for has tests of its own
        self.reads_on = True                # turns the cards up to the one with the answers
        go(window, places.BED)

    def settle(self):
        worker = self.window.worker
        run_until(lambda: not self.panel._moving and not worker._doing and not worker._jobs
                  and not self.panel._doing, limit=30)
        while self.reads_on and self.panel.next.isVisible():
            card = self.panel._card
            self.panel.next.click()
            assert self.panel._card == card + 1 and self.panel.next.isVisible() == self.panel._on_step

    def press(self, name):
        button = self.panel.buttons[name][1]
        assert button.isVisible() and button.isEnabled(), name
        button.click()
        self.settle()

    def clear(self):
        return printer(self.window).actual["Z"] - 0.1 + self.tilt[self.panel._run.point]

    def step(self):
        self.answers += 1
        if self.panel.page == "pencil":
            self.press("pencil_fits" if self.clear() + 0.1 >= PENCIL else "pencil_stuck")
        else:
            at = self.panel._run.point
            self.lowest[at] = min(self.lowest[at], self.clear())
            self.press({LOOSE: "loose", DRAGS: "drags", STUCK: "stuck"}[
                feel(self.clear(), self.panel._run.sheets)])

    def pencil_fits(self):
        """The bed may come up in several stages: see BedRun._look()."""
        while self.panel.page == "pencil":
            self.press("pencil_fits")

    def until(self, page):
        while self.panel.page != page:
            assert self.panel.running and self.answers < 90, self.panel.text.text()
            self.step()

    def run(self):
        self.press("start")
        self.until("review")
        return self.panel._run.result


@pytest.fixture
def connected_person(files, connected):  # noqa: F811
    connected.connection.port.speed = 200
    run_until(lambda: connected.paper_test.buttons["start"][1].isEnabled())
    return Person(connected)


@pytest.fixture
def person(connected_person):
    return connected_person


@pytest.fixture
def for_real(monkeypatch):
    """The panel treats the pretend printer as the real one when saving."""
    monkeypatch.setattr("vector3.panels.paper_test.ports.is_real", lambda port: True)


def nothing_saved(files):  # noqa: F811
    """No height, for real or in practice. Which plastic was last in is kept in the same practice folder."""
    practice = {each.name for each in bed_height.PRACTICE.glob("*")} - {last_in.PRACTICE.name}
    return (not bed_height.height_file().exists() and not practice
            and not files.exists() and Limits().z_bottom == 134.1)


def safe(window):
    fake = printer(window)
    return fake.nozzle.target == 0 and fake.bed.target == 0 and fake.bed_crash_mm == 0


def safe_heat(window):
    fake = printer(window)
    return fake.nozzle.target == 0 and fake.bed.target == 0


def test_full_run_saves_a_height_everywhere(person, files, for_real):  # noqa: F811
    window, fake = person.window, printer(person.window)
    result = person.run()
    # One sheet drags 0.1 mm short of touching: 134.0, less the tilt.
    assert result.heights == pytest.approx([134.0 + t for t in TILT], abs=0.06)
    assert result.height == pytest.approx(133.97, abs=0.06)
    assert nothing_saved(files)                     # shown first, saved only when agreed
    text = window.paper_test.text.text()
    assert "front left" in text and "134.10 mm" in text and "already sliced" in text
    assert fake.actual["Z"] == fake_printer.BED_BOTTOM and not fake.motors_on
    person.press("save")
    limits = window.worker.limits
    assert limits.z_bottom == Limits().z_bottom == bed_height.in_profile() == result.height
    assert "still use the height in the file" in window.paper_test.text.text()
    assert "Set up PrusaSlicer" in window.paper_test.text.text()
    assert safe(window) and min(person.lowest) > -0.06
    heated = [c for c in fake.executed if c[:4] in ("M104", "M109", "M140", "M190") and " S0" not in c]
    assert not heated
    # Bed moves near the nozzle are all slow.
    assert all(c.endswith("F150") for c in fake.executed if c.startswith("G1 Z"))
    # Moving again needs homing, and then uses the new height.
    assert not window.bed.raise_.isEnabled()
    window.bed.find.click()
    person.settle()
    assert window.worker.link.gate.state.offset[2] == pytest.approx(result.height - 120)


def test_practice_is_kept_apart(person, files):  # noqa: F811
    result = person.run()
    assert "practice" in person.panel.text.text()
    person.press("save")
    assert "Practice finished" in person.panel.text.text()
    assert (bed_height.PRACTICE / "measured_height.toml").exists()
    assert not bed_height.height_file().exists() and not files.exists()
    assert person.window.worker.limits.z_bottom == Limits().z_bottom == 134.1 != result.height


def test_do_not_save(person, files):  # noqa: F811
    person.run()
    person.press("discard")
    assert nothing_saved(files) and person.panel.page == "start"


@pytest.mark.parametrize("bottom", [131.5, 133.0, 134.45])
def test_wrong_remembered_height(person, files, for_real, monkeypatch, bottom):  # noqa: F811
    """The bed is really 2.6 or 1.1 mm higher, or 0.35 mm lower, than remembered."""
    monkeypatch.setattr(fake_printer, "BED_BOTTOM", bottom)
    person.tilt = (0, 0, 0, 0)
    result = person.run()
    assert result.height == pytest.approx(bottom - 0.1, abs=0.06)
    assert min(person.lowest) >= -BIGGEST_STEP
    assert printer(person.window).bed_crash_mm <= BIGGEST_STEP - 0.1 + 0.01
    person.press("save")
    assert Limits().z_bottom == bed_height.in_profile() == result.height


def test_bed_much_lower_is_never_saved(person, files, monkeypatch):  # noqa: F811
    monkeypatch.setattr(fake_printer, "BED_BOTTOM", 135.5)
    person.tilt = (0, 0, 0, 0)
    person.press("start")
    with pytest.raises(AssertionError, match="sheets are loose"):
        person.until("review")
    person.settle()
    assert nothing_saved(files) and safe(person.window)
    assert printer(person.window).actual["Z"] == 135.5          # out of the way again


def test_a_slip_on_the_way_up_is_caught(person, files):  # noqa: F811
    """Slipping makes the bed seem lower. Homing before the last point shows it."""
    person.tilt = (0, 0, 0, 0)
    person.press("start")
    printer(person.window).slip_z(0.4)
    person.until("review")
    result = person.panel._run.result
    assert not result.can_save and not person.panel.buttons["save"][1].isEnabled()
    assert "slipped" in person.panel.text.text() and safe(person.window)
    job = person.panel._claim.submit(lambda p: paper_test.save(p, result, True))
    run_until(job.done)
    assert isinstance(job.exception(), GiveUp) and nothing_saved(files)


def test_repeated_and_queued_presses_count_once(person):
    person.press("start")
    person.pencil_fits()
    window, loose = person.window, person.panel.buttons["loose"][1]
    before = printer(window).actual["Z"]
    window.connection.port.speed = 2
    for _ in range(5):
        loose.click()                   # disabled after the first
        person.panel._loose()           # even if a press got past that
    window.connection.port.speed = 200
    person.settle()
    assert before - printer(window).actual["Z"] == pytest.approx(BIGGEST_STEP)
    # A job that was somehow sent twice finds the bed elsewhere, or asks again: one step each.
    run = person.panel._run
    jobs = [person.panel._claim.submit(lambda p: run.pencil(p, True)) for _ in range(3)]
    run_until(lambda: all(j.done() for j in jobs))
    assert all(isinstance(j.exception(), paper_test.Interrupted) for j in jobs)
    assert before - printer(window).actual["Z"] == pytest.approx(BIGGEST_STEP)


def test_hood_up_loses_no_answer_and_moves_nothing(person):
    person.press("start")
    person.pencil_fits()
    fake, before = printer(person.window), printer(person.window).actual["Z"]
    fake.hood_up()
    person.panel.buttons["loose"][1].click()
    person.settle()
    assert "hood" in person.panel.status.text() and person.panel.page == "paper"
    run_until(lambda: not person.panel.buttons["loose"][1].isEnabled())
    fake.close_hood()
    run_until(lambda: person.panel.buttons["loose"][1].isEnabled())
    assert fake.actual["Z"] == before
    person.press("loose")
    assert before - fake.actual["Z"] == pytest.approx(BIGGEST_STEP)


def test_moving_the_bed_elsewhere_ends_the_test(person, files):  # noqa: F811
    person.press("start")
    assert not person.window.bed.lower.isEnabled()
    moves.move_bed(person.window.worker.supervisor, 20)     # past the worker
    person.settle()
    person.press("pencil_fits")
    assert "moved by something else" in person.panel.text.text() and not person.panel.running
    assert nothing_saved(files) and safe(person.window)


def test_heat_during_the_test_is_turned_off(person, files):  # noqa: F811
    person.press("start")
    meddle(person.window, "M104 S190")
    person.press("pencil_fits")
    assert "heater" in person.panel.text.text() and not person.panel.running
    assert safe(person.window) and nothing_saved(files)


def test_will_not_start_while_hot(person):
    heat(person.window, "M140 S50")
    run_until(lambda: not person.panel.buttons["start"][1].isEnabled())
    assert "heaters off" in person.panel.status.text()


def test_end_the_test_puts_everything_away(person, files):  # noqa: F811
    person.press("start")
    person.press("pencil_fits")
    person.panel.leave.click()
    person.settle()
    fake = printer(person.window)
    assert fake.actual["Z"] == fake_printer.BED_BOTTOM and not fake.motors_on
    assert fake.executed[-1] in ("M84", "M105") and safe(person.window) and nothing_saved(files)
    assert person.panel.page == "start" and person.panel.buttons["start"][1].isEnabled()


def go_to(person, step):
    """Leaves the run in the middle of, or waiting at, each kind of step."""
    if step == "starting":
        person.window.connection.port.speed = 5
        person.panel.buttons["start"][1].click()
        run_until(lambda: printer(person.window).motors_on)
        return
    person.press("start")
    if step == "pencil":
        return
    if step == "rising":
        person.window.connection.port.speed = 2
        person.panel.buttons["pencil_fits"][1].click()
        begin = printer(person.window).actual["Z"]
        run_until(lambda: printer(person.window).actual["Z"] < begin - 0.5)
        return
    person.until("paper" if step == "paper" else "review")


@pytest.mark.parametrize("step", ["starting", "pencil", "rising", "paper", "review"])
def test_stop_at_every_step(person, files, for_real, step):  # noqa: F811
    go_to(person, step)
    window = person.window
    window.stop.click()
    window.connection.port.speed = 200
    run_until(lambda: window.halted.isVisible() and not window.worker._doing, limit=30)
    assert not person.panel.running and "Nothing was saved" in person.panel.text.text()
    assert safe(window) and nothing_saved(files)
    where = printer(window).actual["Z"]
    assert not person.panel.buttons["start"][1].isEnabled()
    window.halted.button.click()
    run_until(lambda: person.panel.buttons["start"][1].isEnabled(), limit=20)
    assert printer(window).actual["Z"] == where             # nothing left over runs
    assert nothing_saved(files)


@pytest.mark.parametrize("step", ["starting", "rising", "paper", "review"])
def test_closing_at_every_step(person, files, for_real, step):  # noqa: F811
    go_to(person, step)
    window = person.window
    window.close()
    window.connection.port.speed = 200
    run_until(lambda: not window.isVisible(), limit=30)
    assert safe(window) and nothing_saved(files)


def test_cable_pulled_out(person, files):  # noqa: F811
    person.press("start")
    person.window.connection.port.unplug()
    run_until(lambda: not person.panel.running)
    assert "disconnected" in person.panel.text.text() and nothing_saved(files)


def test_stop_while_saving_tells_the_truth(person, files, for_real, monkeypatch):  # noqa: F811
    person.run()
    go, real = threading.Event(), bed_height.save

    def slow(*args):
        go.wait(10)
        real(*args)
    monkeypatch.setattr(bed_height, "save", slow)
    person.panel.buttons["save"][1].click()
    run_until(lambda: person.window.worker._doing == "Saving the height")
    time.sleep(0.05)
    person.window.stop.click()
    run_until(lambda: person.window.halted.isVisible(), limit=20)
    go.set()
    run_until(lambda: not person.panel.running)
    assert person.panel.text.text().startswith("Saved")
    assert Limits().z_bottom == bed_height.in_profile() != 134.1


def test_profile_that_could_not_be_written_is_offered_again(person, files, for_real,  # noqa: F811
                                                            monkeypatch):
    result = person.run()
    real = bed_height._write

    def full(path, text):
        if path == bed_height.PROFILE:
            raise OSError("No space left on device")
        real(path, text)
    monkeypatch.setattr(bed_height, "_write", full)
    person.press("save")
    assert "slicer profile is missing" in person.panel.text.text()
    assert "No space left" in person.panel.text.text()
    # The gate already uses what is saved, as it would after starting the app again.
    assert person.window.worker.limits.z_bottom == Limits().z_bottom == result.height
    monkeypatch.setattr(bed_height, "_write", real)
    person.press("repair")
    assert bed_height.in_profile() == result.height
    assert not person.panel.buttons["repair"][1].isVisible()


def test_result_judges_how_even_the_bed_is():
    assert Result((134.1, 134.1, 134.1, 134.4), 134.25, 134.1).can_save
    assert not Result((134.1, 134.1, 134.1, 134.5), 134.3, 134.1).can_save


# ---- a printer that was never measured (B49) --------------------------------
@pytest.mark.parametrize("bottom", [129.1, 125.0, 120.0])
def test_first_move_stays_clear_of_a_nozzle_much_closer_than_the_guess(person, files, for_real,  # noqa: F811
                                                                     monkeypatch, bottom):
    monkeypatch.setattr(fake_printer, "BED_BOTTOM", bottom)
    person.tilt = (0.1, 0.1, 0.1, 0.1)          # the paper drags at exactly `bottom`
    fake = printer(person.window)
    person.press("start")
    assert person.panel.page == "pencil" and fake.actual["Z"] > PENCIL      # before anybody looked
    assert "not been measured" in person.panel.text.text()
    while person.panel.page == "pencil":
        person.step()
    assert fake.bed_crash_mm == 0               # still at least one sheet away
    if bottom < 129:                            # said at the first point, not after all four
        with pytest.raises(AssertionError, match=rf"Front left: The bed height comes out at {bottom - 0.1:.0f}"
                                                 r"[\d.]+ mm. The app can only use 129.1 to 135.1 mm"):
            person.until("review")
        person.settle()
        assert person.lowest[1:] == [99.0] * 3 and fake.bed_crash_mm <= BIGGEST_STEP
        assert nothing_saved(files) and safe_heat(person.window) and fake.actual["Z"] == bottom
        return
    person.until("review")
    result = person.panel._run.result
    # A small step that went too far makes the pretend bed slip by as much.
    assert result.heights == pytest.approx([bottom] * 4, abs=0.11)
    assert fake.bed_crash_mm <= BIGGEST_STEP    # one small step, with somebody feeling the paper
    assert result.can_save == (result.height >= 129.1)
    if result.can_save:
        person.press("save")
        assert Limits().z_bottom == result.height and Limits().measured
    else:
        assert "can only use 129.1 to 135.1 mm" in person.panel.text.text()


def test_only_the_first_point_comes_up_in_stages(person):
    person.press("start")
    fits = [0] * len(POINTS)
    while person.panel.page != "review":
        fits[person.panel._run.point] += person.panel.page == "pencil"
        person.step()
    assert fits == [3, 1, 1, 1]


def test_a_measured_printer_goes_as_before(files, window):  # noqa: F811
    bed_height.save(134.1, 134.1)
    window.connection.button.click()
    window.connection.port.speed = 200
    run_until(lambda: window.paper_test.buttons["start"][1].isEnabled())
    person, fake = Person(window), printer(window)
    person.press("start")
    assert fake.actual["Z"] == pytest.approx(8.5) and "not been measured" not in person.panel.text.text()
    person.press("pencil_fits")
    assert person.panel.page == "paper" and fake.actual["Z"] == pytest.approx(1.5)


def test_nothing_else_may_come_close_during_the_test(person):
    person.press("start")
    person.pencil_fits()
    fake = printer(person.window)
    before = fake.actual["Z"]
    with pytest.raises(moves.Refused, match="paper test first"):
        moves.move_bed(person.window.worker.supervisor, 1)
    assert fake.actual["Z"] == before


# ---- one point again (B44) ---------------------------------------------------
BAD = (0.0, -0.8, 0.0, 0.0)         # something lay under the nozzle at the front right


def to_bad_review(person):
    """All four points, with the second one wrong. Then everything feels as it should."""
    person.tilt = BAD
    result = person.run()
    assert not result.can_save and result.oddest_first[0] == 1
    assert person.panel.buttons["again_1"][1].text() == "Front right (the odd one out)"
    person.tilt, person.answers = (0, 0, 0, 0), 0
    return result


@pytest.fixture(params=["measured", "never measured"])
def either(request, files, window):  # noqa: F811
    """The pretend printer, with a height already or without one."""
    if request.param == "measured":
        bed_height.save(134.1, 134.1)
    window.connection.button.click()
    window.connection.port.speed = 200
    run_until(lambda: window.paper_test.buttons["start"][1].isEnabled())
    return Person(window)


def test_one_bad_point_is_measured_again_and_the_height_saved(either, files, for_real,  # noqa: F811
                                                              monkeypatch):
    person, fake, measured = either, printer(either.window), either.window.worker.limits.measured
    old = to_bad_review(person)
    real, sideways = moves.move_head, []
    monkeypatch.setattr(moves, "move_head",
                        lambda p, x, y: (sideways.append((fake.actual["Z"], x, y)), real(p, x, y)))
    since = len(fake.executed)
    person.press("again_1")
    ran = [c for c in fake.executed[since:] if c != "M105"]
    assert [c for c in ran if c.startswith("G28")] == ["G28 Z", "G28 X Y"]
    assert sideways == [(fake_printer.BED_BOTTOM, *POINTS[1][1:])]      # with the bed at the bottom
    panel, run = person.panel, person.panel._run
    assert panel.page == "pencil" and panel.where.text() == "Measuring again: front right"
    assert fake.actual["Z"] > (8 if measured else 20)
    assert run.result is None and not panel.buttons["save"][1].isVisible()
    panel._save()                                                       # a press that got past that
    looks = 0
    while panel.page == "pencil":
        looks += 1
        person.step()
    assert looks == (1 if measured else 3)
    person.until("review")
    new = run.result
    assert new.can_save and new.heights[1] == pytest.approx(134.0, abs=0.06)
    assert new.heights[0] == old.heights[0] and new.heights[2:] == old.heights[2:]
    assert new.height == pytest.approx((max(new.heights) + min(new.heights)) / 2, abs=0.006)
    assert fake.actual["Z"] == fake_printer.BED_BOTTOM and not fake.motors_on
    assert safe(person.window) and min(person.lowest) > -BIGGEST_STEP
    person.press("save")
    assert Limits().z_bottom == bed_height.in_profile() == new.height


def test_still_not_agreeing_cannot_be_saved(person, files):  # noqa: F811
    to_bad_review(person)
    person.tilt = BAD
    person.press("again_1")
    person.until("review")
    assert not person.panel._run.result.can_save and not person.panel.buttons["save"][1].isEnabled()
    person.tilt = (0, 0, 0, 0)
    person.press("again_3")                     # another point, which was right: no help
    person.until("review")
    assert not person.panel._run.result.can_save and nothing_saved(files)
    person.press("again_1")                     # and as often as wanted
    person.until("review")
    assert person.panel._run.result.can_save and nothing_saved(files)


@pytest.mark.parametrize("how", ["stop", "leave", "cable", "moved", "heat", "stuck"])
@pytest.mark.parametrize("step", ["pencil", "paper"])
def test_half_a_measurement_leaves_nothing_to_save(person, files, how, step):  # noqa: F811
    to_bad_review(person)
    window, panel, run = person.window, person.panel, person.panel._run
    fake = printer(window)
    person.press("again_1")
    person.until(step)
    if how == "stop":
        window.stop.click()
        run_until(lambda: window.halted.isVisible() and not window.worker._doing, limit=30)
    elif how == "leave":
        panel.leave.click()
        person.settle()
        assert fake.actual["Z"] == fake_printer.BED_BOTTOM and not fake.motors_on
    elif how == "cable":
        window.connection.port.unplug()
        run_until(lambda: not panel.running)
    else:
        if how == "moved":
            moves.move_bed(window.worker.supervisor, 20)
        elif how == "heat":
            meddle(window, "M104 S190")
        while panel.running:
            person.press("pencil_stuck" if panel.page == "pencil" else "stuck")
        assert safe_heat(window)
    assert not panel.running and panel.page == "start" and run.result is None
    assert "Nothing was saved" in panel.text.text()
    assert nothing_saved(files) and not panel.buttons["save"][1].isVisible()


def test_stop_and_closing_while_the_bed_comes_up_again(person, files, for_real):  # noqa: F811
    to_bad_review(person)
    window, run = person.window, person.panel._run
    homed = printer(window).executed.count("G28 Z")
    window.connection.port.speed = 5
    person.panel.buttons["again_1"][1].click()
    run_until(lambda: printer(window).executed.count("G28 Z") > homed)
    assert not person.panel.buttons["save"][1].isEnabled() and run.result is None
    window.stop.click()
    window.connection.port.speed = 200
    run_until(lambda: window.halted.isVisible() and not window.worker._doing, limit=30)
    assert not person.panel.running and run.result is None
    assert safe(window) and nothing_saved(files)


def test_hood_up_on_the_review_screen_keeps_the_result(person):
    old = to_bad_review(person)
    fake = printer(person.window)
    fake.hood_up()
    person.panel.buttons["again_1"][1].click()
    person.settle()
    assert person.panel.page == "review" and person.panel._run.result is old
    assert "hood" in person.panel.status.text() and not fake.motors_on
    fake.close_hood()
    run_until(lambda: person.panel.buttons["again_1"][1].isEnabled())
    person.press("again_1")
    fake.hood_up()                              # and in the middle of the measurement
    person.panel.buttons["pencil_fits"][1].click()
    before = fake.actual["Z"]
    person.settle()
    assert person.panel.page == "pencil" and fake.actual["Z"] == before
    fake.close_hood()
    run_until(lambda: person.panel.buttons["pencil_fits"][1].isEnabled())
    person.until("review")
    assert person.panel._run.result.can_save


def test_pressing_twice_measures_once(person):
    to_bad_review(person)
    run = person.panel._run
    jobs = [person.panel._claim.submit(lambda p: run.again(p, 1)) for _ in range(2)]
    run_until(lambda: all(job.done() for job in jobs))
    assert jobs[0].result() is True and isinstance(jobs[1].exception(), paper_test.Interrupted)


def test_the_review_fits_in_a_narrow_window(person):
    to_bad_review(person)
    window = person.window
    window.resize(1, 1)
    run_until(lambda: window.width() < 660)
    for page in ("review", "pencil"):
        assert person.panel.page == page
        assert person.panel.minimumSizeHint().width() <= person.panel.width()
        assert window._scroll.horizontalScrollBar().maximum() == 0
        if page == "review":
            person.press("again_1")


def test_it_only_says_to_turn_off_what_is_on(connected):
    panel, fake = connected.paper_test, printer(connected)
    go(connected, places.BED)
    with connected.connection.port.lock:
        fake.bed.temp = 60
    run_until(lambda: panel.status.text() == ("Wait until the nozzle and bed are under 50 °C, "
                                                     "and at least 12 minutes."))
    done = connected.worker.ask("M140 S50")
    run_until(done.done)
    run_until(lambda: panel.status.text().startswith("Turn the heaters off and wait"))
