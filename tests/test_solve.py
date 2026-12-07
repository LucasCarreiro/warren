import itertools
import random

import pytest
from conftest import drawing, random_maze

from warren.formats import load_sample
from warren.generate import carve, place_ends
from warren.grid import NORTH, Maze, MazeError, Role
from warren.solve import (
    ALGORITHMS,
    MAX_TOUR_GEMS,
    OPTIMAL,
    Costs,
    NoRoute,
    best_routes,
    collect,
    erase_loops,
    moves,
    route_cost,
    solve,
    wall_follower,
)


def simple_paths(maze: Maze, costs: Costs):
    start = maze.start
    goals = set(maze.goals)
    found = []
    stack = [(start, [start])]
    while stack:
        cell, trail = stack.pop()
        if cell in goals:
            found.append(trail)
            continue
        for target, _ in moves(maze, cell, costs):
            if target not in trail:
                stack.append((target, trail + [target]))
    return found


def brute_best(maze: Maze, costs: Costs):
    paths = simple_paths(maze, costs)
    if not paths:
        return None, 0
    prices = [route_cost(maze, path, costs) for path in paths]
    best = min(prices)
    return best, prices.count(best)


def valid_route(maze: Maze, path, costs: Costs) -> bool:
    return path[0] == maze.start and path[-1] in maze.goals and route_cost(maze, path, costs) is not None


def test_costs_defaults_and_validation():
    costs = Costs()
    assert costs.enter(Role.FLOOR) == 1
    assert costs.enter(Role.GEM) == 1
    assert costs.enter(Role.TRAP) == 6
    assert costs.enter(Role.BLOCK) is None
    assert Costs(avoid_traps=True).enter(Role.TRAP) is None
    assert Costs(trap_penalty=0).enter(Role.TRAP) == 1
    for bad in (-1, 1.5, True):
        with pytest.raises(MazeError, match="trap penalty"):
            Costs(trap_penalty=bad)


def test_route_cost(ring):
    assert route_cost(ring, [(0, 0), (0, 1), (0, 2), (1, 2), (2, 2)], Costs()) == 4
    assert route_cost(ring, [(0, 0), (1, 1)], Costs()) is None
    assert route_cost(ring, [(0, 0)], Costs()) == 0


def test_moves_respect_walls_and_traps(ring):
    ring.set_role((0, 1), Role.TRAP)
    assert moves(ring, (0, 0), Costs()) == [((0, 1), 6), ((1, 0), 1)]
    assert moves(ring, (0, 0), Costs(avoid_traps=True)) == [((1, 0), 1)]


@pytest.mark.parametrize("algorithm", sorted(ALGORITHMS))
def test_every_algorithm_solves_the_line(algorithm, line):
    result = solve(line, algorithm)
    assert result.found
    assert result.path == [(0, 0), (0, 1), (0, 2), (0, 3)]
    assert result.cost == 3
    assert result.steps == 3
    assert result.algorithm == algorithm
    assert result.explored


@pytest.mark.parametrize("algorithm", sorted(ALGORITHMS))
def test_every_algorithm_reports_no_route(algorithm, walled_off):
    result = solve(walled_off, algorithm)
    assert not result.found
    assert result.cost is None and result.steps is None
    assert (0, 2) not in result.explored


@pytest.mark.parametrize("algorithm", sorted(ALGORITHMS))
@pytest.mark.parametrize("seed", range(25))
def test_routes_are_valid_on_random_mazes(algorithm, seed):
    maze = random_maze(seed)
    costs = Costs(trap_penalty=seed % 4)
    result = solve(maze, algorithm, costs)
    best, _ = brute_best(maze, costs)
    if algorithm == "wall":
        if result.found:
            assert valid_route(maze, result.path, costs)
        return
    assert result.found == (best is not None)
    if result.found:
        assert valid_route(maze, result.path, costs)
        assert result.cost == route_cost(maze, result.path, costs)
        assert len(set(result.path)) == len(result.path)


