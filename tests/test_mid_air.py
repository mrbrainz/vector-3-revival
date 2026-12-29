"""Walls printed over nothing, and supports that are turned on but missing.

The shapes are drawn here, layer by layer. The thresholds were chosen with real files: the
door that was spoiled on 2026-12-17, the same door with supports, the cube and the Benchy.
"""
import math

import pytest

from vector3.filecheck import FAR_OUT, check_lines
from vector3.mid_air import MidAir

LAYER = 0.2
START = "G28\nG92 Z134.1\nG1 Z130 F150\nG1 X2 Y2 F3000\nG1 Z0.2 F150\n"
END = "G1 Z{:.1f} F150\nG28 X Y\nM84\n; brim_width = 5\n; brim_type = outer_only\n"
BY_HAND = "; support_material = 1\n; support_material_auto = 0\n"
AUTO = "; support_material = 1\n; support_material_auto = 1\n"
EVERYWHERE = AUTO + "; support_material_buildplate_only = 0\n"
FROM_THE_BED = AUTO + "; support_material_buildplate_only = 1\n"
OFF = "; support_material = 0\n; support_material_auto = 1\n"


def box(x, y, wide, deep):
    return [(x, y), (x + wide, y), (x + wide, y + deep), (x, y + deep), (x, y)]


def part(layers, notes="", heights=True, bed_height=134.1):
    """A print file. Each layer is a list of (kind, points)."""
    out = ["M104 S190\nM140 S50\nM190 S50\nM109 S190\nG21\nG90\nM82\n",
           START.replace("134.1", str(bed_height)), "G92 E0\n"]
    note = f";HEIGHT:{LAYER}\n" if heights else ""
    out.append(f"{note};TYPE:Skirt/Brim\nG1 X10 Y10 F3000\nG1 X90 E3 F900\n")
    e = 3.0
    for at, layer in enumerate(layers, 1):
        out.append(f"G1 Z{at * LAYER:.1f} F150\n{note}")
        for kind, points in layer:
            out.append(f";TYPE:{kind}\n" + "G1 X{} Y{} F3000\n".format(*points[0]))
            for x, y in points[1:]:
                e += 0.1
                out.append(f"G1 X{x} Y{y} E{e:.2f} F900\n")
    return "".join(out) + END.format(len(layers) * LAYER + 5) + notes


def warnings(text):
    result = check_lines(text.splitlines(keepends=True), "PLA")
    assert result.ok, result.text()
    return [str(w) for w in result.warnings if "upports" in str(w) or "mid-air" in str(w)]


def wall(*shape):
    return "External perimeter", box(*shape)


POST = [wall(20, 40, 10, 10)]
TOWER = [POST] * 10
CLIP = wall(50, 40, 10, 10)                                     # away from the post
FLOATING = [*TOWER, [*POST, CLIP], [*POST, CLIP]]
SUPPORT = "Support material", [(x, y) for x in range(49, 62) for y in ((39, 51), (51, 39))[x % 2]]
# As slicers do it, the last layer below the part is left empty.
SUPPORTED = [[*POST, SUPPORT]] * 9 + [POST] + [[*POST, CLIP]] * 2


# ---- walls in mid-air -----------------------------------------------------------
@pytest.mark.parametrize("heights", [True, False])
def test_a_wall_that_starts_in_mid_air(heights):
    found = warnings(part(FLOATING, heights=heights))
    assert len(found) == 1 and "mid-air" in found[0]
    assert 'set Supports to "Everywhere"' in found[0]
    if heights:
        assert "about 2.2 mm up" in found[0]


@pytest.mark.parametrize("heights", [True, False])
@pytest.mark.parametrize("layers", [TOWER, SUPPORTED])
def test_a_wall_with_something_under_it(layers, heights):
    assert warnings(part(layers, heights=heights)) == []


def test_supports_somewhere_else_do_not_help():
    elsewhere = "Support material", [(x + 30, y) for x, y in SUPPORT[1]]
    found = warnings(part([[*POST, elsewhere]] * 10 + [[*POST, CLIP]]))
    assert len(found) == 1 and "more supports" in found[0]


def solid(x, y, wide, deep):
    """Filled with walls, one inside the other, as a slicer does with a small part."""
    rings = []
    while min(wide, deep) > 0.6:
        rings.append(wall(x, y, wide, deep))
        x, y, wide, deep = x + 0.45, y + 0.45, wide - 0.9, deep - 0.9
    return rings[::-1]


@pytest.mark.parametrize("out, warned", [(1, False), (1.5, False), (2, False), (2.4, True), (4, True), (8, True)])
def test_a_rim_all_the_way_round(out, warned):
    """None of its outer walls is held, but they are joined to the middle, which is.

    Its corners stick out 1.4 times as far as its sides: 2.8 mm for 2, and 3.4 for 2.4.
    """
    rim = solid(20 - out, 40 - out, 10 + 2 * out, 10 + 2 * out)
    assert bool(warnings(part([solid(20, 40, 10, 10)] * 10 + [rim] * 3))) == warned


def test_a_tiny_piece_far_from_everything():
    """How big it is does not matter, only how far it is from what holds it."""
    assert warnings(part([*TOWER, [*POST, wall(50, 40, 0.6, 0.6)]]))


def test_a_long_rim_that_sticks_out_a_little():
    assert warnings(part([solid(10, 20, 100, 60)] * 10 + [solid(8.5, 18.5, 103, 63)] * 3)) == []


