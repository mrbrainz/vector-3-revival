"""ABS, on the pretend printer.

What must hold: hotter than PLA, no false alarm, and every real fault still caught. Up to PLA's
own limit, exactly the rules of before, whatever plastic is chosen.
"""
import re
import subprocess
import time
from pathlib import Path

import pytest
from app_helpers import go, printer, run_until
from fixtures.hot_runs import RUNS
from test_app import abs_locked      # noqa: F401  (a fixture)
from test_printing_panel import SPEED, at, begin, choose, ended
from test_printjob import BODY, END, START
from test_slicer_presets import PRUSASLICER, cube, paper_test

from vector3 import cooling, filecheck, gate, places, plastics, printjob
from vector3.fake_printer import TICK, FakePrinter
from vector3.gate import Gate, Limits, Refused
from vector3.panels import past
from vector3.safety import HeaterWatch

MOST = 230


@pytest.fixture
def limits():
    return Limits()


@pytest.fixture
def on_abs(connected):
    """The whole app, connected, with ABS chosen by its button."""
    connected.material.buttons["ABS"].click()
    run_until(lambda: connected.worker.link.gate.material.name == "ABS")
    return connected


def watch(limits, hot=True):
    rules = limits.watchdog
    return HeaterWatch("nozzle", limits.cutoff["nozzle_over"], limits.cutoff["nozzle_idle"],
                       rules["nozzle_rise"], rules["nozzle_fall"], rules["fall_seconds"],
                       limits.after_off, limits.hot if hot else None)


def second(heater):
    for _ in range(round(1 / TICK)):
        heater.step()


def heated(watch, target, until, weak=False):
    """(nozzle, seconds) once it reads `until`, with the watchdog looking on from cold."""
    nozzle, now = FakePrinter().nozzle, 0
    if weak:                    # can hardly get there, like the real one, which stopped at 234
        nozzle.loss = nozzle.power / (247 - 22)
    nozzle.target = target
    while nozzle.reading < until:
        assert watch.check(now, nozzle.reading, target) is None
        second(nozzle)
        now += 1
    return nozzle, now


def after_stop(watch, nozzle, now, seconds=300):
    """(seconds until the alarm or None, the hottest reading)."""
    watch.check(now, nozzle.reading, watch.target)
    nozzle.target, top = 0, 0
    for since in range(1, seconds):
        top = max(top, nozzle.reading)
        if watch.check(now + since, nozzle.reading, 0):
            return since, top
        second(nozzle)
    return None, top


# ---- heating ------------------------------------------------------------------
@pytest.mark.parametrize("name", RUNS)
def test_the_real_hot_runs_are_no_longer_stopped(limits, name):
    target, readings = RUNS[name]
    old, new = watch(limits, hot=False), watch(limits)
    assert any(old.check(now, reading, target) for now, reading in readings)
    assert not any(new.check(now, reading, target) for now, reading in readings)


@pytest.mark.parametrize("weak", [False, True])
def test_heating_and_holding_is_no_alarm(limits, weak):
    for target in range(211, MOST + 1):
        look = watch(limits)
        nozzle, now = heated(look, target, target - 3, weak)
        for more in range(200):
            assert look.check(now + more, nozzle.reading, target) is None, (target, weak)
            second(nozzle)


def test_a_nozzle_that_cannot_get_there_says_how_hot_it_got(limits):
    look = watch(limits)
    said = [look.check(now, min(215, 22 + 2 * now), MOST) for now in range(200)]
    first = next(filter(None, said))
    assert first == "The nozzle only got to 215 C, not to 230 C."


def test_cut_off_ten_above_the_setting(limits):
    look = watch(limits)
    assert look.check(0, 228, MOST) is None and look.check(1, 240, MOST) is None
    assert "too hot" in look.check(2, 241, MOST)


# ---- faults, from every temperature ---------------------------------------------
def fault(look, nozzle, now, target, reads, seconds=900):
    """Seconds until it is caught. `reads(since)` is what the sensor says."""
    for since in range(seconds):
        if look.check(now + since, reads(since), target):
            return since
        second(nozzle)
    return None


