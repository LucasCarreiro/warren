from __future__ import annotations

from collections.abc import Iterator
from enum import IntEnum

Cell = tuple[int, int]

MAX_SIDE = 1024

NORTH = 1
EAST = 2
SOUTH = 4
WEST = 8
DIRECTIONS = (NORTH, EAST, SOUTH, WEST)
DELTAS = {NORTH: (-1, 0), EAST: (0, 1), SOUTH: (1, 0), WEST: (0, -1)}
OPPOSITE = {NORTH: SOUTH, EAST: WEST, SOUTH: NORTH, WEST: EAST}
DIRECTION_NAMES = {NORTH: "north", EAST: "east", SOUTH: "south", WEST: "west"}
ALL_SIDES = NORTH | EAST | SOUTH | WEST


class MazeError(ValueError):
    pass


class Role(IntEnum):
    FLOOR = 0
    START = 1
    GOAL = 2
    TRAP = 3
    GEM = 4
    BLOCK = 5

    @property
    def label(self) -> str:
        return self.name.lower()


def check_size(width: int, height: int) -> None:
    for name, value in (("width", width), ("height", height)):
        if not isinstance(value, int) or isinstance(value, bool):
            raise MazeError(f"{name} must be a whole number, got {value!r}")
        if not 1 <= value <= MAX_SIDE:
            raise MazeError(f"{name} must be between 1 and {MAX_SIDE}, got {value}")


def direction_between(a: Cell, b: Cell) -> int:
    delta = (b[0] - a[0], b[1] - a[1])
    for direction, step in DELTAS.items():
        if step == delta:
            return direction
    raise MazeError(f"cells {a} and {b} are not next to each other")


def manhattan(a: Cell, b: Cell) -> int:
    return abs(a[0] - b[0]) + abs(a[1] - b[1])


