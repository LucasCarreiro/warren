import random

import pytest
from conftest import drawing

from warren.analysis import analyze, count_decisions, count_turns, longest_route
from warren.formats import load_sample
from warren.generate import braid, carve, place_ends
from warren.grid import Maze, Role
from warren.solve import Costs


def test_ring_report(ring):
    report = analyze(ring)
    assert (report.width, report.height, report.cells) == (3, 3, 9)
    assert report.open_cells == 9
    assert report.blocked == 0
    assert report.passages == 8
    assert report.regions == 2
    assert report.loops == 1
    assert not report.perfect
    assert report.dead_ends == 0
    assert report.corridors == 8
    assert report.junctions == 0 and report.crossroads == 0
    assert report.start == (0, 0)
    assert report.goals == [(2, 2)]
    assert report.unreachable == 1
    assert report.route_steps == 4
    assert report.route_cost == 4
    assert report.route_count == 2
    assert report.decisions == 1
    assert report.turns == 1
    assert report.coverage == pytest.approx(5 / 8)
    assert report.longest_exact is False
    assert report.errors == []
    assert report.warnings == ["1 open cell cannot be reached from the start (1 separate region)"]


def test_tree_report(tree):
    report = analyze(tree)
    assert report.perfect
    assert report.loops == 0
    assert report.dead_ends == 2
    assert report.route_steps == 5
    assert report.decisions == 0
    assert report.turns == 4
    assert report.longest == 5
    assert report.longest_exact
    assert report.graph_nodes == 2 and report.graph_corridors == 1
    assert report.warnings == [] and report.errors == []


def test_generated_mazes_are_perfect():
    for algorithm in ("backtracker", "prim", "kruskal", "wilson", "division"):
        maze = carve(10, 7, algorithm, random.Random(9))
        place_ends(maze)
        report = analyze(maze)
        assert report.perfect, algorithm
        assert report.dead_ends + report.corridors + report.junctions + report.crossroads == 70
        assert report.route_steps == report.longest
        assert report.route_count == 1


def test_braided_maze_counts_loops():
    maze = carve(10, 10, "backtracker", random.Random(1))
    opened = braid(maze, 0.6, random.Random(1))
    place_ends(maze)
    report = analyze(maze)
    assert report.loops == opened
    assert not report.perfect
    assert not report.longest_exact


def test_missing_endpoints_are_errors():
    maze = Maze(3, 3)
    maze.open_everything()
    report = analyze(maze)
    assert report.errors == ["the maze has no start (S)"]
    assert report.route_steps is None
    assert report.unreachable is None
    assert report.longest == 4


def test_no_route_is_an_error(walled_off):
    report = analyze(walled_off)
    assert "no route leads from the start to a goal" in report.errors
    assert report.route_count == 0


def test_lost_gems_and_goals(walled_off):
    walled_off.set_role((0, 0), Role.FLOOR)
    walled_off.set_role((1, 0), Role.START)
    walled_off.set_role((0, 0), Role.GOAL)
    walled_off.set_role((1, 2), Role.GEM)
    report = analyze(walled_off)
    assert report.errors == ["gem (1, 2) cannot be reached from the start"]
    assert "goal (0, 2) cannot be reached" in report.warnings
    assert report.route_steps == 1


def test_trap_costs_feed_the_report(ring):
    ring.set_role((0, 1), Role.TRAP)
    ring.set_role((1, 0), Role.TRAP)
    assert analyze(ring).route_cost == 9
    assert analyze(ring, Costs(trap_penalty=0)).route_cost == 4
    assert analyze(ring, Costs(avoid_traps=True)).errors == ["no route leads from the start to a goal"]


def test_blocked_cells_are_counted():
    maze = load_sample("courtyard")
    report = analyze(maze)
    assert report.blocked == 8
    assert report.open_cells == 14 * 8 - 8
    assert len(report.goals) == 2
    assert report.unreachable == 0


def test_count_turns_and_decisions():
    assert count_turns([(0, 0), (0, 1), (0, 2)]) == 0
    assert count_turns([(0, 0), (0, 1), (1, 1), (1, 2)]) == 2
    assert count_turns([(0, 0)]) == 0
    maze = Maze(3, 3)
    maze.open_everything()
    assert count_decisions(maze, [(0, 0), (0, 1), (1, 1)]) == 2
    assert count_decisions(maze, [(0, 0)]) == 0


def test_longest_route_of_nothing():
    assert longest_route(Maze(2, 2), []) == 0


def test_report_to_dict(ring):
    data = analyze(ring).to_dict()
    assert data["start"] == [0, 0]
    assert data["goals"] == [[2, 2]]
    assert data["route_count"] == 2
    assert data["perfect"] is False


def test_report_on_the_island_sample():
    report = analyze(load_sample("island"))
    assert report.regions == 1
    assert report.route_steps == 11


def test_corner_start_in_open_room():
    maze = drawing(
        "+---+---+",
        "| S     |",
        "+   +   +",
        "|     G |",
        "+---+---+",
    )
    report = analyze(maze)
    assert report.route_count == 2
    assert report.decisions == 1
    assert report.longest == 2