def test_a_heater_stuck_on_is_cut_off_before_241(limits):
    for reading in range(25, MOST, 5):
        look = watch(limits)
        nozzle, now = heated(look, MOST, reading)
        nozzle.stuck_on = True
        assert fault(look, nozzle, now, MOST, lambda _: nozzle.reading) is not None
        assert nozzle.reading <= 242, reading


def test_a_dead_heater_is_caught(limits):
    for reading in range(25, MOST, 5):
        look = watch(limits)
        nozzle, now = heated(look, MOST, reading)
        nozzle.broken = True
        assert fault(look, nozzle, now, MOST, lambda _: nozzle.reading) <= 90, reading


@pytest.mark.parametrize("cools", [5, 20, 60, 200])
def test_a_sensor_that_slips_out_is_caught_sooner_than_by_the_old_rule(limits, cools):
    """It reads less and less, and the printer heats harder and harder. `cools`: how slowly."""
    hottest = {True: 0, False: 0}
    for hot in hottest:
        for reading in range(25, MOST, 3):
            look = watch(limits, hot)
            nozzle, now = heated(watch(limits), MOST, reading)
            look.check(now, reading, MOST)

            def reads(since):
                nozzle.stuck_at = 22 + (reading - 22) * (1 - 1 / cools) ** since
                return nozzle.reading
            assert fault(look, nozzle, now, MOST, reads) is not None, (hot, reading)
            hottest[hot] = max(hottest[hot], nozzle.temp)
    assert hottest[True] <= hottest[False]


def test_a_sensor_that_sticks_while_heating_is_caught_within_a_minute(limits):
    for reading in range(25, MOST - 8):
        look = watch(limits)
        nozzle, now = heated(look, MOST, reading)
        stuck = nozzle.stuck_at = nozzle.reading
        if stuck < MOST - 3:            # after that it only looks as if it had arrived, as with PLA
            assert fault(look, nozzle, now, MOST, lambda _: stuck) <= 61, reading


def test_an_unplugged_sensor_is_caught_at_the_second_reading(limits):
    look = watch(limits)
    heated(look, MOST, 220)
    assert look.check(500, 0, MOST) is None and "sensor" in look.check(501, 0, MOST)


# ---- after Stop -------------------------------------------------------------------
@pytest.mark.parametrize("target", [211, 220, MOST])
def test_a_stop_at_any_temperature_is_no_alarm(limits, target):
    for reading in range(22, target + 1):
        look = watch(limits)
        nozzle, now = heated(look, target, reading)
        assert after_stop(look, nozzle, now)[0] is None, reading


def test_stuck_on_after_a_stop_is_always_caught(limits):
    for reading in range(25, MOST + 1, 3):
        look = watch(limits)
        nozzle, now = heated(look, MOST, reading)
        nozzle.stuck_on = True
        when, top = after_stop(look, nozzle, now)
        assert when is not None and when <= 45 and top <= 253, (reading, when, top)


@pytest.mark.parametrize("lower", [190, 210])
@pytest.mark.parametrize("wait", [1, 3, 5, 10, 30])
def test_turned_down_and_then_off_is_no_alarm(limits, lower, wait):
    """While it is still on its way up, so the reading goes on past PLA's 225."""
    for reading in range(195, MOST + 1):
        look = watch(limits)
        nozzle, now = heated(look, MOST, reading)
        nozzle.target = lower
        for since in range(wait):
            assert look.check(now + since, nozzle.reading, lower) is None, reading
            second(nozzle)
        assert after_stop(look, nozzle, now + wait)[0] is None, reading


@pytest.mark.parametrize("lower", [190, 210])
def test_stuck_on_when_turned_down_and_then_off_is_caught(limits, lower):
    for reading in range(195, MOST + 1, 5):
        look = watch(limits)
        nozzle, now = heated(look, MOST, reading)
        nozzle.stuck_on, nozzle.target = True, lower
        assert look.check(now, nozzle.reading, lower) is None
        second(nozzle)
        when, top = after_stop(look, nozzle, now + 1)
        assert when is not None and when <= 45 and top <= 253, (reading, when, top)


