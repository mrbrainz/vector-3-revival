"""Level the corners: whole sessions in the window, on the pretend printer."""
import re

import pytest
from app_helpers import printer, run_until
from test_bed_height import files  # noqa: F401  (temporary copies of everything saved)
from test_paper_test import Person, connected_person, nothing_saved, safe  # noqa: F401

from vector3 import bed_height, fake_printer, levelling, moves
from vector3.gate import Limits
from vector3.panels.bed_pictures import SHEETS
from vector3.paper_test import BIGGEST_STEP

PERFECT = (-0.1, -0.1, -0.1, -0.1)      # all four drag at the height the levelling uses


class Leveller(Person):
    """Also turns the knobs, which changes the tilt."""
    turned = 0

    def __init__(self, *args):
        super().__init__(*args)
        self.turns = []

    def corner(self, number):
        self.press(f"corner_{number}")
        assert self.panel.page == "pencil"
        presses = 0
        while self.panel.page != "corner":
            presses += 1
            assert presses < 30
            page, clear = self.panel.page, self.clear()
            self.lowest[number] = min(self.lowest[number], clear)
            if page == "pencil":
                self.press("pencil_fits" if clear + 0.1 >= 7 else "pencil_stuck")
            elif page == "paper":           # the first corner of a printer never measured
                self.press("loose" if clear > 0.05 else "drags" if clear > -0.051 else "stuck")
            elif page == "near":
                self.press("slides" if clear > 0.05 else "tight")
            elif page == "high":
                self.turn(number, 0.3 - clear)
                self.press("lowered")
            else:
                assert page == "turn"
                if abs(clear) > 0.05:
                    self.turn(number, -clear)
                self.press("turned")
        return presses

    def turn(self, number, lower):
        self.turned += 1
        self.turns.append(lower)
        self.tilt = tuple(t + lower * (n == number) for n, t in enumerate(self.tilt))


@pytest.fixture
def person(connected_person):  # noqa: F811
    return Leveller(connected_person.window, PERFECT)


def test_a_good_corner_needs_no_turning(person):
    person.press("level")
    assert person.panel.page == "corner"
    person.corner(0)
    assert person.corner(1) == 7            # three times a pencil and paper, and it drags
    assert person.turned == 0 and person.lowest[:2] == pytest.approx([0, 0], abs=0.06)


@pytest.mark.parametrize("wrong", [-1.0, 0.8])
def test_level_then_paper_test_passes(person, files, wrong):  # noqa: F811
    """The owner's bed on 2026-12-16: front right 1 mm too high, then too low."""
    person.tilt = (-0.1, wrong, -0.1, -0.1)
    if wrong < 0:
        assert not person.run().can_save
        assert re.search(r"front right, about (0.9|1.0) mm too high", person.panel.text.text())
        person.press("discard")
    else:                                   # more than five sheets can fill
        with pytest.raises(AssertionError, match="Front right: Even 5 sheets.*too low"):
            person.run()
        person.settle()
    person.lowest = [99.0] * 4
    person.press("level")
    person.corner(0)
    person.corner(1)
    assert person.turned in (1, 2)
    assert min(person.lowest) >= -BIGGEST_STEP
    assert "front left, front right" in person.panel.text.text()
    person.panel.leave.click()
    person.settle()
    assert "Levelling finished" in person.panel.text.text()
    fake = printer(person.window)
    assert fake.actual["Z"] == fake_printer.BED_BOTTOM and not fake.motors_on
    assert safe(person.window) and nothing_saved(files)
    person.answers = 0
    assert person.run().can_save
    moved = [c for c in fake.executed if c.startswith("G1 Z")]
    assert moved and all(c.endswith("F150") for c in moved)


def test_a_high_corner_stops_the_bed_until_it_is_lowered(person):
    person.press("level")
    person.corner(0)
    person.press("corner_1")
    person.pencil_fits()
    before = printer(person.window).actual["Z"]
    person.press("tight")
    assert person.panel.page == "high" and printer(person.window).actual["Z"] == before
    person.press("lowered")
    assert before - printer(person.window).actual["Z"] == pytest.approx(BIGGEST_STEP)


