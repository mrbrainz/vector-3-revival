"""When the part can come off: the rules, then the window with the pretend printer."""
import math
import re
from pathlib import Path

import pytest
from app_helpers import carry_on, go, printer, run_until
from test_printing_panel import at, begin, choose, ended, ready  # noqa: F401  (a fixture)

from vector3 import cooling as C
from vector3 import link as L
from vector3 import places, went_wrong
from vector3 import printjob as P
from vector3.fake_printer import FakePort
from vector3.gate import Limits
from vector3.panels import filament, guide
from vector3.worker import Reading


class Told:
    """A Cooling, fed one reading a second."""

    def __init__(self, bed=50, nozzle=190):
        self.now, self.it = 1000.0, C.Cooling("part.gcode", "port")
        self.read(bed, nozzle)
        self.it.begin()

    def read(self, bed, nozzle, times=1, seconds=1.0, heat=(0, 0)):
        for _ in range(times):
            self.now += seconds
            self.it.read(Reading(nozzle, bed, *heat, homed=True), self.now)
        return self.say()

    def say(self, trouble="", busy=""):
        return self.it.say(self.now, trouble, busy)

    def cooled(self):
        """As slowly as a real one."""
        for bed, nozzle in ((45, 120), (40, 70), (35, 45), (31, 35)):
            assert self.read(bed, nozzle, seconds=300).kind != C.COOL
        assert self.read(29, 30, seconds=300, times=1).kind != C.COOL      # one is not enough
        return self.read(29, 30, times=3)


def test_the_bed_counts_down_to_30():
    told = Told()
    assert told.say().kind == C.UNKNOWN             # nothing read since the print ended
    heat = told.read(47, 150, seconds=60)
    assert heat.kind == C.WAITING and "47 °C" in heat.heading
    assert "under 30 °C" in heat.detail and "under 50 °C" in heat.detail and "33 minutes" in heat.detail
    heat = told.cooled()
    assert (heat.kind, heat.heading) == (C.COOL, C.CAN_COME_OFF) and "29 °C" in heat.detail


def test_exactly_30_and_50_are_not_under():
    for bed, nozzle, kind in ((30, 49, C.WAITING), (29, 50, C.WAITING), (29, 49, C.COOL)):
        assert Told(31, 52).read(bed, nozzle, times=5, seconds=9).kind == kind


def test_never_while_the_nozzle_is_hot():
    told = Told(31, 90)
    heat = told.read(28, 80, times=5)
    assert heat.kind == C.WAITING and "nozzle is at 80 °C" in heat.heading and "hood" in heat.detail


def test_one_degree_up_and_down_does_not_take_it_back():
    told = Told()
    told.cooled()
    assert told.read(30, 31).kind == told.read(29, 31).kind == C.COOL
    assert told.read(31, 31).kind == C.WAITING


@pytest.mark.parametrize("bed, nozzle", [(0, 100), (2, 100), (22, 100), (45, 0), (45, 20), (999, 100),
                                         (-14, 100)])
def test_odd_readings_are_never_cool(bed, nozzle):
    told = Told(47, 110)
    heat = told.read(bed, nozzle, times=10)
    assert heat.kind == C.UNKNOWN and "does not look right" in heat.detail
    assert "bed 47 °C" in heat.detail or "bed 45 °C" in heat.detail     # only what was believable
    assert told.read(46, 90).kind == C.WAITING                          # and it recovers


def test_no_bed_reading_goes_stale():
    told = Told()
    told.cooled()
    assert told.read(None, 30, times=5).kind == C.COOL
    heat = told.read(None, 30, times=10)
    assert heat.kind == C.UNKNOWN and "no new bed reading" in heat.detail
    assert told.read(29, 30).kind == C.WAITING                          # not at the first one back
    assert told.read(29, 30, times=3).kind == C.COOL


def test_losing_the_printer_is_never_cool():
    told = Told()
    told.cooled()
    told.it.announced = True
    heat = told.say(C.HOOD_UP)
    assert heat.kind == C.UNKNOWN and "that is normal" in heat.detail and "as hot" not in heat.detail
    heat = told.say("The printer is not connected.")
    assert heat.kind == C.UNKNOWN and "as hot" in heat.detail
    assert told.say().kind == C.UNKNOWN             # back, but nothing read yet
    assert told.read(29, 30).kind == C.WAITING


