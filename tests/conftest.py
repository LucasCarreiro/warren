import random

import pytest

from warren.formats import loads_text
from warren.generate import braid, carve
from warren.grid import Maze, Role


def text(*rows: str) -> str:
    return "\n".join(rows) + "\n"


RING = text(
    "+---+---+---+",
    "| S         |",
    "+   +---+   +",
    "|   |   |   |",
    "+   +---+   +",
    "|         G |",
    "+---+---+---+",
)

LINE = text(
    "+---+---+---+---+",
    "| S           G |",
    "+---+---+---+---+",
)

TINY_TREE = text(
    "+---+---+---+",
    "| S |       |",
    "+   +   +   +",
    "|       | G |",
    "+---+---+---+",
)

WALLED_OFF = text(
    "+---+---+---+",
    "| S |     G |",
    "+   +---+   +",
    "|   |       |",
    "+---+---+---+",
)


def drawing(*rows: str) -> Maze:
    return loads_text("\n".join(rows))


@pytest.fixture
def ring() -> Maze:
    return drawing(RING)


@pytest.fixture
def line() -> Maze:
    return drawing(LINE)


@pytest.fixture
def tree() -> Maze:
    return drawing(TINY_TREE)


@pytest.fixture
def walled_off() -> Maze:
    return drawing(WALLED_OFF)


def random_maze(seed: int, width: int = 5, height: int = 4, share: float = 0.6, traps: int = 2, gems: int = 0) -> Maze:
    rng = random.Random(seed)
    maze = carve(width, height, rng.choice(["backtracker", "prim", "kruskal", "wilson", "division"]), rng)
    braid(maze, share, rng)
    cells = list(maze.cells())
    rng.shuffle(cells)
    maze.set_role(cells.pop(), Role.START)
    maze.set_role(cells.pop(), Role.GOAL)
    if rng.random() < 0.3:
        maze.set_role(cells.pop(), Role.GOAL)
    for _ in range(traps):
        maze.set_role(cells.pop(), Role.TRAP)
    for _ in range(gems):
        maze.set_role(cells.pop(), Role.GEM)
    return maze