@pytest.mark.parametrize("narrow, warned", [(1.6, False), (0.8, False)])
def test_a_screw_hole_with_its_wide_side_down(narrow, warned):
    """The inner ring starts in the air, but close to the edge of the wide part."""
    def ring(radius):
        return "External perimeter", [(round(50 + radius * math.cos(math.pi * at / 30), 3),
                                       round(50 + radius * math.sin(math.pi * at / 30), 3))
                                      for at in range(61)]
    outside = wall(40, 40, 20, 20)
    layers = [[outside, ring(3)]] * 10 + [[outside, ring(narrow)]] * 3
    assert bool(warnings(part(layers))) == warned


def test_a_big_piece_close_to_something_else():
    """Its near side is 2 mm away, its far side 12."""
    near = [*solid(20, 40, 10, 10), *solid(32, 40, 10, 10)]
    assert warnings(part([solid(20, 40, 10, 10)] * 10 + [near] * 2))


def test_a_slope_prints_without_supports():
    """45 degrees, all the way round."""
    layers = [[wall(40 - at * LAYER, 40 - at * LAYER, 10 + 2 * at * LAYER, 10 + 2 * at * LAYER)]
              for at in range(30)]
    assert warnings(part(layers)) == []


def test_a_straight_bridge_prints_without_supports():
    bridge = "Overhang perimeter", [(30, 45), (50, 45)]
    posts = [*POST, wall(50, 40, 10, 10)]
    assert warnings(part([posts] * 10 + [[*posts, bridge]])) == []


@pytest.mark.parametrize("out, warned", [(1, False), (2, False), (2.8, False), (3.2, True), (6, True), (20, True)])
def test_a_ledge(out, warned):
    """It is held along one side, and sticks out from there."""
    assert bool(warnings(part([*TOWER, [wall(20, 40, 10 + out, 10)]]))) == warned


def test_the_first_layer_lies_on_the_bed_whatever_height_the_file_was_sliced_at():
    result = check_lines(part(TOWER, bed_height=133.5).splitlines(), "PLA")
    assert not any("mid-air" in str(w) for w in result.warnings)


def test_a_bridge_noted_as_thicker_does_not_hide_the_layer():
    look = MidAir()
    post, clip = box(20, 40, 10, 10), box(50, 40, 10, 10)

    def draw(points, z, height, kind):
        for a, b in zip(points, points[1:]):
            look.line(a, b, z, height, kind)
    for at in range(1, 4):
        draw(post, at * LAYER, LAYER, "perimeter")
    draw(post, 0.8, 0.45, "bridge infill")
    draw(clip, 0.8, LAYER, "perimeter")
    found = look.finish()
    assert [round(piece.up, 1) for piece in found if piece.reach > FAR_OUT] == [0.8]


def test_only_walls_are_judged():
    """A file that does not say what its lines are gives no false alarm."""
    infill = "Internal infill", CLIP[1]
    assert warnings(part([*TOWER, [*POST, infill]])) == []
    bare = [line for line in part(FLOATING).splitlines() if not line.startswith(";TYPE")]
    assert not any("mid-air" in str(w) for w in check_lines(bare, "PLA").warnings)


# ---- supports turned on, but none there ------------------------------------------
def test_supports_only_where_painted_and_none_painted():
    found = warnings(part(TOWER, BY_HAND))
    assert len(found) == 1 and found[0].startswith("This file has no supports. If any of the part")
    assert "For support enforcers only" in found[0] and '"Everywhere"' in found[0]


def test_both_at_once_as_with_the_spoiled_door():
    found = warnings(part(FLOATING, BY_HAND))
    assert len(found) == 2 and "This file has no supports" in found[0] and "mid-air" in found[1]
    assert sum("Everywhere" in text for text in found) == 1


@pytest.mark.parametrize("notes", [OFF, FROM_THE_BED])
def test_in_mid_air_and_supports_could_be_set_to_everywhere(notes):
    found = warnings(part(FLOATING, notes))
    assert len(found) == 1 and "mid-air" in found[0]
    assert found[0].endswith('In PrusaSlicer, set Supports to "Everywhere", then slice again.')


@pytest.mark.parametrize("notes", [AUTO, EVERYWHERE])
def test_in_mid_air_though_supports_are_everywhere_already(notes):
    """Telling people to choose what they have chosen would be no help."""
    found = warnings(part(FLOATING, notes))
    assert len(found) == 1 and "mid-air" in found[0] and '"Everywhere"' not in found[0]
    assert "none under it" in found[0] and "turn the part over" in found[0]


@pytest.mark.parametrize("layers, notes", [
    (SUPPORTED, BY_HAND), (SUPPORTED, AUTO), (TOWER, ""), (TOWER, AUTO),
    (TOWER, "; support_material = 0\n; support_material_auto = 0\n")])
def test_no_warning_when_supports_are_there_or_not_needed(layers, notes):
    assert warnings(part(layers, notes)) == []


@pytest.mark.parametrize("heights", [True, False])
@pytest.mark.parametrize("floors", [1, 2])
@pytest.mark.parametrize("sides", [4, 40])
def test_a_spiral_vase_rises_with_every_line(heights, sides, floors):
    """One endless wall, so that each line is a little higher than the one before."""
    ring = [(45 + 20 * math.cos(2 * math.pi * at / sides), 45 + 20 * math.sin(2 * math.pi * at / sides))
            for at in range(sides)]
    look = MidAir()
    for floor in range(1, floors + 1):
        for a, b in zip(ring, [*ring[1:], ring[0]]):
            look.line(a, b, floor * LAYER, LAYER * heights, "external perimeter")
    for at in range(sides * 20):
        look.line(ring[at % sides], ring[(at + 1) % sides], LAYER * (floors + (at + 1) / sides),
                  LAYER * heights, "external perimeter")
    assert [piece for piece in look.finish() if piece.reach >= FAR_OUT] == []
