import random

import pytest

from warren.formats import dumps_text
from warren.generate import (
    ALGORITHMS,
    MAX_SEED,
    Blueprint,
    braid,
    build,
    carve,
    dead_ends,
    distances,
    longest_path_ends,
    place_ends,
    scatter,
)
from warren.grid import Maze, MazeError, Role, components

SIZES = [(1, 1), (1, 7), (7, 1), (2, 2), (5, 3), (12, 9), (30, 20)]


def is_perfect(maze: Maze) -> bool:
    open_cells = sum(1 for cell in maze.cells() if maze.is_passable(cell))
    return maze.passage_count() == open_cells - 1 and len(components(maze)) == 1


@pytest.mark.parametrize("algorithm", sorted(ALGORITHMS))
@pytest.mark.parametrize("width, height", SIZES)
def test_every_algorithm_makes_a_perfect_maze(algorithm, width, height):
    for seed in range(3):
        maze = carve(width, height, algorithm, random.Random(seed))
        assert is_perfect(maze), (algorithm, width, height, seed)


@pytest.mark.parametrize("algorithm", sorted(ALGORITHMS))
def test_same_seed_same_maze(algorithm):
    first = carve(14, 9, algorithm, random.Random(42))
    second = carve(14, 9, algorithm, random.Random(42))
    third = carve(14, 9, algorithm, random.Random(43))
    assert first == second
    assert first != third


def test_unknown_algorithm():
    with pytest.raises(MazeError, match="unknown algorithm 'maze'"):
        carve(3, 3, "maze")


def test_carve_without_rng_still_works():
    assert is_perfect(carve(6, 6))


def test_backtracker_has_longer_corridors_than_prim():
    def share_of_dead_ends(algorithm):
        total = 0
        for seed in range(5):
            total += len(dead_ends(carve(20, 20, algorithm, random.Random(seed))))
        return total

    assert share_of_dead_ends("backtracker") < share_of_dead_ends("prim")


def test_division_draws_long_straight_walls():
    maze = carve(16, 16, "division", random.Random(3))
    longest = 0
    for row in range(maze.height - 1):
        run = 0
        for col in range(maze.width):
            run = 0 if maze.is_open((row, col), 4) else run + 1
            longest = max(longest, run)
    assert longest >= 8


def test_dead_ends_lists_degree_one_cells(tree):
    assert dead_ends(tree) == [(0, 0), (1, 2)]


def test_braid_zero_changes_nothing():
    maze = carve(10, 10, "prim", random.Random(1))
    before = maze.copy()
    assert braid(maze, 0, random.Random(1)) == 0
    assert maze == before


def test_full_braid_removes_every_dead_end():
    for algorithm in ALGORITHMS:
        maze = carve(12, 8, algorithm, random.Random(5))
        opened = braid(maze, 1.0, random.Random(5))
        assert opened > 0
        assert dead_ends(maze) == []
        assert len(components(maze)) == 1


def test_partial_braid_adds_loops():
    maze = carve(20, 20, "prim", random.Random(2))
    before = len(dead_ends(maze))
    opened = braid(maze, 0.5, random.Random(2))
    assert 0 < opened <= round(0.5 * before)
    assert maze.passage_count() == 400 - 1 + opened
    assert len(dead_ends(maze)) < before


@pytest.mark.parametrize("share", [-0.1, 1.5])
def test_braid_share_range(share):
    with pytest.raises(MazeError, match="between 0 and 1"):
        braid(Maze(3, 3), share)


def test_braid_cannot_fix_a_one_cell_wide_corridor():
    maze = carve(1, 5, "backtracker", random.Random(0))
    assert braid(maze, 1.0) == 0
    assert len(dead_ends(maze)) == 2


def test_braid_skips_blocked_neighbours():
    maze = Maze(2, 2)
    maze.set_role((0, 1), Role.BLOCK)
    maze.set_role((1, 1), Role.BLOCK)
    maze.carve((0, 0), 4)
    assert braid(maze, 1.0) == 0


