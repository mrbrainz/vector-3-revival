"""The page for clearing a jam, on the pretend printer. The job itself is tested in test_jam.py."""
import re
import time
from types import SimpleNamespace

import pytest
from app_helpers import carry_on, go, heat, printer, run_until, time_to_cool, where
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QPushButton
from test_guard_gone import end_guard
from test_hands import reads

from vector3 import jam, last_in, places
from vector3 import link as L
from vector3.jam import JamJob as J
from vector3.panels import jam as P
from vector3.panels.filament import STILL_HOT
from vector3.worker import GUARD_GONE


def button(window, words):
    for each in window.jam.buttons:
        if each.isVisible() and words in each.text():
            return each
    raise AssertionError(f"no {words!r} in {[each.text() for each in window.jam.buttons if each.isVisible()]}")


def press(window, words):
    page = window.jam
    run_until(lambda: button(window, words).isEnabled() and page.job.settled
              and time.monotonic() - page._since >= jam.SETTLE_SECONDS)
    button(window, words).click()


def said(window):
    page = window.jam
    return "\n".join(each.text() for each in (page.heading, page.time_left, page.words, page.fumes, page.so_far, page.note)
                     if each.isVisible())


def warm(window, to):
    with window.connection.port.lock:
        nozzle = printer(window).nozzle
        nozzle.temp, nozzle.heat, nozzle.arriving = to, 0.0, 0.0


def chosen(window):
    material = window.worker.link.gate.material
    return material.name if material else ""


def at(window, step):
    run_until(lambda: window.jam.job.step == step and not window.jam.job._busy and window.jam.job.settled)


@pytest.fixture
def stuck(connected):
    """Connected, PLA chosen, on the Filament page, and a jam."""
    go(connected, places.FILAMENT)
    with connected.connection.port.lock:
        printer(connected).jam_up(mm=5, dirty=7)
    run_until(lambda: connected.jam.job.nozzle is not None)
    return connected


def to_check(window, stuck_is="PLA", fresh=""):
    window.filament.jam.click()
    for words in ("Go on", "The reel is fine", stuck_is, "Go on", *(("No, it broke", fresh) if fresh else ("Yes, it",))):
        press(window, words)
    assert window.jam.card == P.CHECK
    run_until(lambda: chosen(window) == window.jam.plastic)


def to_heat(window, *how):
    to_check(window, *how)
    assert not button(window, "Heat the nozzle").isEnabled()        # not before the tick
    window.jam.checked.setChecked(True)
    press(window, "Heat the nozzle to 225 °C")
    assert window.jam.job.step == J.HEATING


def to_ready(window, *how):
    to_heat(window, *how)
    run_until(lambda: printer(window).nozzle.target == 225)
    warm(window, 205)
    at(window, J.READY)


def one_push(window, words):
    press(window, words)
    run_until(lambda: not window.jam.job.step.endswith("pushing"))


def to_clean(window, *how):
    to_ready(window, *how)
    one_push(window, "Push 3 mm")
    while printer(window).extruded_mm == 0:
        one_push(window, "Nothing yet")
    press(window, "something came out")
    while printer(window).comes_out != "clean":
        one_push(window, "Not yet")
    press(window, "it is clean")


def to_test(window):
    at(window, J.COOLING)
    assert "heat is off" in said(window) and "4 minutes" in said(window)
    warm(window, 95)
    at(window, J.TEST_NEXT)
    assert printer(window).nozzle.target == 0                       # only after a press
    press(window, "Heat the nozzle to 190 °C")
    run_until(lambda: printer(window).nozzle.target == 190)
    warm(window, 175)
    at(window, J.TEST_READY)


def all_four(window):
    one_push(window, "Push 5 mm")
    for _ in range(3):
        assert not button(window, "finish").isEnabled() and window.jam.beside.isVisible()
        one_push(window, "push 5 mm more")
    assert not window.jam.beside.isVisible()
    press(window, "finish")
    at(window, J.ENDED)


# ---- as it should go -------------------------------------------------------------
def test_a_jam_of_pla_from_start_to_finish(stuck):
    to_clean(stuck)
    to_test(stuck)
    all_four(stuck)
    assert stuck.jam.job.outcome == J.CLEARED and "The jam is cleared" in said(stuck)
    assert printer(stuck).nozzle.target == 0
    run_until(lambda: chosen(stuck) == "PLA" and not stuck.worker._lent)
    press(stuck, "OK")
    assert stuck.filament.isVisible() and not stuck.jam.isVisible() and stuck.filament.load.isVisible()
    stuck.filament.jam.click()                                      # from the start, the next time
    assert stuck.jam.card == P.START and "Do not pull" in said(stuck)


