"""What the Print page and the strip say after a print was stopped, failed or cancelled (B66)."""
import time
from dataclasses import replace

import pytest
from app_helpers import carry_on, carry_on_shown, go, heat, printer, run_until, where
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QPushButton
from test_cooling import cool_down, says
from test_printing_panel import at, begin, ended, ready  # noqa: F401  (a fixture)

from vector3 import cooling, places, plastics
from vector3 import link as L
from vector3 import printjob as P
from vector3.panels import bed as B
from vector3.panels import temperatures
from vector3.print_words import LOWER_FIRST, MAY_TOUCH, how_it_ended
from vector3.window import NOT_ANY_MORE

BED = "The bed was not lowered, so the nozzle may be touching the print."
HOT = "The nozzle and bed stay hot for a while."
NOTHING = "Nothing was printed. Check that the bed is empty, then print again from the beginning."


def ending(kind=P.STOPPED, **facts):
    facts = dict(reason="Stopped by you.") | facts
    return P.Ending(kind, "The print was stopped", "", facts.pop("heaters_off", True), **facts)


# ---- the words ------------------------------------------------------------------------------
def test_stopped_while_printing():
    said = how_it_ended(ending())
    assert said == (f"You pressed STOP.\nThe heaters are off. {HOT}\n{BED}\nThis print cannot be "
                    "continued. Let everything cool, take the plastic off the bed, then print again "
                    "from the beginning.")


def test_cooled_leaves_out_the_hot_lines_and_keeps_the_bed():
    said = how_it_ended(ending(), cooled=True)
    assert "hot" not in said and "cool" not in said and BED in said
    assert "This print cannot be continued. Take the plastic off the bed" in said


def test_not_sure_counts_as_not_lowered():
    assert BED in how_it_ended(P.Ending(P.FAILED, "The print has failed", "", True))


@pytest.mark.parametrize("bed, line", [(P.LOWERED, False), (P.NOT_LOWERED, True)])
def test_the_part_was_already_finished(bed, line):
    said = how_it_ended(ending(bed=bed, complete=True))
    assert "The part was already finished. The app was only moving the bed." in said
    assert (BED in said) == line and "cannot be continued" not in said


def test_the_bed_is_lowered_but_the_part_not_known_to_be_whole():
    said = how_it_ended(ending(bed=P.LOWERED))
    assert "not lowered" not in said and "already finished" not in said and "cannot be continued" in said


def test_nothing_was_printed():
    said = how_it_ended(ending(bed=P.NOT_MOVED, plastic=False))
    assert said.endswith(NOTHING) and "touching" not in said and "continued" not in said
    # It had moved, and may be close to the bed, though nothing was printed.
    assert BED in how_it_ended(ending(plastic=False))


def test_a_part_too_tall_to_lower_the_bed():
    said = how_it_ended(ending(P.CANCELLED, reason="", bed=P.NOT_MOVED))
    assert "The bed was not moved, so the nozzle may be touching the print." in said


def test_heat_that_may_be_on_is_never_called_off():
    said = how_it_ended(ending(heaters_off=False))
    assert "may still be on" in said and "are off" not in said
    assert "The heaters are off now." in how_it_ended(ending(), off_late=True)


# ---- in the window --------------------------------------------------------------------------
def once(window):
    """The strip, the notice and the page under them have no sentence in common."""
    panel = window.printing
    shown = [each.text() for each in (window.halted.label, window.notice.label, window.danger.happened,
                                      panel.ended, panel.ended_detail, panel.press, panel.cool,
                                      panel.cool_detail) if each.isVisible()]
    sentences = [each.strip() for text in shown
                 for each in text.replace("\u200b", "").replace("\n", " ").split(". ") if each.strip()]
    sentences = [each.rstrip(".") for each in sentences]
    assert len(sentences) == len(set(sentences)), sentences


