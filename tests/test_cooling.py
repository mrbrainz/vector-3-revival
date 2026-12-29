"""When the part can come off: the rules, then the window with the pretend printer."""
import pytest
from app_helpers import carry_on, go, printer, run_until
from test_printing_panel import at, begin, choose, ended, ready  # noqa: F401  (a fixture)

from vector3 import cooling as C
from vector3 import link as L
from vector3 import places
from vector3 import printjob as P
from vector3.fake_printer import FakePort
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
    assert Told(31, 52).read(30, 49, times=5).kind == C.WAITING
    assert Told(31, 52).read(29, 50, times=5).kind == C.WAITING
    assert Told(31, 52).read(29, 49, times=5).kind == C.COOL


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


# ---- in the window -----------------------------------------------------------
def titles(told):
    return [title for title, _ in told]


def cool_down(window, bed=24, nozzle=24):
    """As if the half hour had passed: the sped-up printer takes a minute or more."""
    cooling = window.printing._cooling
    for sensor in (cooling.bed, cooling.nozzle):
        sensor.at -= 3600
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
