import pytest

from warren.grid import (
    EAST,
    MAX_SIDE,
    NORTH,
    SOUTH,
    WEST,
    Maze,
    MazeError,
    Role,
    components,
    direction_between,
    endpoints,
    manhattan,
    reachable,
)


def test_new_maze_is_all_walls():
    maze = Maze(3, 2)
    assert maze.size == 6
    assert maze.passage_count() == 0
    assert all(maze.sides(cell) == 0 for cell in maze.cells())
    assert all(maze.role(cell) is Role.FLOOR for cell in maze.cells())


@pytest.mark.parametrize("width, height", [(0, 3), (3, 0), (-1, 2), (MAX_SIDE + 1, 1), (1, MAX_SIDE + 1)])
def test_size_limits(width, height):
    with pytest.raises(MazeError, match="between 1 and"):
        Maze(width, height)


@pytest.mark.parametrize("value", [2.0, "3", True, None])
def test_size_must_be_an_int(value):
    with pytest.raises(MazeError, match="whole number"):
        Maze(value, 2)


def test_largest_side_is_allowed():
    maze = Maze(MAX_SIDE, 1)
    assert maze.width == MAX_SIDE


def test_cells_are_row_major():
    assert list(Maze(2, 2).cells()) == [(0, 0), (0, 1), (1, 0), (1, 1)]


def test_index_and_cell_at_round_trip():
    maze = Maze(4, 3)
    for cell in maze.cells():
        assert maze.cell_at(maze.index(cell)) == cell
    with pytest.raises(MazeError):
        maze.cell_at(12)


@pytest.mark.parametrize("cell", [(-1, 0), (0, 3), (2, 0), (0, -1)])
def test_outside_cells_are_rejected(cell):
    maze = Maze(3, 2)
    assert cell not in maze
    with pytest.raises(MazeError, match="outside"):
        maze.role(cell)


@pytest.mark.parametrize("thing", ["ab", (1,), (1, 2, 3), (0.0, 0), None])
def test_contains_rejects_non_cells(thing):
    assert thing not in Maze(3, 3)


def test_carve_opens_both_sides():
    maze = Maze(3, 3)
    target = maze.carve((1, 1), EAST)
    assert target == (1, 2)
    assert maze.is_open((1, 1), EAST)
    assert maze.is_open((1, 2), WEST)
    assert maze.exits((1, 1)) == [(1, 2)]
    assert maze.exits((1, 2)) == [(1, 1)]
    assert maze.degree((1, 1)) == 1


def test_carve_through_outer_wall_fails():
    maze = Maze(2, 2)
    with pytest.raises(MazeError, match="outer wall"):
        maze.carve((0, 0), NORTH)
    with pytest.raises(MazeError, match="outer wall"):
        maze.carve((1, 1), EAST)


def test_close_closes_both_sides():
    maze = Maze(2, 2)
    maze.carve((0, 0), SOUTH)
    maze.close((1, 0), NORTH)
    assert maze.sides((0, 0)) == 0
    assert maze.sides((1, 0)) == 0


def test_close_on_outer_wall_is_harmless():
    maze = Maze(2, 2)
    maze.close((0, 0), NORTH)
    assert maze.sides((0, 0)) == 0


def test_carve_between():
    maze = Maze(2, 2)
    maze.carve_between((1, 1), (0, 1))
    assert maze.is_open((1, 1), NORTH)
    with pytest.raises(MazeError, match="not next to each other"):
        maze.carve_between((0, 0), (1, 1))


def test_blocking_a_cell_closes_its_passages():
    maze = Maze(3, 3)
    maze.open_everything()
    maze.set_role((1, 1), Role.BLOCK)
    assert maze.sides((1, 1)) == 0
    assert not maze.is_open((0, 1), SOUTH)
    assert not maze.is_open((1, 0), EAST)
    assert not maze.is_passable((1, 1))