def test_stop_from_another_place_goes_to_print(ready):  # noqa: F811
    window, _ = ready
    panel = begin(ready)
    at(panel, P.PRINTING)
    go(window, places.HELP)
    window.stop.click()
    ended(panel)
    run_until(lambda: carry_on_shown(window))
    assert window.place == places.PRINT and panel.carry_on.isVisible() and not window.halted.isVisible()
    text = panel.ended_detail.text().replace("\u200b", "")
    assert "You pressed STOP." in text and BED in text and HOT in text
    once(window)
    # In other places: one short line, with the same button.
    go(window, places.HELP)
    assert window.halted.isVisible() and "touching" not in window.halted.label.text()
    assert "The print was stopped." in window.halted.label.text() and len(window.halted.label.text()) < 130
    go(window, places.PRINT)
    assert not window.halted.isVisible()
    panel.carry_on.click()
    assert not carry_on_shown(window) and not window.worker.link.gate.stopped
    assert BED in panel.ended_detail.text() and panel.another.isVisible()


def test_no_button_is_chosen_by_itself(ready):  # noqa: F811
    window, _ = ready
    window.activateWindow()
    panel = begin(ready)
    at(panel, P.PRINTING)
    panel.cancel.setFocus()
    window.stop.click()
    ended(panel)
    run_until(lambda: panel.carry_on.isVisible())
    pressed = []
    for button in window.findChildren(QPushButton):
        button.clicked.connect(lambda _=False, button=button: pressed.append(button.text()))
    for key in (Qt.Key.Key_Space, Qt.Key.Key_Return):
        QTest.keyClick(window.focusWidget(), key)
    assert not pressed and not isinstance(window.focusWidget(), QPushButton)
    panel.carry_on.setFocus()
    panel.carry_on.click()
    pressed.clear()
    QTest.keyClick(window.focusWidget(), Qt.Key.Key_Space)
    assert not pressed


def test_a_finished_print_goes_nowhere(ready):  # noqa: F811
    window, _ = ready
    panel = begin(ready)
    go(window, places.HELP)
    assert ended(panel).kind == P.FINISHED
    assert window.place == places.HELP


def test_stop_after_a_finished_print_is_the_strip_as_always(ready):  # noqa: F811
    window, _ = ready
    panel = begin(ready)
    assert ended(panel).kind == P.FINISHED
    go(window, places.PRINT)
    window.stop.click()
    run_until(window.halted.isVisible)
    assert "Stopped by you." in window.halted.label.text() and not panel.carry_on.isVisible()
    window.halted.button.click()
    assert not carry_on_shown(window)


def test_a_later_stop_is_not_about_that_print(ready):  # noqa: F811
    window, _ = ready
    panel = begin(ready)
    at(panel, P.PRINTING)
    window.stop.click()
    ended(panel)
    carry_on(window)
    window.stop.click()
    run_until(window.halted.isVisible)
    assert "Stopped by you." in window.halted.label.text() and not panel.carry_on.isVisible()
    assert HOT in panel.ended_detail.text()             # so the strip leaves it out (Moe)
    assert "hot" not in window.halted.label.text() and "eaters are off" not in window.halted.label.text()
    once(window)
    go(window, places.HELP)
    assert HOT in window.halted.label.text()


def test_the_strip_comes_back_when_that_page_is_gone(ready):  # noqa: F811
    window, path = ready
    panel = begin(ready)
    at(panel, P.PRINTING)
    window.stop.click()
    ended(panel)
    run_until(panel.carry_on.isVisible)
    panel.load(str(path))
    run_until(window.halted.isVisible)
    assert not panel.carry_on.isVisible() and "Stopped by you." in window.halted.label.text()


def test_cooled_after_a_stop(ready):  # noqa: F811
    window, _ = ready
    panel = begin(ready)
    at(panel, P.PRINTING)
    window.stop.click()
    ended(panel)
    carry_on(window)
    cool_down(window)
    says(window, LOWER_FIRST)
    text = panel.ended_detail.text()
    assert HOT not in text and "Let everything cool" not in text and BED in text