@pytest.mark.parametrize("algorithm", sorted(OPTIMAL))
@pytest.mark.parametrize("seed", range(40))
def test_optimal_algorithms_find_the_cheapest_route(algorithm, seed):
    maze = random_maze(seed, traps=3)
    costs = Costs(trap_penalty=seed % 7, avoid_traps=seed % 5 == 0)
    best, _ = brute_best(maze, costs)
    result = solve(maze, algorithm, costs)
    assert result.cost == best


@pytest.mark.parametrize("seed", range(25))
def test_bfs_finds_the_fewest_steps(seed):
    maze = random_maze(seed)
    costs = Costs()
    paths = simple_paths(maze, costs)
    result = solve(maze, "bfs", costs)
    if paths:
        assert result.steps == min(len(path) - 1 for path in paths)


def test_traps_change_the_route(ring):
    ring.set_role((0, 1), Role.TRAP)
    result = solve(ring, "astar")
    assert result.path == [(0, 0), (1, 0), (2, 0), (2, 1), (2, 2)]
    assert result.cost == 4
    free = solve(ring, "astar", Costs(trap_penalty=0))
    assert free.cost == 4


def test_bfs_ignores_trap_penalties(ring):
    ring.set_role((1, 0), Role.TRAP)
    ring.set_role((0, 1), Role.TRAP)
    result = solve(ring, "bfs")
    assert result.steps == 4
    assert result.cost == 9


def test_avoided_traps_can_cut_the_maze(line):
    line.set_role((0, 2), Role.TRAP)
    assert solve(line, "astar").cost == 8
    for algorithm in ALGORITHMS:
        assert not solve(line, algorithm, Costs(avoid_traps=True)).found


def test_nearest_of_several_goals(line):
    line.set_role((0, 1), Role.GOAL)
    result = solve(line, "dijkstra")
    assert result.path == [(0, 0), (0, 1)]


def test_astar_examines_fewer_cells_than_dijkstra_on_open_ground():
    maze = Maze(25, 25)
    maze.open_everything()
    maze.set_role((12, 0), Role.START)
    maze.set_role((12, 24), Role.GOAL)
    astar = solve(maze, "astar")
    dijkstra = solve(maze, "dijkstra")
    assert astar.cost == dijkstra.cost == 24
    assert len(astar.explored) < len(dijkstra.explored) / 5


def test_greedy_heads_for_the_goal_first():
    maze = drawing(
        "+---+---+---+---+---+",
        "|                   |",
        "+   +---+---+---+   +",
        "| S             | G |",
        "+---+---+---+---+---+",
    )
    greedy = solve(maze, "greedy")
    assert greedy.cost == 6
    assert greedy.explored[:4] == [(1, 0), (1, 1), (1, 2), (1, 3)]


def test_greedy_and_dfs_can_be_fooled():
    maze = load_sample("garden")
    best = solve(maze, "astar").cost
    assert solve(maze, "greedy").cost > best
    assert solve(maze, "dfs").cost > best


def test_solve_errors(line):
    with pytest.raises(MazeError, match="unknown algorithm 'teleport'"):
        solve(line, "teleport")
    with pytest.raises(MazeError, match="no start"):
        solve(Maze(2, 2))


def test_erase_loops():
    assert erase_loops([1, 2, 3, 2, 4]) == [1, 2, 4]
    assert erase_loops([1, 2, 3, 4, 2, 5, 6, 5, 7]) == [1, 2, 5, 7]
    assert erase_loops([1]) == [1]
    assert erase_loops([1, 2, 1, 2, 3]) == [1, 2, 3]


def test_wall_follower_on_a_tree_walks_back_out_of_dead_ends(tree):
    result = wall_follower(tree)
    assert result.found
    assert result.path == [(0, 0), (1, 0), (1, 1), (0, 1), (0, 2), (1, 2)]
    assert result.walked >= result.steps


def test_wall_follower_hands_differ():
    maze = carve(12, 12, "backtracker", random.Random(8))
    place_ends(maze, "corners")
    right = wall_follower(maze, hand="right")
    left = wall_follower(maze, hand="left")
    assert right.found and left.found
    assert right.path == left.path
    assert right.walked != left.walked