def test_random_presses_take_small_steps_and_stop_at_the_height(person):
    person.press("level")
    person.corner(0)
    person.press("corner_2")
    person.pencil_fits()
    fake = printer(person.window)
    while person.panel.page != "turn":
        before = fake.actual["Z"]
        person.press("slides" if person.panel.page == "near" else "lowered")
        assert before - fake.actual["Z"] <= BIGGEST_STEP + 0.01
    where = fake.actual["Z"]
    person.panel._slides()                  # a press that got past the buttons
    person.settle()
    assert not person.panel.running and fake.actual["Z"] >= where


def test_hood_up_loses_no_answer(person):
    person.press("level")
    person.corner(1)
    person.press("corner_0")
    person.pencil_fits()
    fake, before = printer(person.window), printer(person.window).actual["Z"]
    fake.hood_up()
    person.panel.buttons["slides"][1].click()
    person.settle()
    assert "hood" in person.panel.status.text() and fake.actual["Z"] == before
    fake.close_hood()
    run_until(lambda: person.panel.buttons["slides"][1].isEnabled())
    person.press("slides")
    assert before - fake.actual["Z"] == pytest.approx(BIGGEST_STEP)


@pytest.mark.parametrize("page", ["corner", "pencil", "paper", "near", "turn"])
def test_stop_and_moving_the_bed_elsewhere(person, files, page):  # noqa: F811
    person.press("level")
    if page in ("near", "turn"):
        person.corner(0)
    if page != "corner":
        person.press("corner_1")
    if page not in ("corner", "pencil"):
        person.pencil_fits()
    while page == "turn" and person.panel.page != page:
        person.press("slides")
    assert person.panel.page == page
    person.window.stop.click()
    run_until(lambda: person.window.halted.isVisible() and not person.window.worker._doing, limit=30)
    assert not person.panel.running and "levelling was stopped" in person.panel.text.text()
    assert safe(person.window) and nothing_saved(files)


def test_moved_by_something_else_ends_it(person):
    person.press("level")
    moves.move_bed(person.window.worker.supervisor, 20)
    person.press("corner_0")
    assert "moved by something else" in person.panel.text.text() and not person.panel.running


def test_homes_again_after_a_long_wait(person, monkeypatch):
    person.press("level")
    fake = printer(person.window)
    homed = fake.executed.count("G28 Z")
    person.corner(0)
    assert fake.executed.count("G28 Z") == homed
    monkeypatch.setattr(levelling, "MOTORS_LET_GO", -1)
    person.press("corner_1")
    assert fake.executed.count("G28 Z") == homed + 1


def test_after_a_height_is_saved_it_levels_to_that(person):
    limits = person.window.worker.limits
    assert limits.usual_z_bottom == limits.z_bottom == Limits().z_bottom
    person.press("level")
    assert person.panel._run._expected == levelling.TAPE
    person.panel.leave.click()
    person.settle()
    limits.z_bottom = 133.9
    run_until(lambda: person.panel.buttons["level"][1].isEnabled())
    person.press("level")
    assert person.panel._run._expected == 0


def test_a_new_sheet_is_impossible_to_miss(person):
    person.tilt = (0.35, 0.35, 0.35, 0.35)
    person.press("start")
    while person.panel._run.sheets == 1:
        person.reads_on = True
        person.settle()
        person.reads_on = False
        person.step()
    panel = person.panel
    assert panel.heading.text() == "Add a sheet: now use 2 sheets together"
    assert panel.picture.isVisible() and panel.picture.kind == SHEETS
    assert panel.next.isVisible() and not panel.buttons["loose"][1].isVisible()    # nothing to answer yet
    person.reads_on = True
    person.settle()
    assert panel.buttons["loose"][1].isVisible()
    assert panel.heading.text() == "How did the 2 sheets feel?" and panel.buttons["loose"][1].text() == "1   Loose"
    assert panel.last.text() == "All the sheets out and hood fully closed? Then answer."
    while panel._run.point == 0:                    # the next point starts with one again
        person.step()
    person.reads_on = False
    while panel.page == "pencil":
        person.step()
    assert panel._run.sheets == 1 and panel.heading.text() == "Back to one sheet of paper"
    panel.next.click()
    assert panel.buttons["loose"][1].isVisible() and panel.buttons["loose"][1].text() == "1   Loose"