def test_doing_only_what_the_page_says_frees_the_part(ready):  # noqa: F811
    """Larry: never "ease the part off" while the nozzle may be in it."""
    window, _ = ready
    panel, bed = begin(ready), window.bed
    at(panel, P.PRINTING)
    window.stop.click()
    ended(panel)
    cool_down(window)
    says(window, LOWER_FIRST)
    text = panel.cool_detail.text
    assert text().startswith("First press Carry on. ") and "Keep the hood closed" in text()
    assert panel.cool.property("role") == "heading"
    assert panel.ended_detail.text().endswith("This print cannot be continued.")        # one thing to do
    panel.carry_on.click()
    run_until(lambda: text().startswith("The nozzle may be touching the print. "))
    assert panel.another.property("role") != "main"     # the next step is another one
    go(window, places.BED)                              # open Bed and press "Bed to bottom"
    run_until(bed.bottom.isEnabled)
    assert bed.bottom.text() == "Bed to bottom" and bed.bottom.isVisible()
    window.connection.port.speed = 5                    # slow enough to look while it goes down
    bed.bottom.click()
    run_until(lambda: "G28 Z" in printer(window).executed[-3:] or window.worker.link.gate.state.homed)
    go(window, places.PRINT)
    if window.worker.doing:                             # sent, but not yet at the bottom
        assert panel.cool.text() == LOWER_FIRST
    window.connection.port.speed = 50
    says(window, cooling.CAN_COME_OFF)
    assert "The bed has been lowered to the bottom." in panel.ended_detail.text() and BED not in panel.ended_detail.text()
    assert "Take the plastic off the bed, then print again" in panel.ended_detail.text()
    assert panel.another.property("role") == "main"
    printer(window).hood_up()                           # and only now the hood
    run_until(lambda: "that is normal" in panel.cool_detail.text())


def test_a_bed_that_does_not_get_there_is_not_down(ready):  # noqa: F811
    window, _ = ready
    panel = begin(ready)
    at(panel, P.PRINTING)
    window.stop.click()
    ended(panel)
    carry_on(window)
    cool_down(window)
    says(window, LOWER_FIRST)
    printer(window).hood_up()                           # it refuses: the hood is not down
    window.worker.submit(B.to_bottom, "Sending the bed to the bottom")
    run_until(lambda: not window.worker.doing, 40)
    printer(window).close_hood()
    says(window, LOWER_FIRST)


def test_a_part_as_tall_as_the_printer_is_not_sent_down(ready):  # noqa: F811
    """At the bottom it could still touch: the app does not lower the bed under it either."""
    window, _ = ready
    panel = begin(ready)
    at(panel, P.PRINTING)
    job = panel._job
    size = job.check.summary.size[:2] + (window.worker.limits.z_bottom - 1,)
    panel._job = replace(job, check=replace(job.check, summary=replace(job.check.summary, size=size)))
    assert not panel._fits_under()
    window.stop.click()
    ended(panel)
    cool_down(window)
    says(window, cooling.CAN_COME_OFF)
    assert panel.cool_detail.text().endswith(MAY_TOUCH) and "Bed to bottom" not in panel.cool_detail.text()
    assert "Take the plastic off the bed" in panel.ended_detail.text()


def test_carry_on_just_after_a_restart(ready):  # noqa: F811
    """The app then hears of that same restart again, and stops again. Said once (Moe)."""
    window, _ = ready
    panel = begin(ready)
    go(window, places.PRINT)
    at(panel, P.PRINTING)
    with window.connection.port.lock:
        printer(window).reset()
    ended(panel)
    run_until(panel.carry_on.isVisible)
    window.worker.supervisor._restarts_seen = -1        # as if it had not looked yet
    panel.carry_on.click()
    run_until(lambda: window.worker.supervisor._restarts_seen != -1)
    run_until(lambda: window.worker.link.gate.stopped and panel.carry_on.isVisible())
    assert not window.halted.isVisible() and not window.notice.isVisible()
    assert "The printer restarted by itself." in panel.ended_detail.text()
    carry_on(window)
    with window.connection.port.lock:                   # a new one is news, even here
        printer(window).reset()
    run_until(window.halted.isVisible)
    assert "restarted by itself" in window.halted.label.text() and not panel.carry_on.isVisible()