@pytest.mark.parametrize("answer", ["ABS", "I don't know"])
def test_abs_or_unknown_is_pushed_and_tested_as_abs(stuck, answer):
    to_clean(stuck, answer)
    at(stuck, J.TEST_READY)
    assert printer(stuck).nozzle.target == 225
    all_four(stuck)
    run_until(lambda: chosen(stuck) == ("ABS" if answer == "ABS" else ""))
    assert all((words in said(stuck)) == (answer != "ABS") for words in (P.NOT_SURE, P.SAY_YES, P.NO_LABEL))
    assert stuck.worker.last_plastic == "ABS"
    press(stuck, "OK")
    stuck.material.buttons["PLA"].click()
    assert stuck.material.question.isVisible()          # in both cases PLA is asked about first


def test_it_says_beforehand_how_hot_and_how_long(stuck):
    stuck.filament.jam.click()
    rules = stuck.worker.limits.jam
    assert f"{rules['nozzle']:g} °C, never higher, also for PLA" in said(stuck)
    assert f"{rules['minutes']:g} minutes at the most, then the heat goes off by itself" in said(stuck)


# ---- which plastic is chosen, before and after ----------------------------------------
@pytest.mark.parametrize("answer, fresh, pushes", [("PLA", "", "PLA"), ("ABS", "", "ABS"), ("I don't know", "", "ABS"),
                                                   ("ABS", "PLA", "PLA"), ("I don't know", "PLA", "PLA"),
                                                   ("PLA", "ABS", "ABS")])
def test_the_plastic_that_pushes_is_chosen_and_put_back_if_nothing_was_heated(stuck, answer, fresh, pushes):
    to_check(stuck, answer, fresh)
    assert chosen(stuck) == pushes
    assert ("ABS gives off fumes" in said(stuck)) == ((answer, pushes) != ("PLA", "PLA"))
    assert (P.OLD_FUMES in said(stuck)) == ((answer, pushes) == ("PLA", "PLA")) and "birds" in said(stuck)
    go(stuck, places.HELP)
    run_until(lambda: chosen(stuck) == "PLA")
    go(stuck, places.FILAMENT)
    assert stuck.jam.card == P.COLD_FIRST and not stuck.jam.checked.isChecked()
    assert printer(stuck).nozzle.target == 0


def test_abs_that_may_be_left_stays_the_choice_until_the_last_test(stuck):
    """So that the Filament page asks before it goes on with PLA."""
    to_ready(stuck, "ABS", "PLA")
    press(stuck, "Stop and turn")
    at(stuck, J.ENDED)
    run_until(lambda: chosen(stuck) == "ABS" and P.ABS_STAYS in said(stuck))
    press(stuck, "OK")
    stuck.material.buttons["PLA"].click()
    assert stuck.material.question.isVisible() and chosen(stuck) == "ABS"
    assert stuck.worker.last_plastic == "ABS"


@pytest.mark.parametrize("answer, stays", [("ABS", "ABS"), ("I don't know", ""), ("PLA", "PLA")])
@pytest.mark.parametrize("how", ["stop", "cable", "time", "leaves"])
def test_what_is_chosen_however_it_ends(stuck, answer, stays, how):
    """Harpo: the owner said yes to 225 for the jam only, not to what ABS allows for a plastic nobody knows."""
    to_ready(stuck, answer)
    assert chosen(stuck) == ("PLA" if answer == "PLA" else "ABS")
    if how == "stop":
        stuck.stop.click()
    elif how == "cable":
        stuck.connection.port.unplug()
    elif how == "time":
        stuck.jam.job._try_ends = time.monotonic()
    else:
        go_away(stuck)
    at(stuck, J.ENDED)
    if how == "cable":
        run_until(lambda: chosen(stuck) == stays or not stuck.worker.link.gate.state.heating, 40)
        stuck.connection.port.plug_in()
    run_until(lambda: chosen(stuck) == stays, 60)
    for _ in range(30):
        run_until(lambda: True)
    assert chosen(stuck) == stays
    if how != "cable":                                  # without it, it is about the chosen printer
        assert stuck.worker.last_plastic == ("PLA" if answer == "PLA" else "ABS")
    if how != "leaves":
        assert (P.MAY_BE_ABS in said(stuck)) == (P.NO_LABEL in said(stuck)) == (answer == "I don't know")


def test_what_is_only_lent_does_not_pass_for_chosen(stuck):
    """A Stop drops the choosing, and then the window hears again which plastic is there: the lent one."""
    to_ready(stuck)
    page = stuck.jam
    page._wanted = "PLA"
    assert stuck.worker._lent
    page._show_material("PLA")
    assert page._wanted == "PLA"
    page.job.leave()
    at(stuck, J.ENDED)
    run_until(lambda: chosen(stuck) == "PLA" and not stuck.worker._lent and not page._wanted)
    stuck.material.buttons["ABS"].click()               # and then the person's own choice counts
    run_until(lambda: chosen(stuck) == "ABS")
    for _ in range(100):
        run_until(lambda: True)
    assert chosen(stuck) == "ABS"


def go_away(window):
    window.places.buttons[places.HELP].click()
    window.leaving.leave.click()