def test_lifting_the_hood_early_says_to_treat_it_as_hot():
    told = Told()
    told.read(45, 120)
    heat = told.say(C.HOOD_UP)
    assert heat.kind == C.UNKNOWN and "as hot" in heat.detail and "Close the hood" in heat.detail


def test_heat_or_another_job_is_not_a_time_to_reach_in():
    told = Told()
    told.cooled()
    assert "nozzle is being heated" in told.read(29, 30, heat=(190, 0)).heading
    assert "bed is being heated" in told.read(29, 30, heat=(0, 50)).heading
    told.read(29, 30)
    assert told.say(busy="The paper test is using the printer.").kind == C.WAITING


# ---- a nozzle sensor that is wrong -------------------------------------------
# When the owner's printer read under 50 C, in seconds after the heat went off (December 2026).
MEASURED = [(191, 548), (185, 523), (181, 504), (192, 413), (165, 416), (84, 211), (79, 219)]


def test_the_shortest_time_is_longer_than_the_slowest_real_cooling():
    for hottest, seconds in MEASURED:
        assert seconds * 1.15 < C.seconds_to_cool(hottest) < 660
    assert C.seconds_to_cool(230) < 12 * 60 and C.seconds_to_cool(50) == 0
    # Under a warm hood, and even 5 C warmer around it than that, it is still only warm.
    assert 35 + (191 - 35) * math.exp(-C.seconds_to_cool(191) / 290) < 53


def test_the_words_name_a_shortest_time_that_is_long_enough():
    limits = Limits()
    hottest = max(limits.materials[name].nozzle for name in limits.materials)
    assert C.seconds_to_cool(hottest) <= C.HANDS_MINUTES * 60
    at_least = f"at least {C.HANDS_MINUTES} minutes"
    for words in (*filament.BEFORE.values(), *filament.FINISHED.values(), *filament.POOR.values()):
        assert at_least in words and "under 50 °C" in words
    assert any(at_least in text for _, text in guide.STEPS)
    for problem in went_wrong.PROBLEMS:         # with the power off nobody can read a temperature
        assert all(at_least in step.how for step in problem.steps if " cool first" in step.how
                   or "off and let it cool" in step.how)
    lines = (Path(__file__).parents[1] / "docs" / "guide.md").read_text(encoding="utf-8").splitlines()
    told = [line for line in lines if re.search(r"(below|under) 50 °C", line)]
    assert len(told) == 5 and all(at_least in line for line in told)


def slowest(seconds, hottest):
    """The real nozzle: slower than any that was measured."""
    return 25 + (hottest - 25) * math.exp(-seconds / 300)


SENSORS = {
    "stuck": lambda real, seconds: 40,
    "stuck later": lambda real, seconds: real if seconds < 100 else 45,
    "slips out": lambda real, seconds: max(24, real - 40 * seconds / 10),
    "jumps": lambda real, seconds: 30 if seconds % 20 < 8 else real,
    "drifts": lambda real, seconds: max(20, real - seconds / 3),
    "gone for a while": lambda real, seconds: None if 60 < seconds < 200 else 40,
}


@pytest.mark.parametrize("bed", [20, 25, 30, 35, 40, 50, 60])
@pytest.mark.parametrize("hottest", [190, 210, 230])
@pytest.mark.parametrize("wrong", SENSORS)
def test_a_wrong_sensor_never_brings_the_words_early(wrong, hottest, bed):
    told = Told(bed, hottest)
    told.read(bed, hottest, times=60, heat=(hottest, bed))
    told.it.begin()
    for seconds in range(1, 1000):
        real = slowest(seconds, hottest)
        shown = SENSORS[wrong](real, seconds)
        cold = 22 + (bed - 22) * math.exp(-seconds / 1500) if bed > 22 else bed
        heat = told.read(int(cold), None if shown is None else int(shown))
        assert heat.kind != C.COOL or real < 50, (seconds, real)
        assert "come off now" not in heat.heading or heat.kind == C.COOL