def test_a_finished_print_is_as_before(ready):  # noqa: F811
    window, _ = ready
    panel = begin(ready)
    assert ended(panel).kind == P.FINISHED
    cool_down(window)
    says(window, cooling.CAN_COME_OFF)


def test_carry_on_does_not_sound_like_going_on_with_the_print(ready):  # noqa: F811
    window, _ = ready
    panel = begin(ready)
    at(panel, P.PRINTING)
    window.stop.click()
    ended(panel)
    run_until(panel.carry_on.isVisible)
    assert panel.press.text() == ("Press Carry on to use the printer again. It does not continue this print.")
    assert "\n\n" not in panel.ended_detail.text()
    go(window, places.HELP)
    assert window.halted.label.text() == ("The print was stopped. The Print page says what happened. Press "
                                          "Carry on to use the printer again.")


def test_the_strip_calls_a_failed_print_failed(ready):  # noqa: F811
    window, _ = ready
    panel = begin(ready)
    at(panel, P.PRINTING)
    with window.connection.port.lock:
        printer(window).reset()
    assert ended(panel).kind == P.FAILED
    run_until(panel.carry_on.isVisible)                     # the Print page opens by itself
    go(window, places.HELP)
    assert window.halted.isVisible()
    assert window.halted.label.text() == ("The print has failed. The Print page says what happened. Press "
                                          "Carry on to use the printer again.")


def test_the_bar_and_the_page_agree_on_how_old_a_reading_is(ready, monkeypatch):  # noqa: F811
    window, _ = ready
    panel, bar = begin(ready), window.temperatures.nozzle
    ended(panel)
    says(window, "Not yet")
    start, more = panel._now(), [0.0]
    real = time.clock_gettime
    zero = real(time.CLOCK_MONOTONIC)
    monkeypatch.setattr(type(panel), "clock", staticmethod(
        lambda: start + real(time.CLOCK_MONOTONIC) - zero + more[0]))
    monkeypatch.setattr(temperatures, "now", lambda: real(time.CLOCK_MONOTONIC) + more[0])
    printer(window).hood_up()
    says(window, cooling.CANNOT_TELL)
    run_until(lambda: "Close the hood" in panel.cool_detail.text())
    assert "Live" not in bar.age.text() and not bar.value.isEnabled()       # not even for a moment
    assert "less than a minute ago" in panel.cool_detail.text() and "second" in bar.age.text()
    for minutes in (1, 2, 5):
        more[0] = minutes * 60 + 2
        window.temperatures._tick()
        panel._show_cooling()
        ago = f"{minutes} min" if minutes > 1 else "1 min"
        assert f"nozzle {panel._cooling.nozzle.degrees} °C, {ago}" in panel.cool_detail.text()
        assert f"{ago} ago" in bar.age.text()
        assert (bar.value.text() == "--") == (minutes >= 2)
        if minutes >= 2:
            assert bar.age.text() == f"Was {panel._cooling.nozzle.degrees} °C, {ago} ago"


def test_cancelled_before_any_plastic(ready):  # noqa: F811
    window, _ = ready
    panel = begin(ready)
    at(panel, P.WARMING["bed"])
    panel.cancel.click()
    panel.yes.click()
    assert ended(panel).kind == P.CANCELLED
    assert NOTHING in panel.ended_detail.text() and HOT in panel.ended_detail.text()
    cool_down(window)
    run_until(lambda: HOT not in panel.ended_detail.text())
    assert NOTHING in panel.ended_detail.text() and not panel.cool.isVisible()