def test_distances(line):
    assert distances(line, (0, 0)) == {(0, 0): 0, (0, 1): 1, (0, 2): 2, (0, 3): 3}


def test_longest_path_ends_on_a_tree(tree):
    assert longest_path_ends(tree) == ((0, 0), (1, 2), 5)


def test_longest_path_ends_needs_open_cells():
    maze = Maze(2, 1)
    maze.set_role((0, 0), Role.BLOCK)
    maze.set_role((0, 1), Role.BLOCK)
    with pytest.raises(MazeError, match="no open cells"):
        longest_path_ends(maze)


def test_place_ends_far_uses_the_longest_path():
    for seed in range(5):
        maze = carve(9, 7, "wilson", random.Random(seed))
        start, goal = place_ends(maze)
        _, _, length = longest_path_ends(maze)
        assert distances(maze, start)[goal] == length
        assert maze.start == start and maze.goals == [goal]
        assert maze.index(start) < maze.index(goal)


def test_place_ends_corners():
    maze = carve(5, 4, "kruskal", random.Random(0))
    assert place_ends(maze, "corners") == ((0, 0), (3, 4))


def test_place_ends_replaces_old_ends():
    maze = carve(5, 4, "kruskal", random.Random(0))
    place_ends(maze, "corners")
    place_ends(maze, "far")
    assert maze.count(Role.START) == 1
    assert maze.count(Role.GOAL) == 1


def test_place_ends_errors():
    with pytest.raises(MazeError, match="unknown ends mode"):
        place_ends(Maze(2, 2), "middle")
    with pytest.raises(MazeError, match="at least two cells"):
        place_ends(Maze(1, 1))
    with pytest.raises(MazeError, match="no two cells are connected"):
        place_ends(Maze(2, 2))
    blocked = Maze(2, 2)
    blocked.set_role((0, 0), Role.BLOCK)
    with pytest.raises(MazeError, match="corner"):
        place_ends(blocked, "corners")


def test_scatter_places_on_free_floor_only():
    maze = carve(6, 6, "prim", random.Random(4))
    place_ends(maze)
    traps = scatter(maze, Role.TRAP, 5, random.Random(1))
    assert len(traps) == 5 == maze.count(Role.TRAP)
    assert traps == sorted(traps)
    gems = scatter(maze, Role.GEM, 29, random.Random(1))
    assert not set(gems) & set(traps)
    assert maze.count(Role.FLOOR) == 0


def test_scatter_limits():
    maze = Maze(2, 2)
    assert scatter(maze, Role.GEM, 0) == []
    with pytest.raises(MazeError, match="only 4 free cells"):
        scatter(maze, Role.GEM, 5)
    with pytest.raises(MazeError, match="negative"):
        scatter(maze, Role.TRAP, -1)


def test_build_is_repeatable_with_a_seed():
    blueprint = Blueprint(12, 8, algorithm="kruskal", seed=77, braid=0.3, traps=3, gems=2)
    first = build(blueprint)
    second = build(Blueprint(12, 8, algorithm="kruskal", seed=77, braid=0.3, traps=3, gems=2))
    assert first == second
    assert dumps_text(first) == dumps_text(second)
    assert first.count(Role.TRAP) == 3 and first.count(Role.GEM) == 2
    assert first.start is not None and len(first.goals) == 1


def test_build_picks_a_seed_when_missing():
    blueprint = Blueprint(5, 5)
    build(blueprint)
    assert 1 <= blueprint.seed <= MAX_SEED


def test_blueprint_describe():
    assert Blueprint(8, 4, seed=3).describe() == "backtracker 8x4, seed 3"
    text = Blueprint(8, 4, algorithm="prim", seed=3, braid=0.25, ends="corners", traps=2, gems=1).describe()
    assert text == "prim 8x4, seed 3, braid 0.25, ends corners, traps 2, gems 1"


def test_build_reports_crowding():
    with pytest.raises(MazeError, match="cannot place 9 gems"):
        build(Blueprint(3, 3, seed=1, gems=9))