def test_it_says_why_it_waits_and_for_how_long():
    told = Told(25, 190)
    told.read(25, 190, heat=(190, 0))
    told.it.begin()
    for seconds in range(500):
        heat = told.read(25, int(25 + 165 * math.exp(-seconds / 250)))
    assert (heat.kind, heat.heading) == (C.WAITING, "Not yet: the nozzle needs more time")
    assert all(words in heat.detail for words in ("reads 47", "about 11 minutes", "about 3 minutes more"))
    assert told.read(25, 46, times=100).kind == C.WAITING
    assert "about a minute more" in told.say().detail
    assert told.read(25, 45, times=50).kind == C.COOL


def test_heat_that_comes_on_again_starts_the_time_again():
    nozzle = C.Nozzle()
    nozzle.read(190, 0, 190)
    assert nozzle.seconds_left(5000) == C.seconds_to_cool(190)      # not while it is hot
    for now in range(1, 700):
        nozzle.read(int(slowest(now, 190)) if now < 650 else 40, now)
    assert nozzle.cool
    nozzle.read(41, 701, 210)                   # set hotter, and perhaps the sensor missed it
    for now in range(702, 712):
        nozzle.read(41, now)
    assert not nozzle.cool and 660 < nozzle.seconds_left(712) < C.seconds_to_cool(210)


def test_the_time_counts_from_the_first_reading_without_heat():
    """Not from the last one with heat: nobody knows how long it was still on."""
    nozzle = C.Nozzle()
    nozzle.read(190, 0, 190)
    nozzle.read(190, 500)
    assert nozzle.seconds_left(500) == pytest.approx(C.seconds_to_cool(190))
    nozzle.heat_ended()
    nozzle.read(150, 600)
    assert nozzle.off_since == 600


# ---- in the window -----------------------------------------------------------
def titles(told):
    return [title for title, _ in told]


def cool_down(window, bed=24, nozzle=24):
    """As if the half hour had passed: the sped-up printer takes a minute or more."""
    cooling = window.printing._cooling
    run_until(lambda: None not in (cooling.nozzle.off_since, cooling.bed.off_since))
    for sensor in (cooling.bed, cooling.nozzle):
        sensor.at -= 3600
        sensor.off_since -= 3600
    with window.connection.port.lock:
        printer(window).bed.temp, printer(window).nozzle.temp = bed, nozzle


def says(window, words):
    if window.place != places.PRINT:
        go(window, places.PRINT)
    run_until(lambda: words in window.printing.cool.text() and window.printing.cool.isVisibleTo(window.printing))


def finished(ready):
    window, _ = ready
    panel = begin(ready)
    assert ended(panel).kind == P.FINISHED
    return window, panel


def test_finished_then_cool_each_told_once_in_the_background(ready, told):
    window, _ = ready
    panel = begin(ready)
    window.hide()
    assert ended(panel).kind == P.FINISHED
    says(window, "Not yet")
    assert titles(told) == ["The print is finished"] and "part.gcode" in told[0][1]
    assert panel.ended_detail.text() == "The heaters are off."      # the rest is said better below
    cool_down(window)
    says(window, C.CAN_COME_OFF)
    reads = printer(window)._temp_reads
    run_until(lambda: printer(window)._temp_reads > reads + 10)
    assert titles(told) == ["The print is finished", C.CAN_COME_OFF]


# ---- a bed sensor that is wrong ----------------------------------------------
def bed_after(seconds, hottest, tau=1800, room=20):
    """The real bed. 1800 is the owner's slowest: 50 C to under 30 in 31 minutes."""
    return room + (hottest - room) * math.exp(-seconds / tau)


def test_the_shortest_time_for_the_bed():
    from_50 = C.seconds_until_not_hot(50) / 60
    assert 6.3 * 1.2 < from_50 < 10         # really under 45 after 4.1 to 6.3 minutes...
    # ...and under 30 after 24 to 31, which a good sensor may say: also a bed of 60 that cools as
    # fast as the fastest, and with a reading that went a little over.
    for hottest in (50, 54, 60, 64):
        seconds = C.seconds_until_not_hot(hottest)
        assert bed_after(seconds, hottest) < 45 and bed_after(seconds, hottest, tau=1300) > 30
    assert C.seconds_until_not_hot(45) == C.seconds_until_not_hot(20) == 0
    for hottest in (75, 80, 90, 110):       # nobody knows: clearly too long, in a warm room too
        seconds = C.seconds_until_not_hot(hottest)
        assert seconds > 3600 and bed_after(seconds, hottest, room=28) < 45