@pytest.mark.parametrize("first", ["", "PLA"])
def test_before_the_heat_the_plastic_is_only_lent(stuck, first):
    if not first:
        stuck.worker.link.gate.material = None
    to_check(stuck, "I don't know")
    assert chosen(stuck) == "ABS" and stuck.worker._lent
    go(stuck, places.HELP)
    run_until(lambda: chosen(stuck) == first)


@pytest.mark.parametrize("good", [False, True])
def test_the_word_of_the_person_is_not_enough_to_forget_that_nobody_knows(stuck, good):
    """Nothing was chosen, and the app does not know what was last in. Then the Filament page asks before
    PLA, and this page does not get round that. A good last test does tell."""
    stuck.worker.link.gate.material = None
    last = stuck.worker.last_in
    last._now.clear()
    last._saved.clear()
    last_in.PRACTICE.unlink(missing_ok=True)
    assert stuck.worker.last_plastic == ""
    if good:
        to_clean(stuck)
        to_test(stuck)
        all_four(stuck)
    else:
        to_ready(stuck)
        press(stuck, "Stop and turn")
        at(stuck, J.ENDED)
    run_until(lambda: chosen(stuck) == ("PLA" if good else "") and not stuck.worker._lent)
    assert stuck.worker.last_plastic == ("PLA" if good else "")
    assert (P.MAY_BE_ABS in said(stuck)) == (not good)


@pytest.fixture
def used(stuck, monkeypatch):
    """What is taken off the spool, on a printer that passes for a real one."""
    counted = []
    stuck.jam.used.disconnect()                         # nothing is written for what is only made up
    stuck.jam.used.connect(lambda *what: counted.append(what))
    monkeypatch.setattr(P, "ports", SimpleNamespace(is_real=lambda _: True))
    return counted


@pytest.mark.parametrize("stuck_is, fresh, plastic", [("PLA", "", "PLA"), ("ABS", "PLA", "PLA"), ("ABS", "", "ABS"),
                                                      ("I don't know", "PLA", "PLA"), ("I don't know", "", "")])
def test_each_push_comes_off_the_spool_once(stuck, used, stuck_is, fresh, plastic):
    to_clean(stuck, stuck_is, fresh)
    pushes = [move for move in printer(stuck).executed if move.startswith("G1 E3")]
    assert used == ([(plastic, 3)] * len(pushes) if plastic else []) and pushes
    if plastic != "PLA":
        at(stuck, J.TEST_READY)
    else:
        to_test(stuck)
    all_four(stuck)
    assert used[len(pushes):] == ([(plastic, 5)] * 4 if plastic else [])


def test_a_push_that_was_cut_short_counts_and_one_that_was_not_made_does_not(stuck, used):
    to_ready(stuck)
    warm(stuck, stuck.jam.job.coldest + 1)
    run_until(lambda: stuck.jam.job.can_push)
    warm(stuck, 180)                                    # after the reading that let it through
    stuck.jam.job.push()
    at(stuck, J.READY)
    assert used == []
    warm(stuck, 215)
    run_until(lambda: button(stuck, "Push 3").isEnabled())
    press(stuck, "Push 3")
    run_until(lambda: stuck.jam.job.step == J.PUSHING)
    stuck.stop.click()
    at(stuck, J.ENDED)
    assert used == [("PLA", 3)]


def test_practice_takes_nothing_off_the_spool(stuck):
    counted = []
    stuck.jam.used.connect(lambda *what: counted.append(what))
    to_ready(stuck)
    one_push(stuck, "Push 3 mm")
    assert not counted


def test_the_card_about_the_spool_is_away_meanwhile(stuck):
    run_until(stuck.spool.isVisible)
    stuck.filament.jam.click()
    assert not stuck.spool.isVisible() and not stuck.filament.isVisible()
    press(stuck, "Back")
    assert stuck.spool.isVisible() and stuck.filament.isVisible()


def test_a_fresh_piece_is_not_the_reel_that_got_stuck(stuck):
    to_clean(stuck, "I don't know", "PLA")
    to_test(stuck)
    assert stuck.worker.last_plastic == "ABS"           # until the person has seen the smooth line
    all_four(stuck)
    run_until(lambda: chosen(stuck) == "PLA" and not stuck.worker._lent)
    assert stuck.worker.last_plastic == "PLA"
    assert "The jam is cleared" in said(stuck) and P.NOT_SURE not in said(stuck) and P.NO_LABEL not in said(stuck)


@pytest.mark.parametrize("fresh", ["", "ABS"])
def test_a_smooth_line_at_225_tells_nothing_about_a_reel_nobody_knows(stuck, fresh):
    to_clean(stuck, "I don't know", fresh)
    at(stuck, J.TEST_READY)
    all_four(stuck)
    run_until(lambda: chosen(stuck) == "" and not stuck.worker._lent)
    assert stuck.worker.last_plastic == "ABS"
    assert P.NOT_SURE in said(stuck) and (P.SAY_YES in said(stuck)) == (not fresh)


