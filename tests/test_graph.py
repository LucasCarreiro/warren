import random
from collections import Counter

import pytest
from conftest import random_maze

from warren.generate import braid, carve
from warren.graph import Corridor, build_graph, node_id, node_kind, to_dot, to_json
from warren.grid import EAST, NORTH, SOUTH, WEST, Maze, Role


def check_partition(maze: Maze) -> None:
    graph = build_graph(maze)
    edges = Counter()
    for corridor in graph.corridors:
        cells = corridor.cells
        assert cells[0] in graph.nodes and cells[-1] in graph.nodes
        for inner in cells[1:-1]:
            assert inner not in graph.nodes
            assert maze.degree(inner) == 2
        for a, b in zip(cells, cells[1:]):
            assert b in maze.exits(a)
            edges[frozenset((a, b))] += 1
    assert sum(corridor.length for corridor in graph.corridors) == maze.passage_count()
    assert set(edges) == {frozenset(pair) for pair in maze.passages()}
    assert all(count == 1 for count in edges.values())
    for node in graph.nodes:
        ends = sum((corridor.ends[0] == node) + (corridor.ends[1] == node) for corridor in graph.corridors)
        assert ends == maze.degree(node)


@pytest.mark.parametrize("seed", range(30))
def test_corridors_cover_every_passage_once(seed):
    check_partition(random_maze(seed, 7, 6, share=(seed % 5) / 4, gems=1))


@pytest.mark.parametrize("algorithm", ["backtracker", "prim", "division"])
def test_perfect_mazes_give_trees(algorithm):
    maze = carve(12, 10, algorithm, random.Random(1))
    graph = build_graph(maze)
    assert len(graph.corridors) == len(graph.nodes) - 1
    check_partition(maze)


def test_tree_graph_squeezes_the_winding_corridor(tree):
    graph = build_graph(tree)
    assert graph.nodes == {(0, 0): "start", (1, 2): "goal"}
    assert [corridor.cells for corridor in graph.corridors] == [((0, 0), (1, 0), (1, 1), (0, 1), (0, 2), (1, 2))]


def test_line_graph_is_one_corridor(line):
    graph = build_graph(line)
    assert graph.nodes == {(0, 0): "start", (0, 3): "goal"}
    assert graph.corridors == [Corridor(((0, 0), (0, 1), (0, 2), (0, 3)))]
    assert graph.corridors[0].length == 3


def test_ring_graph(ring):
    graph = build_graph(ring)
    assert graph.nodes == {(0, 0): "start", (1, 1): "isolated", (2, 2): "goal"}
    assert sorted(corridor.length for corridor in graph.corridors) == [4, 4]
    assert graph.kinds() == {"start": 1, "goal": 1, "isolated": 1}
    assert len(graph.links[(0, 0)]) == 2
    assert graph.links[(1, 1)] == []


def test_pure_loop_gets_an_anchor():
    maze = Maze(2, 2)
    maze.open_everything()
    graph = build_graph(maze)
    assert graph.nodes == {(0, 0): "loop"}
    assert len(graph.corridors) == 1
    corridor = graph.corridors[0]
    assert corridor.ends == ((0, 0), (0, 0))
    assert corridor.length == 4
    assert graph.links[(0, 0)] == [corridor]


def test_self_loop_from_a_junction():
    maze = Maze(3, 2)
    maze.carve((0, 0), EAST)
    maze.carve((0, 1), EAST)
    maze.carve((0, 2), SOUTH)
    maze.carve((1, 2), WEST)
    maze.carve((1, 1), NORTH)
    maze.set_role((0, 0), Role.START)
    graph = build_graph(maze)
    assert graph.nodes == {(0, 0): "start", (0, 1): "junction", (1, 0): "isolated"}
    assert [corridor.cells for corridor in graph.corridors] == [
        ((0, 0), (0, 1)),
        ((0, 1), (0, 2), (1, 2), (1, 1), (0, 1)),
    ]
    assert len(graph.links[(0, 1)]) == 2
    check_partition(maze)


def test_corridor_walk():
    corridor = Corridor(((0, 0), (0, 1), (1, 1)))
    assert corridor.walk((0, 0)) == ((0, 0), (0, 1), (1, 1))
    assert corridor.walk((1, 1)) == ((1, 1), (0, 1), (0, 0))
    with pytest.raises(ValueError):
        corridor.walk((0, 1))


def test_node_kinds():
    maze = Maze(3, 3)
    maze.open_everything()
    assert node_kind(maze, (1, 1)) == "crossroads"
    assert node_kind(maze, (0, 1)) == "junction"
    assert node_kind(maze, (0, 0)) is None
    maze.set_role((0, 0), Role.GEM)
    assert node_kind(maze, (0, 0)) == "gem"
    maze.set_role((2, 2), Role.TRAP)
    assert node_kind(maze, (2, 2)) == "trap"
    maze.set_role((2, 0), Role.BLOCK)
    assert node_kind(maze, (2, 0)) is None
    lone = Maze(1, 1)
    assert node_kind(lone, (0, 0)) == "isolated"


def test_graph_shrinks_winding_mazes():
    maze = carve(30, 30, "backtracker", random.Random(2))
    graph = build_graph(maze)
    assert graph.compression(maze) < 0.4


def test_compression_of_an_all_blocked_maze():
    maze = Maze(1, 1)
    maze.set_role((0, 0), Role.BLOCK)
    graph = build_graph(maze)
    assert graph.nodes == {}
    assert graph.compression(maze) == 0.0


def test_braided_maze_has_cycles():
    maze = carve(10, 10, "kruskal", random.Random(3))
    braid(maze, 1.0, random.Random(3))
    graph = build_graph(maze)
    assert len(graph.corridors) > len(graph.nodes) - 1


def test_dot_export(line):
    text = to_dot(build_graph(line), "my maze!")
    assert text.startswith("graph my_maze_ {\n")
    assert 'r0c0 [label="0,0\\nstart", shape=doublecircle];' in text
    assert 'r0c0 -- r0c3 [label="3"];' in text
    assert text.rstrip().endswith("}")
    assert to_dot(build_graph(line), "").startswith("graph maze {")


def test_json_export(ring):
    data = to_json(build_graph(ring))
    assert data["nodes"][0] == {"cell": [0, 0], "kind": "start"}
    assert len(data["corridors"]) == 2
    assert all(item["length"] == 4 for item in data["corridors"])


def test_node_id():
    assert node_id((12, 3)) == "r12c3"