BED_SENSORS = {
    "stuck": lambda real, seconds: 25,
    "stuck later": lambda real, seconds: real if seconds < 300 else 29,
    "slips out": lambda real, seconds: max(22, real - seconds / 5),
    "jumps": lambda real, seconds: 24 if seconds % 20 < 8 else real,
    "drifts": lambda real, seconds: max(20, real - seconds / 30),
    "gone for a while": lambda real, seconds: None if 60 < seconds < 900 else 25,
}


@pytest.mark.parametrize("bed, plastic, nozzle", [(50, "PLA", 190), (60, "PLA", 210), (80, "ABS", 230),
                                                  (90, "ABS", 230)])
@pytest.mark.parametrize("wrong", BED_SENSORS)
def test_a_wrong_bed_sensor_never_brings_the_words_early(wrong, bed, plastic, nozzle):
    told = Told(bed, nozzle)
    told.read(bed, nozzle, times=60, heat=(nozzle, bed))
    told.it.begin()
    for seconds in range(1, 6000):
        real = bed_after(seconds, bed)
        shown = BED_SENSORS[wrong](real, seconds)
        heat = told.read(None if shown is None else int(shown), int(slowest(seconds, nozzle)))
        assert heat.kind != C.COOL or real < 45, (seconds, real)


@pytest.mark.parametrize("bed", [35, 50, 60])
def test_a_normal_pla_print_is_not_held_up(bed):
    """With good sensors, and a bed as fast as the fastest: the bed's reading decides."""
    told = Told(bed, 200)
    told.read(bed, 200, times=60, heat=(200, bed))
    told.it.begin()
    under = None
    for seconds in range(1, 4000):
        real = int(bed_after(seconds, bed, tau=1300))
        heat = told.read(real, int(slowest(seconds, 200)))
        if under is None and real < 30:
            under = seconds
        assert "bed needs more time" not in heat.heading
        if heat.kind == C.COOL:
            break
    assert heat.kind == C.COOL and seconds == max(under + 2, math.ceil(C.seconds_to_cool(200)) + 1)