def test_cannot_carve_into_a_block():
    maze = Maze(3, 1)
    maze.set_role((0, 1), Role.BLOCK)
    with pytest.raises(MazeError, match="blocked"):
        maze.carve((0, 0), EAST)


def test_open_everything_skips_blocks():
    maze = Maze(3, 3)
    maze.set_role((1, 1), Role.BLOCK)
    maze.open_everything()
    assert maze.passage_count() == 8
    assert maze.sides((1, 1)) == 0


def test_adjacent_ignores_walls_and_edges():
    maze = Maze(3, 3)
    assert [cell for _, cell in maze.adjacent((0, 0))] == [(0, 1), (1, 0)]
    assert len(maze.adjacent((1, 1))) == 4


def test_step_returns_none_outside():
    maze = Maze(2, 2)
    assert maze.step((0, 0), NORTH) is None
    assert maze.step((0, 0), SOUTH) == (1, 0)


def test_find_count_start_and_goals():
    maze = Maze(3, 1)
    maze.set_role((0, 0), Role.START)
    maze.set_role((0, 2), Role.GOAL)
    maze.set_role((0, 1), Role.GOAL)
    assert maze.start == (0, 0)
    assert maze.goals == [(0, 1), (0, 2)]
    assert maze.count(Role.GOAL) == 2
    maze.clear_role(Role.GOAL)
    assert maze.goals == []


def test_start_is_none_without_one():
    assert Maze(2, 2).start is None


def test_passages_are_listed_once():
    maze = Maze(2, 2)
    maze.open_everything()
    assert sorted(maze.passages()) == [((0, 0), (0, 1)), ((0, 0), (1, 0)), ((0, 1), (1, 1)), ((1, 0), (1, 1))]


def test_copy_is_independent_and_equal():
    maze = Maze(2, 2)
    maze.carve((0, 0), EAST)
    twin = maze.copy()
    assert twin == maze
    twin.carve((0, 0), SOUTH)
    assert twin != maze
    assert not maze.is_open((0, 0), SOUTH)


def test_equality_checks_roles_and_shape():
    first, second = Maze(2, 2), Maze(2, 2)
    assert first == second
    second.set_role((0, 0), Role.GEM)
    assert first != second
    assert Maze(2, 3) != Maze(3, 2)
    assert first != "maze"


def test_maze_is_unhashable():
    with pytest.raises(TypeError):
        hash(Maze(1, 1))


def test_repr_mentions_size():
    assert repr(Maze(4, 2)) == "Maze(width=4, height=2, passages=0)"


def test_role_labels():
    assert Role.GEM.label == "gem"
    assert [role.label for role in Role] == ["floor", "start", "goal", "trap", "gem", "block"]


def test_direction_between_and_manhattan():
    assert direction_between((1, 1), (0, 1)) == NORTH
    assert direction_between((1, 1), (1, 2)) == EAST
    assert direction_between((1, 1), (2, 1)) == SOUTH
    assert direction_between((1, 1), (1, 0)) == WEST
    assert manhattan((0, 0), (3, 4)) == 7


def test_endpoints(ring):
    assert endpoints(ring) == ((0, 0), [(2, 2)])


def test_endpoints_errors():
    maze = Maze(3, 1)
    with pytest.raises(MazeError, match="no start"):
        endpoints(maze)
    maze.set_role((0, 0), Role.START)
    with pytest.raises(MazeError, match="no goal"):
        endpoints(maze)
    maze.set_role((0, 1), Role.START)
    maze.set_role((0, 2), Role.GOAL)
    with pytest.raises(MazeError, match="2 starts"):
        endpoints(maze)


def test_components_and_reachable(ring, walled_off):
    assert sorted(len(group) for group in components(ring)) == [1, 8]
    assert (1, 1) not in reachable(ring, (0, 0))
    assert len(components(walled_off)) == 2


def test_components_skip_blocks():
    maze = Maze(3, 1)
    maze.set_role((0, 1), Role.BLOCK)
    assert components(maze) == [[(0, 0)], [(0, 2)]]
