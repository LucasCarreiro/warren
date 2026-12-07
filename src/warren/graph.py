from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

from warren.grid import DIRECTIONS, OPPOSITE, Cell, Maze, Role

ROLE_KINDS = {Role.START: "start", Role.GOAL: "goal", Role.TRAP: "trap", Role.GEM: "gem"}
DEGREE_KINDS = {0: "isolated", 1: "dead end", 3: "junction", 4: "crossroads"}
KIND_PLURALS = {
    "start": "starts",
    "goal": "goals",
    "trap": "traps",
    "gem": "gems",
    "dead end": "dead ends",
    "junction": "junctions",
    "crossroads": "crossroads",
    "isolated": "isolated cells",
    "loop": "loop anchors",
}
KIND_ORDER = ("start", "goal", "trap", "gem", "dead end", "junction", "crossroads", "isolated", "loop")
SHAPES = {"start": "doublecircle", "goal": "doublecircle", "trap": "diamond", "gem": "diamond"}


@dataclass(frozen=True)
class Corridor:
    cells: tuple[Cell, ...]

    @property
    def ends(self) -> tuple[Cell, Cell]:
        return self.cells[0], self.cells[-1]

    @property
    def length(self) -> int:
        return len(self.cells) - 1

    def walk(self, origin: Cell) -> tuple[Cell, ...]:
        if origin == self.cells[0]:
            return self.cells
        if origin == self.cells[-1]:
            return tuple(reversed(self.cells))
        raise ValueError(f"{origin} is not an end of this corridor")


@dataclass
class JunctionGraph:
    nodes: dict[Cell, str]
    corridors: list[Corridor]
    links: dict[Cell, list[Corridor]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.links = {cell: [] for cell in self.nodes}
        for corridor in self.corridors:
            first, last = corridor.ends
            self.links[first].append(corridor)
            if last != first:
                self.links[last].append(corridor)

    def kinds(self) -> dict[str, int]:
        tally = Counter(self.nodes.values())
        return {kind: tally[kind] for kind in KIND_ORDER if tally[kind]}

    def compression(self, maze: Maze) -> float:
        open_cells = sum(1 for cell in maze.cells() if maze.is_passable(cell))
        return len(self.nodes) / open_cells if open_cells else 0.0


def node_kind(maze: Maze, cell: Cell) -> str | None:
    role = maze.role(cell)
    if role is Role.BLOCK:
        return None
    if role in ROLE_KINDS:
        return ROLE_KINDS[role]
    return DEGREE_KINDS.get(maze.degree(cell))


def _trace(maze: Maze, origin: Cell, direction: int, nodes: dict[Cell, str]) -> tuple[list[Cell], int]:
    cells = [origin]
    heading = direction
    current = maze.step(origin, direction)
    cells.append(current)
    while current not in nodes:
        back = OPPOSITE[heading]
        heading = next(side for side in DIRECTIONS if maze.is_open(current, side) and side != back)
        current = maze.step(current, heading)
        cells.append(current)
    return cells, heading


def build_graph(maze: Maze) -> JunctionGraph:
    nodes: dict[Cell, str] = {}
    for cell in maze.cells():
        kind = node_kind(maze, cell)
        if kind is not None:
            nodes[cell] = kind
    used: set[tuple[Cell, int]] = set()
    corridors: list[Corridor] = []
    covered: set[Cell] = set(nodes)

    def trace_from(cell: Cell) -> None:
        for direction in DIRECTIONS:
            if not maze.is_open(cell, direction) or (cell, direction) in used:
                continue
            cells, heading = _trace(maze, cell, direction, nodes)
            used.add((cell, direction))
            used.add((cells[-1], OPPOSITE[heading]))
            corridors.append(Corridor(tuple(cells)))
            covered.update(cells)

    for cell in list(nodes):
        trace_from(cell)
    for cell in maze.cells():
        if cell not in covered and maze.is_passable(cell):
            nodes[cell] = "loop"
            covered.add(cell)
            trace_from(cell)
    ordered = {cell: nodes[cell] for cell in sorted(nodes)}
    return JunctionGraph(ordered, corridors)


def node_id(cell: Cell) -> str:
    return f"r{cell[0]}c{cell[1]}"


def to_dot(graph: JunctionGraph, name: str = "maze") -> str:
    safe = "".join(char if char.isalnum() or char == "_" else "_" for char in name) or "maze"
    lines = [f"graph {safe} {{", "  node [shape=circle, fontsize=10];"]
    for cell, kind in graph.nodes.items():
        shape = SHAPES.get(kind, "circle")
        lines.append(f'  {node_id(cell)} [label="{cell[0]},{cell[1]}\\n{kind}", shape={shape}];')
    for corridor in graph.corridors:
        first, last = corridor.ends
        lines.append(f'  {node_id(first)} -- {node_id(last)} [label="{corridor.length}"];')
    lines.append("}")
    return "\n".join(lines) + "\n"


def to_json(graph: JunctionGraph) -> dict:
    return {
        "nodes": [{"cell": list(cell), "kind": kind} for cell, kind in graph.nodes.items()],
        "corridors": [
            {"from": list(corridor.ends[0]), "to": list(corridor.ends[1]), "length": corridor.length}
            for corridor in graph.corridors
        ],
    }