def test_the_unknown_reel_itself_tells_nothing_at_190_either(stuck, monkeypatch):
    """As in an app that may not use ABS."""
    monkeypatch.setattr(P.JamPanel, "_abs", False)
    to_clean(stuck, "I don't know")
    assert stuck.jam.plastic == "PLA"
    to_test(stuck)
    all_four(stuck)
    run_until(lambda: chosen(stuck) == "" and not stuck.worker._lent)
    assert stuck.worker.last_plastic == "ABS" and P.NOT_SURE in said(stuck)


def test_pla_that_is_stuck_and_pushes_itself_out_ends_the_question_about_older_abs(stuck):
    stuck.worker.plastic_goes_in("ABS")
    to_clean(stuck, "PLA")
    to_test(stuck)
    assert stuck.worker.last_plastic == "ABS"
    all_four(stuck)
    run_until(lambda: chosen(stuck) == "PLA")
    assert stuck.worker.last_plastic == "PLA"


@pytest.mark.parametrize("fresh", ["", "PLA"])
@pytest.mark.parametrize("end", ["left", "unused", "stop", "nothing", "poor"])
def test_a_reel_nobody_knows_after_every_other_end(stuck, end, fresh):
    """Moe: nothing is chosen, PLA asks first, and that is still so when the app is opened again."""
    if end == "poor":
        to_clean(stuck, "I don't know", fresh)
        if fresh:
            to_test(stuck)
        at(stuck, J.TEST_READY)
        one_push(stuck, "Push 5")
        press(stuck, "No, or it")
    else:
        to_ready(stuck, "I don't know", fresh)
        if end == "nothing":
            one_push(stuck, "Push 3 mm")
            at(stuck, J.DID_IT_COME)
            stuck.jam.job.pushes = 8
            stuck.jam.job.push()
        elif end == "unused":
            stuck.jam.job._deadline = time.monotonic()
        elif end == "stop":
            stuck.stop.click()
        else:
            press(stuck, "Stop and")
    at(stuck, J.ENDED)
    run_until(lambda: chosen(stuck) == "" and not stuck.worker._lent)
    assert end == "nothing" or P.CLEAR_FIRST in said(stuck)
    tries, stuck.jam.job.tries = stuck.jam.job.tries, 2
    stuck.jam._refresh()                                # the app will not try again
    if not stuck.jam.job.what_next:
        assert P.SOMEBODY in said(stuck) and P.CLEAR_FIRST not in said(stuck)
    else:
        assert end == "poor"                            # the last test can still be done
    stuck.jam.job.tries = tries
    stuck.worker.last_in.finish()
    port = stuck.connection.port.name if hasattr(stuck.connection.port, "name") else stuck.worker.supervisor.port
    assert last_in.LastIn().read(port) == "ABS"         # as an app that has just been opened
    if end == "stop":
        run_until(lambda: stuck.halted.isVisible() and stuck.halted.button.isVisible())
        carry_on(stuck)
    press(stuck, "OK")
    stuck.material.buttons["PLA"].click()
    run_until(stuck.material.question.isVisible)
    assert chosen(stuck) == ""


def test_the_time_left_says_when_pressing_gives_no_more(stuck):
    to_ready(stuck)
    assert "for longer" not in said(stuck)
    stuck.jam.job._try_ends = time.monotonic() + 40
    run_until(lambda: "by itself in 0:" in said(stuck) and "may not stay this hot for longer" in said(stuck))


def test_after_a_good_last_test_the_abs_is_out(stuck):
    to_clean(stuck, "ABS", "PLA")
    to_test(stuck)
    assert stuck.worker.last_plastic == "ABS"           # until the person has seen the smooth line
    all_four(stuck)
    run_until(lambda: chosen(stuck) == "PLA")
    assert stuck.worker.last_plastic == "PLA"


def test_a_jam_of_pla_does_not_make_it_forget_older_abs(stuck):
    stuck.worker.plastic_goes_in("ABS")
    to_ready(stuck, "PLA")
    press(stuck, "Stop and turn")
    at(stuck, J.ENDED)
    run_until(lambda: chosen(stuck) == "" and P.MAY_BE_ABS in said(stuck))
    assert stuck.worker.last_plastic == "ABS"


def test_without_abs_in_this_app_nothing_offers_it(stuck, monkeypatch):
    materials = stuck.worker.limits.materials
    monkeypatch.setitem(materials, "ABS", materials["ABS"].__class__(**{**vars(materials["ABS"]), "unlocked": False}))
    to_check(stuck, "I don't know")
    assert chosen(stuck) == "PLA"


# ---- before the heat ----------------------------------------------------------------
def test_nothing_goes_on_without_a_cold_nozzle_and_a_printer(window):
    go(window, places.FILAMENT)
    window.filament.jam.click()
    for words in ("Go on", "The reel is fine", "PLA"):
        press(window, words)
    assert not button(window, "Go on").isEnabled() and "Connect to a printer first" in said(window)
    go(window, places.PRINTER)
    window.connection.button.click()
    run_until(lambda: window.worker.link.state == L.READY and window.jam.job.nozzle is not None)
    go(window, places.FILAMENT)
    run_until(button(window, "Go on").isEnabled)
    warm(window, 60)
    run_until(lambda: STILL_HOT in said(window))
    assert not button(window, "Go on").isEnabled()