def test_wall_follower_bad_hand(tree):
    with pytest.raises(MazeError, match="hand"):
        wall_follower(tree, hand="both")


@pytest.mark.parametrize("seed", range(10))
def test_wall_follower_always_wins_in_a_perfect_maze(seed):
    maze = carve(9, 9, "wilson", random.Random(seed))
    place_ends(maze)
    result = solve(maze, "wall")
    assert result.found
    assert result.path == solve(maze, "bfs").path


def test_wall_follower_gets_lost_on_an_island():
    maze = drawing(
        "+---+---+---+---+---+",
        "| S                 |",
        "+   +---+---+---+   +",
        "|   |           |   |",
        "+   +   +---+   +   +",
        "|   |   | G |   |   |",
        "+   +   +   +   +   +",
        "|   |           |   |",
        "+   +---+---+---+   +",
        "|                   |",
        "+---+---+---+---+---+",
    )
    assert not solve(maze, "wall").found
    assert not solve(maze, "astar").found
    maze.carve((1, 2), NORTH)
    assert solve(maze, "astar").found
    assert not solve(maze, "wall").found


def test_wall_follower_with_a_stuck_start():
    maze = Maze(2, 1)
    maze.set_role((0, 0), Role.START)
    maze.set_role((0, 1), Role.GOAL)
    result = solve(maze, "wall")
    assert not result.found
    assert result.walked == 0


def test_deadend_examines_every_dead_end(tree):
    result = solve(tree, "deadend")
    assert result.found
    assert result.cost == 5


def test_deadend_keeps_loops_and_still_finds_the_best(ring):
    ring.set_role((0, 2), Role.TRAP)
    result = solve(ring, "deadend")
    assert result.cost == 4
    assert (0, 2) not in result.path


def test_junction_search_examines_nodes_only():
    maze = carve(15, 15, "backtracker", random.Random(4))
    place_ends(maze)
    junction = solve(maze, "junction")
    dijkstra = solve(maze, "dijkstra")
    assert junction.cost == dijkstra.cost
    assert junction.path == dijkstra.path
    assert len(junction.explored) < len(dijkstra.explored)


def test_best_routes_on_the_ring(ring):
    routes = best_routes(ring)
    assert routes.cost == 4
    assert routes.count == 2
    assert routes.goals == [(2, 2)]
    assert sorted(routes.paths()) == [
        [(0, 0), (0, 1), (0, 2), (1, 2), (2, 2)],
        [(0, 0), (1, 0), (2, 0), (2, 1), (2, 2)],
    ]
    assert len(routes.paths(1)) == 1


def test_best_routes_without_a_route(walled_off):
    routes = best_routes(walled_off)
    assert routes.cost is None
    assert routes.count == 0
    assert routes.paths() == []


def test_best_routes_counts_grid_paths():
    maze = Maze(5, 4)
    maze.open_everything()
    maze.set_role((0, 0), Role.START)
    maze.set_role((3, 4), Role.GOAL)
    routes = best_routes(maze)
    assert routes.cost == 7
    assert routes.count == 35
    assert len(routes.paths(100)) == 35
    assert len({tuple(path) for path in routes.paths(100)}) == 35


def test_best_routes_huge_counts_stay_exact():
    maze = Maze(30, 30)
    maze.open_everything()
    maze.set_role((0, 0), Role.START)
    maze.set_role((29, 29), Role.GOAL)
    assert best_routes(maze).count == 30067266499541040


@pytest.mark.parametrize("seed", range(40))
def test_route_counts_match_brute_force(seed):
    maze = random_maze(seed, traps=2)
    costs = Costs(trap_penalty=seed % 3)
    best, count = brute_best(maze, costs)
    routes = best_routes(maze, costs)
    assert routes.cost == best
    assert routes.count == count
    paths = routes.paths(1000)
    assert len(paths) == count
    for path in paths:
        assert valid_route(maze, path, costs)
        assert route_cost(maze, path, costs) == best