class Maze:
    __slots__ = ("width", "height", "_sides", "_roles")

    def __init__(self, width: int, height: int) -> None:
        check_size(width, height)
        self.width = width
        self.height = height
        self._sides = bytearray(width * height)
        self._roles = bytearray(width * height)

    @property
    def size(self) -> int:
        return self.width * self.height

    def __contains__(self, cell: object) -> bool:
        if not isinstance(cell, tuple) or len(cell) != 2:
            return False
        row, col = cell
        return isinstance(row, int) and isinstance(col, int) and 0 <= row < self.height and 0 <= col < self.width

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Maze):
            return NotImplemented
        return (
            self.width == other.width
            and self.height == other.height
            and self._sides == other._sides
            and self._roles == other._roles
        )

    __hash__ = None

    def __repr__(self) -> str:
        return f"Maze(width={self.width}, height={self.height}, passages={self.passage_count()})"

    def _check(self, cell: Cell) -> int:
        if cell not in self:
            raise MazeError(f"cell {cell} is outside the {self.width}x{self.height} grid")
        return cell[0] * self.width + cell[1]

    def index(self, cell: Cell) -> int:
        return self._check(cell)

    def cell_at(self, index: int) -> Cell:
        if not 0 <= index < self.size:
            raise MazeError(f"index {index} is outside the grid")
        return divmod(index, self.width)

    def cells(self) -> Iterator[Cell]:
        for row in range(self.height):
            for col in range(self.width):
                yield (row, col)

    def role(self, cell: Cell) -> Role:
        return Role(self._roles[self._check(cell)])

    def set_role(self, cell: Cell, role: Role) -> None:
        index = self._check(cell)
        role = Role(role)
        if role is Role.BLOCK:
            for direction in DIRECTIONS:
                if self._sides[index] & direction:
                    self.close(cell, direction)
        self._roles[index] = role

    def is_passable(self, cell: Cell) -> bool:
        return self._roles[self._check(cell)] != Role.BLOCK

    def sides(self, cell: Cell) -> int:
        return self._sides[self._check(cell)]

    def is_open(self, cell: Cell, direction: int) -> bool:
        return bool(self._sides[self._check(cell)] & direction)

    def step(self, cell: Cell, direction: int) -> Cell | None:
        self._check(cell)
        delta_row, delta_col = DELTAS[direction]
        target = (cell[0] + delta_row, cell[1] + delta_col)
        return target if target in self else None

    def adjacent(self, cell: Cell) -> list[tuple[int, Cell]]:
        self._check(cell)
        found = []
        for direction in DIRECTIONS:
            delta_row, delta_col = DELTAS[direction]
            target = (cell[0] + delta_row, cell[1] + delta_col)
            if target in self:
                found.append((direction, target))
        return found

    def exits(self, cell: Cell) -> list[Cell]:
        sides = self._sides[self._check(cell)]
        row, col = cell
        found = []
        for direction in DIRECTIONS:
            if sides & direction:
                delta_row, delta_col = DELTAS[direction]
                found.append((row + delta_row, col + delta_col))
        return found

    def degree(self, cell: Cell) -> int:
        return bin(self._sides[self._check(cell)]).count("1")

    def carve(self, cell: Cell, direction: int) -> Cell:
        index = self._check(cell)
        target = self.step(cell, direction)
        if target is None:
            raise MazeError(f"cannot open the {DIRECTION_NAMES[direction]} side of {cell}: it is the outer wall")
        other = self._check(target)
        if self._roles[index] == Role.BLOCK or self._roles[other] == Role.BLOCK:
            raise MazeError(f"cannot open a passage between {cell} and {target}: one of them is blocked")
        self._sides[index] |= direction
        self._sides[other] |= OPPOSITE[direction]
        return target

    def close(self, cell: Cell, direction: int) -> None:
        index = self._check(cell)
        target = self.step(cell, direction)
        self._sides[index] &= ~direction & ALL_SIDES
        if target is not None:
            self._sides[self._check(target)] &= ~OPPOSITE[direction] & ALL_SIDES

    def carve_between(self, a: Cell, b: Cell) -> None:
        self.carve(a, direction_between(a, b))

    def open_everything(self) -> None:
        for cell in self.cells():
            if not self.is_passable(cell):
                continue
            for direction in (EAST, SOUTH):
                target = self.step(cell, direction)
                if target is not None and self.is_passable(target):
                    self.carve(cell, direction)

    def find(self, role: Role) -> list[Cell]:
        wanted = int(role)
        return [divmod(index, self.width) for index, value in enumerate(self._roles) if value == wanted]

    def count(self, role: Role) -> int:
        return self._roles.count(int(role))

    @property
    def start(self) -> Cell | None:
        starts = self.find(Role.START)
        return starts[0] if starts else None

    @property
    def goals(self) -> list[Cell]:
        return self.find(Role.GOAL)

    def passages(self) -> Iterator[tuple[Cell, Cell]]:
        for cell in self.cells():
            sides = self._sides[cell[0] * self.width + cell[1]]
            if sides & EAST:
                yield cell, (cell[0], cell[1] + 1)
            if sides & SOUTH:
                yield cell, (cell[0] + 1, cell[1])

    def passage_count(self) -> int:
        return sum(1 for _ in self.passages())

    def copy(self) -> Maze:
        twin = Maze(self.width, self.height)
        twin._sides[:] = self._sides
        twin._roles[:] = self._roles
        return twin

    def clear_role(self, role: Role) -> None:
        for cell in self.find(role):
            self._roles[self.index(cell)] = Role.FLOOR


def endpoints(maze: Maze) -> tuple[Cell, list[Cell]]:
    starts = maze.find(Role.START)
    goals = maze.goals
    if not starts:
        raise MazeError("the maze has no start (S)")
    if len(starts) > 1:
        listed = ", ".join(str(cell) for cell in starts)
        raise MazeError(f"the maze has {len(starts)} starts ({listed}); keep exactly one")
    if not goals:
        raise MazeError("the maze has no goal (G)")
    return starts[0], goals


def reachable(maze: Maze, origin: Cell) -> set[Cell]:
    seen = {origin}
    frontier = [origin]
    while frontier:
        current = frontier.pop()
        for target in maze.exits(current):
            if target not in seen:
                seen.add(target)
                frontier.append(target)
    return seen


def components(maze: Maze) -> list[list[Cell]]:
    seen: set[Cell] = set()
    groups = []
    for origin in maze.cells():
        if not maze.is_passable(origin):
            continue
        if origin in seen:
            continue
        seen.add(origin)
        group = [origin]
        frontier = [origin]
        while frontier:
            current = frontier.pop()
            for target in maze.exits(current):
                if target not in seen:
                    seen.add(target)
                    group.append(target)
                    frontier.append(target)
        groups.append(group)
    return groups
