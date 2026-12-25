"""Synthetic fixtures only. No private data or raster dependencies."""

import pytest

from tools.grid_geography.grid_extent import (
    COVERAGE,
    blocks,
    cell,
    intersects,
    line_index,
    path_cells,
)


def test_coverage():
    all_cells = list(blocks(COVERAGE))
    assert len(set(all_cells)) == len(all_cells) == 154
    assert cell((140, 55)) == (135, 50)
    assert cell((105, 30)) == (105, 30)
    assert list(blocks((100, 25, 105, 30))) == [(100, 25)]


@pytest.mark.parametrize("point", [(141, 32), (32, 105), (104, -1), (float("nan"), 28)])
def test_invalid_station(point):
    with pytest.raises(ValueError):
        cell(point)


def test_through_line_and_parallel_circuits():
    route = [(97, 31), (114, 31)]
    assert intersects(*route, (100, 30, 105, 35))
    assert not intersects(*route, (100, 32, 105, 35))
    index = line_index({"a": route, "b": list(reversed(route))})
    assert list(index) == ["E095N30", "E100N30", "E105N30", "E110N30"]
    assert all(ids == ["a", "b"] for ids in index.values())


def test_intermediate_vertices_and_repeated_cell():
    route = [(99, 29), (108, 32), (99, 29)]
    assert (105, 30) in path_cells(route)
    assert line_index({"a": route})["E095N25"] == ["a"]
    with pytest.raises(ValueError):
        path_cells([(99, 29)])
    with pytest.raises(ValueError):
        list(blocks((101, 30, 110, 60)))