@pytest.mark.parametrize("bottom", [129.1, 131.0, 134.1])
def test_never_measured_and_much_closer_than_the_guess(person, monkeypatch, bottom):
    """No corner may be reached, or passed on the way to the next one, before somebody looked.
    The missing height is in the tilt, because turning a knob changes it corner by corner."""
    person.tilt = (bottom - 134.0,) * 4         # the paper drags at exactly `bottom`
    fake, real, room = printer(person.window), moves.move_head, []

    def move_head(supervisor, x, y):
        room.append(fake.actual["Z"] + min(person.tilt))
        real(supervisor, x, y)
        room.append(fake.actual["Z"] + min(person.tilt))
    monkeypatch.setattr(moves, "move_head", move_head)
    person.press("level")
    for number in range(3):
        person.press(f"corner_{number}")
        assert person.panel.page == "pencil" and person.clear() > 5         # nobody has looked yet
        while person.panel.page == "pencil":
            person.press("pencil_fits" if person.clear() + 0.1 >= 7 else "pencil_stuck")
        assert person.panel.page == ("paper" if number == 0 else "near")
        assert person.clear() >= -0.1                                       # not touching
        while person.panel.page != "corner":
            slides = person.clear() > 0.05
            person.lowest[number] = min(person.lowest[number], person.clear())
            if person.panel.page == "paper":
                person.press("loose" if slides else "drags" if person.clear() > -0.051 else "stuck")
            elif person.panel.page == "near":
                person.press("slides" if slides else "tight")
            elif person.panel.page == "high":
                person.turn(number, 0.3 - person.clear())
                person.press("lowered")
            else:
                person.turn(number, -person.clear())
                person.press("turned")
    assert len(room) == 6 and min(room) > 5
    assert min(person.lowest) >= -BIGGEST_STEP
    assert person.turned == 0 or max(map(abs, person.turns)) < 0.2      # they were level already


@pytest.mark.parametrize("bottom", [129.1, 134.1])
def test_corners_are_matched_to_the_first_one(person, bottom):
    """Only the corners that differ are turned, by as much as they differ."""
    guess = bottom - 134.0
    person.tilt = (guess, guess - 0.7, guess + 0.4, guess)
    person.press("level")
    assert "Its knob stays as it is" in person.panel.text.text()
    for number in range(3):
        person.corner(number)
    assert person.tilt[:3] == pytest.approx([guess] * 3, abs=0.11) and person.tilt[0] == guess
    person.answers = 0
    person.panel.leave.click()
    person.settle()
    assert person.run().agrees


@pytest.mark.parametrize("bottom", [125.0, 120.0])
def test_an_impossible_height_is_explained_at_the_first_corner(person, files, bottom):  # noqa: F811
    person.tilt = (bottom - 134.1,) * 4
    person.press("level")
    person.press("corner_2")
    while person.panel.running:
        assert person.panel.page in ("pencil", "paper")
        person.step()
    assert "can only use 129.1 to 135.1 mm" in person.panel.text.text()
    assert "Do not turn the knobs" in person.panel.text.text()
    assert person.turned == 0 and nothing_saved(files) and safe(person.window)


def test_a_bed_out_of_reach_has_to_come_up(person):
    person.tilt = (0.8, 0.8, 0.8, 0.8)
    person.press("level")
    person.press("corner_0")
    while person.panel.page != "turn":
        person.step()
        assert person.panel.page == "turn" or person.panel._run.sheets == 1
    assert "has to come up" in person.panel.text.text()
    assert printer(person.window).actual["Z"] == pytest.approx(0, abs=0.01)
    person.turn(0, -person.clear())
    person.press("turned")
    person.press("corner_1")
    person.pencil_fits()
    assert person.panel.page == "near"


def test_a_measured_printer_goes_as_before(files, window):  # noqa: F811
    bed_height.save(134.0, 134.1)
    window.connection.button.click()
    window.connection.port.speed = 200
    run_until(lambda: window.paper_test.buttons["level"][1].isEnabled())
    person, up = Leveller(window, PERFECT), 0.1         # the pretend bed is 0.1 lower than that
    person.press("level")
    person.press("corner_0")
    assert printer(window).actual["Z"] == pytest.approx(8.5 + up)
    person.press("pencil_fits")
    assert person.panel.page == "near" and printer(window).actual["Z"] == pytest.approx(1.5 + up)