def was_hot(window):
    """A try has just ended, and the nozzle is still at 80 °C."""
    to_ready(window)
    press(window, "Stop and turn the heat off")
    at(window, J.ENDED)
    reads(window, 80, after=5)


def test_no_card_sends_hands_to_a_hot_nozzle(stuck, told):
    """None of the steps may be read, nor pressed past."""
    was_hot(stuck)
    told.clear()
    page = stuck.jam
    press(stuck, "Try once more")
    for card in P.HANDS:
        page._go(card)
        assert STILL_HOT in said(stuck) and "under 50 °C, and keep the hood down until then" in said(stuck)
        assert "Lift" not in said(stuck) and "gap" not in said(stuck) and not page.checked.isVisible()
        assert [each.text() for each in page.buttons if each.isEnabled() and each.isVisible()] == ["Back"]
        does = page._does[page.buttons[0]]
        page.checked.setChecked(True)
        does()                                          # even if a press got past the button
        assert page.card == card and not page.job.going_on and printer(stuck).nozzle.target == 0
    page._go(P.COLD_FIRST)
    reads(stuck, 50)
    assert STILL_HOT in said(stuck) and not told
    reads(stuck, 49)
    run_until(lambda: "Lift the hood" in said(stuck))   # by itself
    assert button(stuck, "Go on").isEnabled()
    reads(stuck, 50), reads(stuck, 49)                  # the last degree can go up and down
    assert told == [("The nozzle has cooled", "You can go on clearing the jam now.")]


def test_nothing_is_told_after_the_page_was_closed(stuck, told):
    was_hot(stuck)
    told.clear()
    press(stuck, "Try once more")
    for words in ("Back", "Back", "Back", "Back"):      # to the first card, and out
        press(stuck, words)
    reads(stuck, 40, after=5)
    stuck.filament.jam.click()
    assert P.HEADINGS[P.START] in said(stuck) and not told


def test_the_first_card_says_that_the_nozzle_has_to_cool(stuck):
    page = stuck.jam
    stuck.filament.jam.click()
    assert "has to cool" not in said(stuck)             # nothing was hot
    page.put_away()
    heat(stuck, "M104 S190")
    run_until(lambda: printer(stuck).nozzle.target == 190 and page.job.nozzle > 100)
    heat(stuck, "M104 S0")
    reads(stuck, 80, after=5)
    stuck.filament.jam.click()
    run_until(lambda: "so it has to cool first, until it is under 50 °C." in said(stuck))
    assert button(stuck, "Go on").isEnabled()
    reads(stuck, 49, after=5)
    run_until(lambda: "has to cool" not in said(stuck))


def test_with_the_cable_out_it_never_gets_to_lift_the_hood(stuck, told):
    was_hot(stuck)
    told.clear()
    press(stuck, "Try once more")
    stuck.connection.port.unplug()
    run_until(lambda: stuck.worker.link.state == L.DISCONNECTED)
    run_until(lambda: P.NO_READING in said(stuck))
    assert "Lift" not in said(stuck) and not button(stuck, "Go on").isEnabled() and not told
    assert P.CONNECT in said(stuck)
    for _ in range(3):
        press(stuck, "Back")
    assert P.NO_READING in said(stuck)                  # on the first card too
    assert P.CONNECT not in said(stuck)
    for words in ("Go on", "The reel is fine", "PLA"):
        press(stuck, words)
    assert P.NO_READING in said(stuck) and "Lift" not in said(stuck)
    stuck.jam._if_cold(lambda: told.append("past it"))()
    assert not told


@pytest.mark.parametrize("degrees, then", [
    (24, "Lift the hood"), (120, "Wait until the nozzle is under 50 °C"), (2, "does not look right")], ids=["cold", "hot", "sensor out"])
def test_no_hood_is_lifted_before_the_first_reading(window, told, monkeypatch, degrees, then):
    monkeypatch.setattr("vector3.safety.HeaterWatch.check", lambda *_: None)     # it would stop at the leap to 120
    worker, tell, held = window.worker, window.worker._tell_reading, [True]
    monkeypatch.setattr(worker, "_tell_reading", lambda *read: held[0] or tell(*read))
    go(window, places.FILAMENT)
    window.filament.jam.click()
    assert P.NO_READING not in said(window)             # nothing was hot, and no hand goes in yet
    for words in ("Go on", "The reel is fine", "PLA"):
        press(window, words)
    assert P.NO_READING in said(window) and P.CONNECT in said(window) and "Lift" not in said(window)
    window.connection.button.click()
    run_until(lambda: worker.link.state == L.READY)
    with window.connection.port.lock:
        printer(window).nozzle.stuck_at = degrees
    run_until(lambda: "Reading the temperature\nKeep the hood down for a moment. This page" in said(window))
    assert P.CONNECT not in said(window) and "Lift" not in said(window)
    worker._ready_at -= 10                              # that is no longer normal
    run_until(lambda: P.NO_READING in said(window))
    assert "Not yet" in said(window) and STILL_HOT not in said(window) and "Lift" not in said(window)
    held[0] = False
    run_until(lambda: then in said(window))
    assert not told and button(window, "Go on").isEnabled() == (degrees == 24)


