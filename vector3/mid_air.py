"""Finds walls that are printed over nothing, by comparing each layer with what is below it.

    look = MidAir()
    look.line(start, end, z, height, kind)      # each printed line, in order
    look.finish()                               # a list of Hanging, lowest first

Plastic needs something under it. A little overhang prints well, and so does a straight
line between two ends that both rest on something (a bridge). What fails is a wall that
starts in the air, or sticks out far from what holds it. `reach` measures that: how far
the wall gets, straight across, from the nearest plastic below, or from the straight line
between its held ends if that is nearer. How long the wall is does not matter: a long rim
that sticks out a little prints well. So a small piece that starts in the air close to
something else is not found.

Only walls are judged, so the file must say which lines are walls (";TYPE:" notes).
"""
import math
from dataclasses import dataclass

CELL = 0.5          # mm. A wall is held if there is plastic below in the same square or the
                    # ones around it: at most 0.5 to 1 mm to the side
STEP = 0.4          # mm between the points looked at along a line
SUPPORT_GAP = 0.35  # mm: slicers leave a gap above supports, so that they come off
USUAL = 0.3         # mm: how thick a first layer is, if the file does not say
FURTHEST = 6.0      # mm: how far to look for plastic below. Further counts as this far
LAYERS_KEPT = 5
JOINED = 0.05       # mm: lines this close are one wall
WALLS = {"perimeter", "external perimeter", "overhang perimeter",       # PrusaSlicer
         "wall-outer", "wall-inner",                                    # Cura
         "outer wall", "inner wall", "overhang wall"}                   # Orca, Bambu


@dataclass(frozen=True)
class Hanging:
    up: float               # mm: the height that the slicer's preview shows
    length: float           # mm of wall
    reach: float            # mm: see above


def is_support(kind):
    return bool(kind) and kind.startswith("support")


class MidAir:
    def __init__(self):
        self._top = {}          # square: the height of the plastic in it...
        self._support = {}      # ...and of the supports
        self._recent = []       # the last few layers: (height, lines)
        self._places = None     # square: the points in it just below this layer
        self._first = None      # the first layer, by the file's own count...
        self._bed = 0.0         # ...and the bed under it
        self._z, self._height = None, 0.0
        self._end = None        # of the last line
        self._lines = []        # of this layer: (points, is it a support?)
        self._walls = []        # of this layer: lists of (x, y)
        self._found = []

    def line(self, start, end, z, height, kind):
        """`height`: how thick the file says the line is, or 0 if it does not say."""
        if self._z is None or abs(z - self._z) > 0.001:
            self._layer_done()
            if self._first is None:
                self._first, self._bed = z, z - height
                height = height or USUAL
            elif not height:
                height = self._step_up(start, z)
            self._z, self._height = z, height
        elif height and not is_support(kind):
            self._height = min(self._height, height)        # a bridge is noted as thicker
        self._end = end
        length = math.dist(start, end)
        count = max(1, math.ceil(length / STEP))
        points = [(start[0] + (end[0] - start[0]) * at / count,
                   start[1] + (end[1] - start[1]) * at / count) for at in range(count + 1)]
        self._lines.append((points, is_support(kind)))
        if kind not in WALLS:
            return
        if self._walls and math.dist(self._walls[-1][-1], start) <= JOINED:
            points = points[1:]
        else:
            self._walls.append([])
        self._walls[-1] += points

    def _step_up(self, start, z):
        """How thick this layer is, if the file does not say."""
        step = z - self._z
        # A spiral vase never stops: each line begins where the last one ended, a little higher.
        spiral = math.dist(start, self._end) <= JOINED
        return max(step, self._height) if spiral or step < 0 else step

    def finish(self):
        self._layer_done()
        return sorted(self._found, key=lambda hanging: hanging.up)

    def _layer_done(self):
        if self._z is None:
            return
        if self._z > self._first + 0.001:       # the first layer lies on the bed
            for wall in self._walls:
                self._judge(wall)
        for points, support in self._lines:
            (self._support if support else self._top).update(
                dict.fromkeys([_square(x, y) for x, y in points], self._z))
        self._recent = [*self._recent[1 - LAYERS_KEPT:], (self._z, self._lines)]
        self._lines, self._walls, self._places = [], [], None

    def _held(self, x, y):
        square = _square(x, y)              # nearly always enough, and quick
        return self._is_below(square) or any(map(self._is_below, _around(square)))

    def _is_below(self, square):
        lowest = self._z - 1.5 * self._height
        return (self._top.get(square, -math.inf) >= lowest
                or self._support.get(square, -math.inf) >= lowest - SUPPORT_GAP)

    def _below(self, square):
        """The points in this square where there is something just below."""
        if not self._is_below(square):
            return ()
        if self._places is None:            # seldom needed: most walls are held
            self._places = {}
            lowest = self._z - 1.5 * self._height
            for z, lines in self._recent:
                for points, support in lines:
                    if z >= lowest - SUPPORT_GAP * support:
                        for point in points:
                            self._places.setdefault(_square(*point), []).append(point)
        middle = (square[0] + 0.5) * CELL, (square[1] + 0.5) * CELL
        return self._places.get(square, (middle,))      # an earlier part, long finished

    def _from_below(self, x, y):
        """mm to the nearest plastic below, sideways."""
        column, row = _square(x, y)
        nearest, most = FURTHEST, math.ceil(FURTHEST / CELL)
        for ring in range(most + 1):
            if (ring - 1) * CELL >= nearest:
                break
            for a in range(-ring, ring + 1):
                for b in (range(-ring, ring + 1) if abs(a) == ring else (-ring, ring)):
                    for point in self._below((column + a, row + b)):
                        nearest = min(nearest, math.dist((x, y), point))
        return nearest

    def _judge(self, wall):
        held = [self._held(*point) for point in wall]
        if all(held):
            return
        if not any(held):
            length = _length(wall)
            self._add(length, max(self._from_below(*point) for point in wall))
            return
        if math.dist(wall[0], wall[-1]) <= 1:   # a loop: begin where it is held
            first = held.index(True)
            wall, held = wall[first:] + wall[:first + 1], held[first:] + held[:first + 1]
        at = 0
        while at < len(wall):
            if held[at]:
                at += 1
                continue
            end = at
            while end < len(wall) and not held[end]:
                end += 1
            piece = wall[max(0, at - 1):end + 1]
            ends = [wall[at - 1]] if at else []
            ends += [wall[end]] if end < len(wall) else []
            out = max(self._from_below(*point) for point in ends)      # held, but a little out
            reach = max(min(out + _away(point, ends), self._from_below(*point)) for point in piece)
            self._add(_length(piece), reach)
            at = end

    def _add(self, length, reach):
        self._found.append(Hanging(self._z - self._bed, length, reach))


def _square(x, y):
    return math.floor(x / CELL), math.floor(y / CELL)


def _around(square):
    column, row = square
    return [(column + a, row + b) for a in (0, -1, 1) for b in (0, -1, 1)]


def _length(points):
    return sum(math.dist(a, b) for a, b in zip(points, points[1:]))


def _away(point, ends):
    """From the straight line between the ends, or from the only one."""
    (x, y), (ax, ay), (bx, by) = point, ends[0], ends[-1]
    dx, dy = bx - ax, by - ay
    long = dx * dx + dy * dy
    along = min(1, max(0, ((x - ax) * dx + (y - ay) * dy) / long)) if long else 0
    return math.hypot(x - ax - along * dx, y - ay - along * dy)
