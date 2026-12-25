"""Offline WGS84 coverage for station points and line paths. No topology inference."""

from __future__ import annotations

import math

COVERAGE = (70, 0, 140, 55)
SIZE = 5


def validate_bounds(bounds):
    w, s, e, n = bounds
    if not (
        COVERAGE[0] <= w < e <= COVERAGE[2] and COVERAGE[1] <= s < n <= COVERAGE[3]
    ):
        raise ValueError("Extent outside national coverage")


def blocks(bounds):
    validate_bounds(bounds)
    w, s, e, n = bounds
    for y in range(math.floor(s / SIZE) * SIZE, math.ceil(n / SIZE) * SIZE, SIZE):
        for x in range(math.floor(w / SIZE) * SIZE, math.ceil(e / SIZE) * SIZE, SIZE):
            yield x, y


def cell(point):
    x, y = point
    if not (COVERAGE[0] <= x <= COVERAGE[2] and COVERAGE[1] <= y <= COVERAGE[3]):
        raise ValueError("Point outside national coverage")
    return min(math.floor(x / SIZE) * SIZE, COVERAGE[2] - SIZE), min(
        math.floor(y / SIZE) * SIZE, COVERAGE[3] - SIZE
    )


def intersects(a, b, box):
    """Clip a segment against a closed window, including corner hits."""
    low, high = 0.0, 1.0
    for start, end, minimum, maximum in zip(a, b, box[:2], box[2:], strict=True):
        if start == end:
            if not minimum <= start <= maximum:
                return False
            continue
        t1, t2 = (minimum - start) / (end - start), (maximum - start) / (end - start)
        low = max(low, min(t1, t2))
        high = min(high, max(t1, t2))
        if low > high:
            return False
    return True


def path_cells(vertices):
    """Return candidate cells for a polyline, including intermediate crossings."""
    points = list(vertices)
    if len(points) < 2:
        raise ValueError("Line requires two or more points")
    cells = set()
    for a, b in zip(points, points[1:]):
        x0, y0 = cell(a)
        x1, y1 = cell(b)
        for x in range(min(x0, x1), max(x0, x1) + SIZE, SIZE):
            for y in range(min(y0, y1), max(y0, y1) + SIZE, SIZE):
                if intersects(a, b, (x, y, x + SIZE, y + SIZE)):
                    cells.add((x, y))
    return cells


def line_index(paths):
    """Keep circuit IDs distinct even when the geometry is shared."""
    index = {}
    for identity, vertices in paths.items():
        for x, y in sorted(path_cells(vertices)):
            index.setdefault(f"E{x:03}N{y:02}", []).append(identity)
    return index