def test_a_reading_from_before_the_hood_went_up_does_not_count(stuck, told):
    """Nobody knows what happened meanwhile: it can be hot now."""
    was_hot(stuck)
    told.clear()
    press(stuck, "Try once more")
    page, worker, shown = stuck.jam, stuck.worker, []
    page.job.changed.connect(lambda: shown.append(said(stuck)))
    printer(stuck).hood_up()
    run_until(lambda: worker.link.state == L.NOT_ANSWERING)
    worker._nozzle.degrees = 24                         # even if it was cold then
    worker._nozzle.at -= 3600
    with stuck.connection.port.lock:
        printer(stuck).nozzle.stuck_at = 120
    printer(stuck).close_hood()
    run_until(lambda: page.job.nozzle == 120)
    assert shown and not any("Lift the hood" in words for words in shown) and not told


def test_the_steps_stay_while_somebody_is_doing_them_with_the_hood_up(stuck, told):
    stuck.filament.jam.click()
    for words in ("Go on", "The reel is fine", "PLA"):
        press(stuck, words)
    assert "Lift the hood" in said(stuck)
    printer(stuck).hood_up()
    run_until(lambda: stuck.worker.link.state == L.NOT_ANSWERING)
    stuck.jam._refresh()
    assert "Lift the hood" in said(stuck)
    printer(stuck).close_hood()
    run_until(lambda: stuck.worker.too_soon_for_hands() == "")
    stuck.jam._refresh()
    assert "Lift the hood" in said(stuck) and not told


def test_the_page_looks_again_only_while_it_waits(stuck):
    run_until(lambda: stuck.worker.too_soon_for_hands() == "")
    stuck.filament.jam.click()
    assert not stuck.jam._look_again.isActive()


def test_a_tick_from_before_the_nozzle_was_hot_does_not_count(stuck):
    to_check(stuck)
    stuck.jam.checked.setChecked(True)
    warm(stuck, 150)
    run_until(lambda: "Not yet" in said(stuck))
    time_to_cool(stuck)
    run_until(stuck.jam.checked.isVisible)
    assert not stuck.jam.checked.isChecked() and not button(stuck, "Heat").isEnabled()


def test_the_reel_first(stuck):
    stuck.filament.jam.click()
    press(stuck, "Go on")
    press(stuck, "It is the reel")
    press(stuck, "Back to Filament")
    assert stuck.filament.load.isVisible() and not stuck.jam.isVisible()


def test_back_goes_back_one_card_at_a_time(stuck):
    to_check(stuck, "ABS", "ABS")
    for card in (P.BEHIND, P.COLD_FIRST, P.STUCK, P.REEL, P.START):
        press(stuck, "Back")
        assert stuck.jam.card == card
    run_until(lambda: chosen(stuck) == "PLA")
    press(stuck, "Back")
    assert stuck.filament.isVisible()


def test_a_double_click_does_not_answer_the_next_card(stuck):
    stuck.filament.jam.click()
    press(stuck, "Go on")
    stuck.jam.buttons[0].click()                # "The reel is fine" is there now, and nobody has read it
    assert stuck.jam.card == P.REEL


def test_not_while_something_else_has_the_printer(stuck):
    claim = stuck.worker.claim("The paper test")
    run_until(lambda: not stuck.filament.jam.isEnabled())
    go(stuck, places.HELP)
    stuck.help_print.place_wanted.emit(places.JAM)      # reading is fine
    assert stuck.jam.isVisible() and not button(stuck, "Go on").isEnabled() and "The paper test" in said(stuck)
    claim.release()
    run_until(button(stuck, "Go on").isEnabled)


# ---- leaving, and when it goes wrong -----------------------------------------------------
def test_leaving_while_it_is_hot_is_asked_and_turns_the_heat_off(stuck):
    to_ready(stuck)
    stuck.places.buttons[places.HELP].click()
    assert stuck.leaving.isVisible() and stuck.place == places.FILAMENT and stuck.jam.job.hot
    stuck.leaving.stay.click()
    assert stuck.jam.job.step == J.READY
    stuck.places.buttons[places.HELP].click()
    stuck.leaving.leave.click()
    assert stuck.place == places.HELP
    run_until(lambda: printer(stuck).nozzle.target == 0 and stuck.jam.job.step == J.ENDED)
    go(stuck, places.FILAMENT)
    assert "You stopped it" in said(stuck) and P.TRY_LEFT in said(stuck)