def brute_tour(maze: Maze, costs: Costs):
    gems = maze.find(Role.GEM)
    stops = [maze.start, *gems, *maze.goals]
    table = {}
    for origin in stops:
        for target in stops:
            if origin == target:
                table[origin, target] = 0
                continue
            probe = maze.copy()
            probe.clear_role(Role.START)
            probe.clear_role(Role.GOAL)
            for cell, role in ((origin, Role.START), (target, Role.GOAL)):
                if maze.role(cell) is not Role.TRAP:
                    probe.set_role(cell, role)
            if probe.role(origin) is not Role.START or probe.role(target) is not Role.GOAL:
                return None
            table[origin, target] = solve(probe, "dijkstra", costs).cost
    best = None
    for order in itertools.permutations(gems):
        for goal in maze.goals:
            hops = [maze.start, *order, goal]
            parts = [table[a, b] for a, b in zip(hops, hops[1:])]
            if None in parts:
                continue
            total = sum(parts)
            best = total if best is None else min(best, total)
    return best


@pytest.mark.parametrize("seed", range(30))
def test_collect_matches_brute_force(seed):
    maze = random_maze(seed, 5, 4, traps=1, gems=1 + seed % 4)
    costs = Costs(trap_penalty=2)
    expected = brute_tour(maze, costs)
    try:
        tour = collect(maze, costs)
    except NoRoute:
        assert expected is None
        return
    assert tour.cost == expected
    assert route_cost(maze, tour.path, costs) == tour.cost
    assert tour.path[0] == maze.start
    assert tour.path[-1] == tour.goal
    assert tour.goal in maze.goals
    assert sorted(tour.pickups) == maze.find(Role.GEM)
    assert tour.steps == len(tour.path) - 1


def test_collect_without_gems_is_the_cheapest_route(ring):
    tour = collect(ring)
    assert tour.cost == 4
    assert tour.pickups == []


def test_collect_goes_out_of_its_way(line):
    line.set_role((0, 0), Role.FLOOR)
    line.set_role((0, 1), Role.START)
    line.set_role((0, 0), Role.GEM)
    tour = collect(line)
    assert tour.path == [(0, 1), (0, 0), (0, 1), (0, 2), (0, 3)]
    assert tour.cost == 4
    assert tour.pickups == [(0, 0)]


def test_collect_unreachable_gem(walled_off):
    walled_off.set_role((1, 2), Role.GEM)
    with pytest.raises(NoRoute, match=r"\(1, 2\) cannot be reached"):
        collect(walled_off)


def test_collect_unreachable_goal(walled_off):
    walled_off.set_role((1, 0), Role.GEM)
    with pytest.raises(NoRoute, match="no goal"):
        collect(walled_off)


def test_collect_too_many_gems():
    maze = Maze(MAX_TOUR_GEMS + 3, 1)
    maze.open_everything()
    maze.set_role((0, 0), Role.START)
    maze.set_role((0, MAX_TOUR_GEMS + 2), Role.GOAL)
    for col in range(1, MAX_TOUR_GEMS + 2):
        maze.set_role((0, col), Role.GEM)
    with pytest.raises(MazeError, match=f"up to {MAX_TOUR_GEMS} gems"):
        collect(maze)


def test_collect_with_the_most_gems_allowed():
    maze = Maze(MAX_TOUR_GEMS + 2, 1)
    maze.open_everything()
    maze.set_role((0, 0), Role.START)
    maze.set_role((0, MAX_TOUR_GEMS + 1), Role.GOAL)
    for col in range(1, MAX_TOUR_GEMS + 1):
        maze.set_role((0, col), Role.GEM)
    tour = collect(maze)
    assert tour.cost == MAX_TOUR_GEMS + 1
    assert len(tour.pickups) == MAX_TOUR_GEMS


def test_collect_cannot_reach_the_goal_after_the_gems():
    maze = drawing(
        "+---+---+---+",
        "| $   S   ! |",
        "+---+---+---+",
    )
    maze.set_role((0, 2), Role.GOAL)
    maze.set_role((0, 0), Role.GEM)
    tour = collect(maze)
    assert tour.cost == 3
    with pytest.raises(NoRoute):
        collect(drawing("+---+---+---+\n| $   S | G |\n+---+---+---+\n"))