def test_the_words_for_a_bed_that_was_timed():
    told = Told(50, 190)
    told.read(50, 190, heat=(190, 50))
    told.it.begin()
    for seconds in range(4 * 60):
        heat = told.read(max(25, 50 - seconds // 6), int(slowest(seconds, 190)))
    assert heat.heading == "Not yet: the bed needs more time"
    assert "this printer's bed cannot cool that fast. So wait about 5 minutes more." in heat.detail


def test_it_says_that_the_bed_needs_more_time():
    told = Told(80, 230)
    told.read(80, 230, heat=(230, 80))
    told.it.begin()
    for seconds in range(20 * 60):
        heat = told.read(25, int(slowest(seconds, 230)))
    assert (heat.kind, heat.heading) == (C.WAITING, "Not yet: the bed needs more time")
    assert heat.detail == ("It reads 25 °C already, but a sensor can be wrong, and nobody has timed this "
                           "printer's bed from this hot yet. To be safe, wait about 49 minutes more. "
                           + C.HOOD)
    assert told.read(25, 30, times=49 * 60).kind == C.COOL


@pytest.mark.parametrize("bed", [20, 35])
def test_a_stuck_sensor_and_a_cold_bed(ready, told, bed):
    """B104: a minute after the print it said that the part can come off, at 138 C."""
    window, path = ready
    printer(window).bed.temp = bed - 3
    path.write_text(path.read_text().replace("S50", f"S{bed}"))
    window, panel = finished(ready)
    printer(window).nozzle.stuck_at = 40
    says(window, "needs more time")
    run_until(lambda: panel.cool.text() == C.CAN_COME_OFF, 60)
    assert printer(window).nozzle.temp < 50
    assert titles(told) == ["The print is finished", C.CAN_COME_OFF]


def test_a_stuck_bed_sensor_on_the_page(ready, told):
    window, panel = finished(ready)
    printer(window).bed.stuck_at = 25
    says(window, "the bed needs more time")
    cool_down(window)
    says(window, C.CAN_COME_OFF)


def test_lifting_the_hood(ready, told):
    window, panel = finished(ready)
    cool_down(window, bed=40)
    says(window, "Not yet: the bed is at")
    printer(window).hood_up()
    says(window, C.CANNOT_TELL)
    run_until(lambda: "Close the hood" in panel.cool_detail.text())
    assert "as hot" in panel.cool_detail.text()
    with window.connection.port.lock:
        printer(window).bed.temp = 24
    run_until(lambda: window.worker.link.state == L.NOT_ANSWERING)
    assert titles(told) == ["The print is finished"]
    printer(window).close_hood()
    says(window, C.CAN_COME_OFF)
    printer(window).hood_up()
    says(window, C.CANNOT_TELL)
    run_until(lambda: "that is normal" in panel.cool_detail.text())
    printer(window).close_hood()
    says(window, C.CAN_COME_OFF)
    assert titles(told) == ["The print is finished", C.CAN_COME_OFF]


def test_cable_out_after_the_print(ready, told):
    window, panel = finished(ready)
    cool_down(window)
    window.connection.port.unplug()
    says(window, C.CANNOT_TELL)
    run_until(lambda: "not connected" in panel.cool_detail.text())
    assert titles(told)[0] == "The print is finished"


def test_a_fault_is_told_once(ready, told):
    window, _ = ready
    panel = begin(ready)
    at(panel, P.PRINTING)
    window.connection.port.unplug()
    assert ended(panel).kind == P.FAILED
    assert titles(told) == ["The print has failed"] and "power switch" in told[0][1]
    says(window, C.CANNOT_TELL)
    window.connection.port.plug_in()
    run_until(lambda: panel._ending.heaters_off)
    says(window, "Not yet")
    assert titles(told) == ["The print has failed"]


def test_your_own_stop_is_no_failure_but_still_counts_down(ready, told):
    window, _ = ready
    panel = begin(ready)
    at(panel, P.PRINTING)
    window.stop.click()
    assert ended(panel).kind == P.STOPPED
    says(window, "Not yet")
    cool_down(window)
    says(window, "Lower the bed first")             # it stopped in the middle, in the print
    assert titles(told) == ["The print has cooled"] and "Lower the bed" in told[0][1]
    carry_on(window)
    window.bed.bottom.click()
    says(window, C.CAN_COME_OFF)
    assert titles(told) == ["The print has cooled", C.CAN_COME_OFF]


def test_cancelled_before_any_plastic_has_no_part(ready, told):
    window, _ = ready
    panel = begin(ready)
    at(panel, P.WARMING["bed"])
    panel.cancel.click(), panel.yes.click()
    assert ended(panel).kind == P.CANCELLED
    assert not panel.cool.isVisibleTo(panel) and not told


def test_closing_the_app_is_no_failure(ready, told):
    window, _ = ready
    panel = begin(ready)
    at(panel, P.PRINTING)
    window.close_without_asking()
    run_until(lambda: not window.isVisible() and panel._ending is not None, 30)
    assert not told


def test_another_file_keeps_the_countdown_and_another_print_ends_it(ready, told):
    window, path = ready
    _, panel = finished(ready)
    choose(window, path)
    says(window, "Not yet")
    assert "last print, part.gcode" in panel.cool_detail.text()
    old = panel._cooling
    cool_down(window, bed=40)
    panel.accept.click(), panel.clear_bed.click()
    run_until(panel.print.isEnabled)
    panel.print.click()
    assert panel._cooling is not old and not panel.cool.isVisibleTo(panel)
    window.stop.click()
    ended(panel)
    assert C.CAN_COME_OFF not in titles(told)


def test_another_printer_ends_the_countdown(ready, told):
    window, panel = finished(ready)
    says(window, "Not yet")
    old = window.connection.port
    old.unplug()
    run_until(lambda: window.worker.link.state == L.DISCONNECTED)
    with FakePort(speed=25) as other:
        done = window.worker.connect_to(other.path)
        run_until(done.done)
        done.result()
        run_until(lambda: not panel.cool.isVisibleTo(panel))
        assert panel._cooling is None and C.CAN_COME_OFF not in titles(told)
        window.worker.disconnect_printer()
        run_until(lambda: window.worker.link.state == L.DISCONNECTED)