def test_the_question_goes_when_the_job_ends_by_itself(stuck):
    to_ready(stuck)
    stuck.places.buttons[places.HELP].click()
    stuck.jam.job._deadline = time.monotonic()
    at(stuck, J.ENDED)
    assert not stuck.leaving.isVisible() and stuck.place == places.FILAMENT
    assert "Nobody pressed anything" in said(stuck)


def test_the_last_test_can_be_done_later(stuck):
    to_clean(stuck)
    at(stuck, J.COOLING)
    go(stuck, places.HELP)                      # not hot, so without a question
    go(stuck, places.FILAMENT)
    assert P.TEST_LEFT in said(stuck)
    press(stuck, "OK")
    stuck.filament.jam.click()
    assert P.TEST_LEFT in said(stuck)           # not from the start
    press(stuck, "Do the last test")
    reads(stuck, 80, after=5)
    run_until(lambda: STILL_HOT in said(stuck))
    assert not button(stuck, "Heat").isEnabled() and not stuck.jam.checked.isVisible()
    reads(stuck, 40, after=5)
    run_until(stuck.jam.checked.isVisible)
    with stuck.connection.port.lock:
        nozzle = printer(stuck).nozzle
        nozzle.temp, nozzle.heat, nozzle.arriving, nozzle.stuck_at = 40, 0, 0, None     # it really has cooled
    stuck.jam.checked.setChecked(True)
    press(stuck, "Heat the nozzle to 190 °C")
    run_until(lambda: printer(stuck).nozzle.target == 190)
    assert stuck.jam.job.tries == 1


def test_two_tries_and_then_it_says_to_ask_somebody(stuck):
    with stuck.connection.port.lock:
        printer(stuck).jam_up(mm=500)
    to_ready(stuck)
    for number in (1, 2):
        one_push(stuck, "Push 3 mm")
        for _ in range(7):
            one_push(stuck, "Nothing yet")
        assert "That was the last push" in said(stuck)
        press(stuck, "Still nothing: stop")
        at(stuck, J.ENDED)
        assert "Nothing came out" in said(stuck)
        assert "under 50 °C" in said(stuck)
        if number == 1:
            press(stuck, "Try once more")
            time_to_cool(stuck)
            for words in ("Go on", "Yes, it"):
                press(stuck, words)
            stuck.jam.checked.setChecked(True)
            press(stuck, "Heat the nozzle")
            run_until(lambda: printer(stuck).nozzle.target == 225)
            warm(stuck, 205)
            at(stuck, J.READY)
    run_until(lambda: "Ask somebody" in said(stuck))
    press(stuck, "OK")
    stuck.filament.jam.click()
    assert "Ask somebody" in said(stuck) and [each.text() for each in stuck.jam.buttons if each.isVisible()] == ["Back"]


def test_what_stop_says_is_kept_after_carry_on(stuck):
    to_ready(stuck)
    stuck.stop.click()
    at(stuck, J.ENDED)
    run_until(lambda: stuck.halted.isVisible() and "Stopped by you" in said(stuck))
    carry_on(stuck)
    assert "Stopped by you" in said(stuck) and "message at the top" not in said(stuck)


def test_a_restart_by_itself_says_so_and_that_the_heat_is_off(stuck):
    to_ready(stuck)
    printer(stuck).reset()
    at(stuck, J.ENDED)
    run_until(lambda: P.RESTARTED in said(stuck))
    assert "Heaters are off" in said(stuck) and "turning the heat off" not in said(stuck)
    run_until(stuck.halted.isVisible)
    carry_on(stuck)
    assert P.RESTARTED in said(stuck)


def connect_again(window):
    window.connection.port.unplug()
    run_until(lambda: window.worker.link.state == L.DISCONNECTED, 20)
    for _ in range(20):
        run_until(lambda: True)
    window.connection.port.plug_in()
    if not window.danger.isVisible():
        go(window, places.PRINTER)
        run_until(lambda: window.connection.button.isVisible() and window.connection.button.isEnabled(), 20)
        window.connection.button.click()
    run_until(lambda: window.worker.link.state == L.READY and not window.danger.isVisible(), 60)
    go(window, places.FILAMENT)


@pytest.mark.parametrize("while_", ["heating", "ready", "test"])
def test_a_lost_cable_while_hot_is_named_also_once_it_is_back(stuck, while_):
    if while_ == "test":
        to_clean(stuck, "ABS")
        at(stuck, J.TEST_READY)
    else:
        (to_ready if while_ == "ready" else to_heat)(stuck)
    if while_ == "heating":
        run_until(lambda: printer(stuck).nozzle.target == 225)
    connect_again(stuck)
    run_until(lambda: "Heaters are off" in said(stuck), 40)
    assert "Lost the connection" in said(stuck)
    assert "Still trying" not in said(stuck) and "turning the heat off" not in said(stuck)


def test_a_lost_cable_while_it_cools(stuck):
    to_clean(stuck)
    at(stuck, J.COOLING)
    connect_again(stuck)
    assert f"Lost the connection to the printer. {P.WAS_OFF}" in said(stuck) and "Closing" not in said(stuck)