def test_cable_out_and_back_says_what_happened_once(ready):  # noqa: F811
    window, _ = ready
    panel = begin(ready)
    at(panel, P.PRINTING)
    window.connection.port.unplug()
    ended(panel)
    run_until(window.danger.isVisible)
    window.connection.port.plug_in()
    run_until(lambda: carry_on_shown(window) and not window.danger.isVisible(), 30)
    text = panel.ended_detail.text().replace("\u200b", "")
    assert "The heaters are off now." in text and "Lost the connection" in text and BED in text
    assert "till trying" not in text + window.halted.label.text() + window.notice.label.text()
    once(window)


def test_never_still_trying_and_off_in_one_message(connected):
    """Without a print: the strip says it, with the first reason."""
    heat(connected, "M104 S190")
    run_until(lambda: "Heating" in connected.temperatures.nozzle.target.text())
    connected.connection.port.unplug()
    run_until(connected.danger.isVisible, 20)
    connected.connection.port.plug_in()
    run_until(lambda: connected.halted.isVisible() and not connected.danger.isVisible(), 30)
    said = connected.halted.label.text()
    assert said.startswith("The heaters are off now. What happened: ") and "till trying" not in said
    assert "onnection" in said


def test_cable_out_after_the_stop(ready):  # noqa: F811
    window, _ = ready
    panel = begin(ready)
    at(panel, P.PRINTING)
    window.stop.click()
    ended(panel)
    run_until(panel.carry_on.isVisible)
    window.connection.port.unplug()
    run_until(lambda: window.worker.link.state == L.DISCONNECTED and not panel.carry_on.isVisible())
    run_until(lambda: "Connecting again restarts the printer" in panel.ended_detail.text())
    assert NOT_ANY_MORE not in (window.notice.label.text() if window.notice.isVisible() else "")
    once(window)


def test_the_app_cannot_tell_how_hot_it_is(ready):  # noqa: F811
    window, _ = ready
    panel = begin(ready)
    go(window, places.PRINT)
    ended(panel)
    says(window, "Not yet")
    printer(window).hood_up()
    says(window, cooling.CANNOT_TELL)
    run_until(lambda: "Close the hood" in panel.cool_detail.text())
    assert panel.cool.property("role") == "heading" and panel.ended.property("role") == "strong"
    assert panel.cool_detail.text().startswith("Treat the nozzle and the bed as hot. ")
    window.connection.port.unplug()
    run_until(lambda: "The printer is not connected." in panel.cool_detail.text())
    assert "hood" not in panel.cool_detail.text()


def test_stop_and_the_page_in_the_smallest_window(ready):  # noqa: F811
    window, _ = ready
    window.resize(1, 1)
    panel = begin(ready)
    at(panel, P.PRINTING)
    window.stop.click()
    ended(panel)
    run_until(panel.carry_on.isVisible)
    assert window.stop.isVisible()
    assert window.rect().contains(where(window, window.stop))
    for each in (panel.ended, panel.ended_detail, panel.press, panel.carry_on):
        assert each.width() <= window._scroll.viewport().width()


def test_a_nozzle_that_stayed_too_cool_for_abs_gets_the_advice(window):
    """The page makes its own sentences: the advice has to find what happened in them."""
    class Job:
        name, material = "part.gcode", "ABS"
    panel = window.printing
    panel._ending = ending(P.FAILED, reason="The nozzle only got to 225 C, not to 230 C.")
    for material, advice in (("ABS", plastics.too_cool("ABS", panel._ending.reason)), ("PLA", "")):
        Job.material, panel._job = material, Job
        panel._show_ended()
        said = panel.ended_detail.text().replace("\u200b", "")
        assert bool(advice) == (material == "ABS") and said.endswith(advice or "from the beginning.")
    panel._job = panel._ending = None