def test_once_it_has_cooled_the_usual_rule_after_a_stop_is_back(limits):
    look = watch(limits)
    for now, (reading, target) in enumerate(((228, 230), (228, 190), (190, 190), (190, 0))):
        assert look.check(now, reading, target) is None
    assert look.check(5, 225, 0) is None and "still getting hotter" in look.check(6, 226, 0)


def test_the_rule_after_a_stop_goes_by_the_heat_not_by_the_plastic(limits):
    """PLA chosen while the nozzle is still hot, or ABS after a print with PLA."""
    printer = Gate(limits)
    printer.choose_material("ABS")
    printer.sending("M104 S230")
    with pytest.raises(Refused, match="Turn the heat down"):
        printer.choose_material("PLA")
    for target, says, last_right in ((230, "PLA", 250), (210, "ABS", 225)):
        look = watch(limits)
        look.check(0, 205, target)
        printer.sending("M104 S0")
        printer.choose_material(says)
        assert look.check(1, 206, printer.state.nozzle_target) is None
        assert look.check(5, last_right, 0) is None
        assert "still getting hotter" in look.check(6, last_right + 1, 0)


# ---- PLA ----------------------------------------------------------------------------
def test_up_to_pla_s_limit_nothing_is_different(limits):
    """The same words at the same second, over odd readings too, with the new rules and without."""
    ways = ([22 + 2 * n for n in range(150)], [min(150, 22 + 3 * n) for n in range(200)],
            [min(190, 22 + 2 * n) if n < 100 else 190 - n // 4 for n in range(200)],
            [100 + (n * 37) % 60 for n in range(200)], [205] * 200, [200, 190, 180, 170] * 50)
    for target in (150, 190, 205, 210):
        for readings in ways:
            for off in (None, 30, 90):
                with_hot, without = watch(limits), watch(limits, hot=False)
                for now, reading in enumerate(readings):
                    heat = 0 if off is not None and now >= off else target
                    assert with_hot.check(now, reading, heat) == without.check(now, reading, heat)


def test_the_numbers_the_owner_said_yes_to(limits):
    """Yes, use these (2026-12-29). Any other number needs a new yes."""
    pla, abs_ = limits.materials["PLA"], limits.materials["ABS"]
    assert (abs_.nozzle, abs_.bed) == (230, 80)
    assert limits.hot == {"over": pla.nozzle, "nozzle_over": 10, "highest": 250, "slow_from": 200,
                          "nozzle_rise": [3, 60], "drop": 15}
    # And for PLA, those of before.
    assert (pla.nozzle, pla.bed) == (210, 60)
    assert limits.cutoff == {"nozzle_over": 15, "bed_over": 10, "nozzle_idle": 45, "bed_idle": 40}
    assert limits.after_off == {
        "rise": 60, "highest": 225, "stop_climbing": 40, "start_falling": 60}
    assert limits.watchdog["nozzle_rise"] == [5, 45] and limits.watchdog["nozzle_fall"] == 15


# ---- the limits, and files ------------------------------------------------------------
def test_the_most_abs_may_be(limits):
    printer = Gate(limits)
    printer.choose_material("ABS")
    for fine in ("M104 S230", "M140 S80"):
        printer.check(fine)
    for wrong in ("M104 S231", "M140 S81"):
        with pytest.raises(Refused, match="too hot for ABS"):
            printer.check(wrong)


def check(limits, material, heat, *notes):
    lines = [f"M104 S{heat}", *(f"; filament_type = {note}" for note in notes)]
    return [f.message for f in filecheck.check_lines(lines, material, limits).refusals]


def test_a_file_for_the_other_plastic_says_which_to_change(limits):
    for chosen, sliced, heat in (("PLA", "ABS", 230), ("ABS", "PLA", 190), ("PLA", "abs", 200),
                                 ("ABS", "PLA;PLA", 230)):
        first = check(limits, chosen, heat, sliced)[0]
        other = sliced.partition(";")[0].upper()
        assert f"sliced for {other}, but {chosen} is chosen" in first
        assert f"choose {other} on the Filament page" in first
        assert f"slice the file again for {chosen}" in first


def test_a_file_that_does_not_name_a_plastic_goes_by_its_heat(limits):
    assert "too cold for ABS" in check(limits, "ABS", 219)[0]
    assert "too hot for PLA" in check(limits, "PLA", 211)[0]
    for material, heat, *named in (("ABS", 220), ("PLA", 190), ("PLA", 190, "PLA"),
                                   ("PLA", 190, "PETG"), ("ABS", 230, "ABS")):
        found = " ".join(check(limits, material, heat, *named))
        assert "sliced for" not in found and "too cold" not in found and "too hot" not in found


OR_ABS = "If ABS is loaded, choose ABS on the Filament page. "
IS_PLA = "If PLA is loaded, slice the file again for PLA."


@pytest.mark.parametrize("nozzle, bed, first", [
    (220, 80, "80 °C is too hot for PLA: the bed limit is 60 °C. " + OR_ABS + IS_PLA),
    (219, 80, "80 °C is too hot for PLA: the bed limit is 60 °C. " + IS_PLA),   # too cold for ABS
    (190, 80, "80 °C is too hot for PLA: the bed limit is 60 °C. " + IS_PLA),
    (230, 60, "230 °C is too hot for PLA: the nozzle limit is 210 °C. " + OR_ABS + IS_PLA),
    (190, 90, "90 °C is too hot for PLA: the bed limit is 60 °C. " + IS_PLA),
    (240, 60, "240 °C is too hot for PLA: the nozzle limit is 210 °C. " + IS_PLA),
    (230, 90, "90 °C is too hot for PLA: the bed limit is 60 °C. " + IS_PLA)])
def test_too_hot_for_pla_says_if_it_may_be_for_abs(limits, nozzle, bed, first):
    def said(*lines):
        found = filecheck.check_lines([f"M140 S{bed}", f"M104 S{nozzle}", *lines], "PLA", limits)
        return [each.message for each in found.refusals if "too hot" in each.message]
    assert said()[0] == first
    assert len(said()) == (nozzle > 210) + (bed > 60)       # each is still refused
    assert sum(IS_PLA in each for each in said()) == 1      # and the advice comes once
    assert not any("choose ABS" in each for each in said("; filament_type = PLA"))


def test_no_advice_to_choose_a_locked_plastic(abs_locked):
    found = filecheck.check_lines(["M104 S230"], "PLA", Limits(gate.LIMITS_FILE)).refusals
    assert found[0].message == "230 C is too hot for PLA: the nozzle limit is 210 C."


# ---- in the app --------------------------------------------------------------------------
FILE_BED = ("This file heats the bed to {} °C. Until you know that your bed plate can take that, we "
            "advise 60 °C or lower, as the plate may bend. To change it, set the bed to 60 °C in your "
            "slicer, for the first layer too, and slice again.")


@pytest.fixture
def abs_file(on_abs, tmp_path, monkeypatch):
    on_abs.connection.port.speed = SPEED
    monkeypatch.setattr(type(on_abs.printing), "clock",
                        staticmethod(lambda: time.monotonic() * SPEED))
    printer(on_abs).bed.temp, printer(on_abs).nozzle.temp = 47, 55
    path = tmp_path / "abs.gcode"
    path.write_text((START + BODY + END).replace("S190", "S230").replace("S50", "S80")
                    + "; filament_type = ABS\n")
    go(on_abs, places.PRINT)
    return on_abs, path


@pytest.mark.parametrize("first, rest, said", [
    (60, 60, None), (50, 50, None), (61, 61, 61), (80, 80, 80), (80, 60, 80), (60, 70, 70)])
def test_a_file_that_heats_the_bed_over_60_says_so_above_print(abs_file, first, rest, said):
    window, path = abs_file
    path.write_text(path.read_text().replace("S80", f"S{first}").replace(
        BODY, f"M140 S{rest}\n" + BODY))
    choose(window, path)
    panel = window.printing
    assert panel._job.check.ok and max(panel._job.check.summary.bed_temps) == max(first, rest)
    assert panel.file_bed.isVisibleTo(panel) is bool(said)
    assert panel.file_bed.text() == (said and FILE_BED.format(said) or "")
    assert panel.fumes.text() == plastics.fumes("ABS") and panel.fumes.isVisibleTo(panel)
    assert "60 °C" not in panel.fumes.text()                # not said twice
    assert panel.file_bed.y() <= panel.fumes.y() < panel.print.y()
    assert not panel.details.isVisibleTo(panel)
    panel.clear_bed.setChecked(True)
    panel.accept.setChecked(True)
    assert panel.print.isEnabled()                          # words only


def test_an_abs_print_from_start_to_finish(abs_file):
    window, _ = abs_file
    panel = begin(abs_file)
    shown = panel.fumes.text()
    assert shown == plastics.fumes("ABS")
    assert panel.file_bed.text().startswith("This file heats the bed to 80 °C. Until you know")
    run_until(lambda: printer(window).nozzle.target == 230 and printer(window).bed.target == 80)
    assert ended(panel).kind == printjob.FINISHED
    assert panel._job.check.summary.nozzle_temps == (230,)
    assert panel._job.check.summary.bed_temps == (80,)
    assert window.worker.supervisor.last_stop is None


@pytest.mark.parametrize("phase", ["heating", "printing"])
def test_stop_during_an_abs_print_ends_calmly(abs_file, phase):
    window, _ = abs_file
    panel = begin(abs_file)
    if phase == "heating":
        run_until(lambda: (panel._worker.link.gate.state.nozzle_target == 230
                           and printer(window).nozzle.reading > 150), 30)
    else:
        at(panel, printjob.PRINTING)
    window.stop.click()
    assert ended(panel).kind == printjob.STOPPED
    first = window.worker.supervisor.last_stop
    began = printer(window).nozzle.reading
    run_until(lambda: printer(window).nozzle.reading < min(began, 150), 30)
    assert window.worker.supervisor.last_stop is first and first.heaters_off
    assert not window.worker.supervisor.danger


def test_pla_has_no_line_above_print():
    assert plastics.fumes("PLA") == plastics.bed("PLA") == plastics.file_bed("PLA", 80) == ""
    assert plastics.too_cool("PLA", "The nozzle only got to 180 C, not to 190 C.") == ""
    assert "power switch" in plastics.fumes("ABS") and "60 °C or lower" in plastics.bed("ABS")


def test_a_file_without_a_start_gets_one_that_is_right_for_abs(limits, monkeypatch, tmp_path):
    lines = (Path(__file__).parent / "fixtures" / "box_empty_boxes.gcode").read_text()
    path = tmp_path / "box.gcode"
    path.write_text(re.sub(r"(M10[49] S)(1\d\d|2\d\d)", r"\g<1>230", lines)
                    .replace("filament_type = PLA", "filament_type = ABS"))
    job = printjob.load(str(path), "ABS", limits)
    assert job.check.ok, job.check.refusals
    assert job.check.summary.nozzle_temps == (230,)


def settings_for_abs(profile):
    """What the guide says to change in Filament Settings."""
    changes = {"temperature": 230, "first_layer_temperature": 230,
               "bed_temperature": 60, "first_layer_bed_temperature": 60, "cooling": 0,
               "bridge_fan_speed": 0}
    for name, value in changes.items():
        profile, count = re.subn(rf"(?m)^{name} = .*$", f"{name} = {value}", profile)
        assert count == 1, name
    return profile + "\nfilament_type = ABS\n"


@pytest.mark.skipif(not PRUSASLICER.exists(), reason="PrusaSlicer is not on this Mac")
def test_the_app_accepts_what_the_guide_says_to_slice_for_abs(tmp_path):
    folder, model, out = tmp_path / "settings", tmp_path / "cube.stl", tmp_path / "cube.gcode"
    folder.mkdir()
    profile = tmp_path / "abs.ini"
    profile.write_text(settings_for_abs(paper_test(133.0, Limits().usual_z_bottom)))
    limits = Limits()                       # with that bed height
    cube(model)
    run = subprocess.run([PRUSASLICER, "--datadir", folder, "--load", profile, "--center",
                          "70,72.5", "-g", "-o", out, model],
                         capture_output=True, text=True, timeout=120)
    assert run.returncode == 0 and out.exists(), run.stdout + run.stderr
    job = printjob.load(str(out), "ABS", limits)
    assert job.check.ok, job.check.text()
    assert job.early                                                # it has our own start
    assert job.check.summary.nozzle_temps == (230,) and job.check.summary.bed_temps == (60,)
    assert "; filament_type = ABS" in out.read_text()
    assert not re.search(r"(?m)^M106 S[1-9]", out.read_text())      # the part fan stays off
    assert "sliced for ABS" in printjob.load(str(out), "PLA", limits).check.text()


GOT, STAY = "The nozzle only got to {} C, not to {} C.", (
    "The nozzle did not reach {} C and stay there in 14 minutes.")


@pytest.mark.parametrize("why, again", [
    (GOT.format(225, 230), True), (GOT.format(226, 230), True), (GOT.format(224, 230), False),
    (GOT.format(150, 230), False), (GOT.format(220, 225), False), (GOT.format(219, 220), False),
    (STAY.format(230) + " The last reading was 225 C.", True),
    (STAY.format(230) + " The last reading was 220 C.", True),      # it had been at 227 or more
    (STAY.format(230), True), (STAY.format(225) + " The last reading was 220 C.", False)])
def test_advice_never_names_a_heat_that_was_not_reached(why, again):
    said = plastics.too_cool("ABS", why)
    assert ("at 225 °C" in said) is again
    assert (said == "This nozzle may not get hot enough for ABS.") is not again
    assert plastics.too_cool("PLA", why) == ""


@pytest.mark.parametrize("why", ["The bed did not reach 80 C and stay there in 14 minutes.",
                                 "Stopped by you.",
                                 "The nozzle is too hot: 241 C when set to 230 C."])
def test_no_advice_for_anything_else(why):
    assert plastics.too_cool("ABS", why) == ""


@pytest.mark.parametrize("most, words, advice", [
    (223, r"only got to 2(1\d|2[0-4]) C, not to 230 C", "may not get hot enough for ABS"),
    (227.5, r"did not reach 230 C and stay there in 14 minutes. The last reading was 22\d C",
     "nozzle at 225 °C")])
def test_a_print_whose_nozzle_levels_off_says_how_hot_and_what_to_try(
        abs_file, monkeypatch, most, words, advice):
    window, _ = abs_file
    if "only got to" in words:
        # The heat watch goes by the real clock, and here the printer is SPEED times as fast.
        hot = window.worker.supervisor.gate.limits.hot
        monkeypatch.setitem(hot, "nozzle_rise", [3, 60 / SPEED])
    nozzle = printer(window).nozzle
    nozzle.loss = nozzle.power / (most - 22)            # full power is not enough for 230
    panel = begin(abs_file)
    run_until(lambda: panel._ending is not None, 60)
    assert panel._ending.kind == printjob.FAILED and panel._ending.heaters_off
    told = panel.ended_detail.text()
    assert re.search(words, told) and advice in told
    assert "The heaters are off." in told


def test_past_prints_shows_no_grams_for_abs():
    assert past.filament(3000, 230) == "About 3.0 m of filament"
    assert "g of filament" in past.filament(3000, 210) and "g of" in past.filament(3000, None)
    assert past.filament(None, 230) == "Filament used: not known"


def test_the_time_the_bed_took_is_only_said_for_pla():
    for plastic, said in (("PLA", True), ("ABS", False)):
        part = cooling.Cooling("a part", "port", plastic)
        for now in range(4):
            part.bed.read(60, now), part.nozzle.read(90, now)
        assert (cooling.TIMED in part.say(3).detail) is said


def test_no_word_in_the_app_says_abs_is_untested():
    for file in gate.LIMITS_FILE.parent.rglob("*.py"):
        for line in file.read_text(encoding="utf-8").splitlines():
            assert not re.search(r"ABS.*(locked|not been tested)", line), (file.name, line)