def test_the_crash_guard(stuck):
    to_check(stuck)
    stuck.jam.checked.setChecked(True)
    end_guard(stuck)
    run_until(lambda: GUARD_GONE in said(stuck))
    assert not button(stuck, "Heat").isEnabled()


def test_every_end_has_its_words():
    outcomes = {J.CLEARED, J.NOTHING_CAME, J.NOT_CLEAN, J.POOR, J.LEFT, J.UNUSED, J.TIME_UP, J.TOO_SLOW, J.PROBLEM}
    assert set(P.ENDS) == outcomes
    assert all("heat is off" in words or "turned the heat off" in words for _, words in P.ENDS.values())
    assert all("under 50 °C" in words for _, words in P.ENDS.values())


def test_a_nozzle_a_little_too_cool_says_so(stuck):
    to_ready(stuck)
    printer(stuck).nozzle.stuck_at = 217
    run_until(lambda: "217 °C, a little too cool" in said(stuck))
    assert not button(stuck, "Push").isEnabled() and button(stuck, "Stop").isEnabled()


# ---- hands and eyes ------------------------------------------------------------------
def test_keys_answer_only_the_questions(stuck):
    page = stuck.jam
    to_ready(stuck)
    page.heading.setFocus()
    QTest.keyClick(stuck, Qt.Key.Key_1)
    assert page.job.step == J.READY and page.job.pushes == 0
    one_push(stuck, "Push 3 mm")
    run_until(lambda: page.job.settled and page.job.can_push)
    QTest.keyClick(stuck, Qt.Key.Key_1)
    assert page.job.step == J.PUSHING
    at(stuck, J.DID_IT_COME)
    page.keys_off = True
    QTest.keyClick(stuck, Qt.Key.Key_2)
    assert page.job.step == J.DID_IT_COME
    page.keys_off = False
    QTest.keyClick(stuck, Qt.Key.Key_2)
    assert page.job.step == J.IS_IT_CLEAN
    at(stuck, J.IS_IT_CLEAN)
    QTest.keyClick(stuck, Qt.Key.Key_3)                 # that is "Stop", which has no key
    assert page.job.step == J.IS_IT_CLEAN


def test_one_yellow_button_and_none_on_a_question_and_space_presses_nothing(stuck):
    seen = {}

    def look():
        page = stuck.jam
        shown = [each for each in page.buttons if each.isVisible()]
        yellow = [each for each in stuck.pages[places.FILAMENT].findChildren(QPushButton)
                  if each.isVisible() and each.property("role") == "main"]
        assert len(yellow) <= 1 and not (yellow and any(each.property("role") == "answer" for each in shown))
        seen[page.card or page.job.step] = len(yellow)
        assert not isinstance(stuck.focusWidget(), QPushButton), page._shown
    stuck.jam.job_changed.connect(look)
    stuck.filament.jam.setFocus()
    to_clean(stuck)
    to_test(stuck)
    all_four(stuck)
    assert {each for each, count in seen.items() if count} == {P.START, P.COLD_FIRST, P.CHECK, J.READY, J.TEST_NEXT, J.TEST_READY}


def test_every_button_is_in_sight_in_the_smallest_window(stuck):
    stuck.resize(1, 1)
    page, out = stuck.jam, set()

    def look():
        for _ in range(5):
            run_until(lambda: True)
        area = where(stuck, stuck._scroll)
        for each in page.buttons:
            if each.isVisible() and not area.contains(where(stuck, each)):
                out.add((page.card or page.job.step, each.text()))
        assert where(stuck, stuck.stop).isValid() and stuck.stop.isVisible()
    page.job.changed.connect(look)
    to_clean(stuck)
    to_test(stuck)
    all_four(stuck)
    look()
    assert not out


def test_the_ways_in(stuck):
    go(stuck, places.HELP)
    stuck.help_print.place_wanted.emit(places.JAM)
    assert stuck.place == places.FILAMENT and stuck.jam.isVisible() and not stuck.filament.isVisible()
    stuck.setup.go_to.emit("filament")                  # who comes to load gets that card
    assert stuck.filament.isVisible() and not stuck.jam.isVisible()


def test_after_a_poor_loading_it_is_offered(stuck):
    import test_filament
    test_filament.hot(stuck)
    test_filament.feed(stuck)
    run_until(lambda: stuck.filament.settled)
    stuck.filament.poor.click()
    run_until(lambda: stuck.filament.step == stuck.filament.ENDED)
    stuck.filament.jam.click()
    assert stuck.jam.isVisible() and stuck.jam.card == P.START


def test_no_word_asks_for_more_heat_than_the_owner_allowed(stuck):
    words = " ".join([*P.WORDS.values(), P.READY_FOR_HEAT, *(each for pair in P.ENDS.values() for each in pair)])
    assert all(int(each) <= 225 for each in re.findall(r"(\d+) °C", words))
