"""What went wrong?: every problem leads somewhere, and no tip goes past a limit."""
import configparser
import re
from pathlib import Path

import pytest

from vector3 import bed_height, went_wrong as W
from vector3.gate import Limits
from vector3.places import JAM

STEPS = [(f"{problem.key} {number}", step) for problem in W.PROBLEMS
         for number, step in enumerate(problem.steps, 1)]
each_step = pytest.mark.parametrize("step", [step for _, step in STEPS],
                                    ids=[name for name, _ in STEPS])
# How each setting is written in a step: its name in PrusaSlicer 2.9.8, and the sum before it.
WRITTEN = {
    "nozzle": "Filament Settings, Filament, Nozzle: {} °C in both boxes",
    "bed": "Filament Settings, Filament, Bed: {} °C in both boxes",
    "brim_width": "Print Settings, Skirt and brim, Brim width: {} mm",
    "elefant_foot_compensation": "Print Settings, Advanced, Elephant foot compensation: {} mm",
    "retract_length": "Printer Settings, Extruder 1, Retraction length: {} mm",
    "extrusion_multiplier": "Filament Settings, Filament, Extrusion multiplier: {}",
    "disable_fan_first_layers": "Disable fan for the first: {} layers",
    "full_fan_speed_layer": "Full fan speed at layer: {}",
    "slowdown_below_layer_time": "Slow down if layer print time is below: {} seconds",
    "support_material_contact_distance": "Support material, Top contact Z distance: {} mm",
    "travel_speed": "Print Settings, Speed, Travel: {} mm/s",
}
IN_PROFILE = {"nozzle": ("temperature", "first_layer_temperature"),
              "bed": ("bed_temperature", "first_layer_bed_temperature")}


def words(step):
    return " ".join(filter(None, (step.title, step.how, step.why, step.known_more)))


def all_words():
    yield from (" ".join(filter(None, part)) for part in W.BEFORE)
    yield words(W.NONE_OF_THESE)
    for problem in W.PROBLEMS:
        yield " ".join((problem.name, problem.looks, problem.still))
        yield from map(words, problem.steps)


def profile():
    text = bed_height.TEMPLATE.read_text(encoding="utf-8")
    ini = configparser.RawConfigParser(strict=False)
    ini.read_string("[all]\n" + text)
    return ini["all"]


# ---- where each problem leads ------------------------------------------------------
def test_each_problem_has_a_first_step_and_a_next_one():
    assert len({problem.key for problem in W.PROBLEMS}) == len(W.PROBLEMS) == 11
    for problem in W.PROBLEMS:
        assert problem.name and problem.looks and problem.still
        assert len(problem.steps) >= 2
        assert len({step.title for step in problem.steps}) == len(problem.steps)
        assert W.find(problem.key) is problem


def test_six_are_shown_first():
    assert [problem.key for problem in W.PROBLEMS if problem.first] == [
        "stick", "mid_air", "bottom", "strings", "gaps", "nothing"]


def test_a_problem_that_leads_to_another_names_it_and_never_goes_round():
    for problem in W.PROBLEMS:
        named = [other.key for other in W.PROBLEMS if f'"{other.name}"' in problem.still]
        assert named == ([problem.then] if problem.then else [])
        assert ("go to" in problem.still) == bool(problem.then)
        seen = [problem.key]
        while (then := W.find(seen[-1]).then):
            assert then not in seen
            seen.append(then)


@each_step
def test_each_step_says_what_why_and_how_well_it_is_known(step):
    assert step.title.endswith((".", "?")) and step.how and step.why
    assert step.known in (W.SEEN, W.OTHERS, W.COMMON)
    if step.known == W.OTHERS:
        assert step.link                        # a tip from others has its source
    assert step.link == "" or step.link.startswith((W.PRUSA, W.SIMPLIFY))
    assert step.place in ("", "Bed", "Filament", JAM)
    if step.place and "In the app" in step.how:
        assert f"In the app: {step.place}, then" in step.how or f"Filament, then {JAM}." in step.how


# ---- never past a limit --------------------------------------------------------------
@each_step
def test_what_a_step_sets_is_what_its_words_say(step):
    settings = {name: values for name, values in step.sets.items() if name != "nozzle_height"}
    for name, values in settings.items():
        assert WRITTEN[name].format(values[0]) in step.how
        for more in values[1:]:
            assert f"try {more}." in step.how
    # And nothing is set in the words that the other tests here do not know of.
    for name, written in WRITTEN.items():
        if name not in settings:
            assert written.split("{}")[0] not in step.how
    moved = re.findall(r"Set the nozzle ([\d.]+) mm (higher|lower)", words(step))
    assert [float(mm) * (1 if way == "higher" else -1) for mm, way in moved] == \
        list(step.sets.get("nozzle_height", ()))


def test_no_step_goes_past_the_heat_limits():
    limits = Limits()
    pla = limits.materials["PLA"]
    most, least = {"nozzle": pla.nozzle, "bed": pla.bed}, {"nozzle": limits.min_nozzle_target,
                                                           "bed": 0}
    asked = [(part, value) for _, step in STEPS for part in most
             for value in step.sets.get(part, ())]
    assert {part for part, _ in asked} == {"nozzle", "bed"}
    for part, value in asked:
        assert least[part] <= value <= most[part]
    for _, step in STEPS:
        for part in most:
            for said in re.findall(r"Never above (\d+)", step.how) if part in step.sets else ():
                assert int(said) == most[part]


def test_every_temperature_in_the_words_is_one_the_app_allows():
    pla = Limits().materials["PLA"]
    found = [int(number) for text in all_words() for number in re.findall(r"(\d+) ?°", text)]
    assert found and all(number <= pla.nozzle for number in found)
    for text in all_words():
        assert not re.search(r"\bABS\b|PETG|limits\.toml", text)


def test_the_nozzle_only_moves_by_the_apps_own_step_and_inside_its_range():
    moves = [value for _, step in STEPS for value in step.sets.get("nozzle_height", ())]
    assert sorted(moves) == [-bed_height.STEP, bed_height.STEP]
    assert all(-bed_height.MOST_LOWER <= move <= bed_height.MOST_HIGHER for move in moves)
    for _, step in STEPS:
        if "nozzle_height" in step.sets:
            assert "In the app: Bed, then Fine-tune after a print" in step.how
        assert "z offset" not in words(step).lower()        # it puts the first move too low


@each_step
def test_now_is_what_the_apps_own_profile_has(step):
    for name in step.sets.keys() & WRITTEN.keys():
        said = re.search(re.escape(WRITTEN[name].format(step.sets[name][0])) + r" \(now ([\d.]+)\)",
                         step.how)
        for key in IN_PROFILE.get(name, (name,)):
            if said:
                assert float(profile()[key]) == float(said[1])
            elif key in profile():              # the same already, and then the words say so
                assert float(profile()[key]) == step.sets[name][0]
                assert "already" in step.how


def test_the_words_fit_any_owner():
    for text in all_words():
        assert "owner" not in text and "  " not in text and "**" not in text
