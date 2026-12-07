from __future__ import annotations

import random
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass

from warren.grid import EAST, SOUTH, Cell, Maze, MazeError, Role

ALGORITHM_HELP = {
    "backtracker": "depth-first carving: long winding corridors and few junctions",
    "prim": "grows from a random edge of the carved area: many short dead ends",
    "kruskal": "joins random neighbours unless that closes a loop: even, bushy texture",
    "wilson": "loop-erased random walks: every possible perfect maze is equally likely",
    "division": "splits rooms with straight walls that each keep one gap: long straight walls",
}
ENDS_HELP = {
    "far": "start and goal at the two ends of the longest path",
    "corners": "start at the top-left corner, goal at the bottom-right corner",
}
MAX_SEED = 999_999


def _backtracker(maze: Maze, rng: random.Random) -> None:
    seen = bytearray(maze.size)
    origin = (rng.randrange(maze.height), rng.randrange(maze.width))
    seen[maze.index(origin)] = 1
    stack = [origin]
    while stack:
        cell = stack[-1]
        options = [(direction, target) for direction, target in maze.adjacent(cell) if not seen[maze.index(target)]]
        if not options:
            stack.pop()
            continue
        direction, target = rng.choice(options)
        maze.carve(cell, direction)
        seen[maze.index(target)] = 1
        stack.append(target)


def _prim(maze: Maze, rng: random.Random) -> None:
    inside = bytearray(maze.size)
    queued = bytearray(maze.size)
    frontier: list[Cell] = []

    def take(cell: Cell) -> None:
        inside[maze.index(cell)] = 1
        for _, target in maze.adjacent(cell):
            spot = maze.index(target)
            if not inside[spot] and not queued[spot]:
                queued[spot] = 1
                frontier.append(target)

    take((rng.randrange(maze.height), rng.randrange(maze.width)))
    while frontier:
        pick = rng.randrange(len(frontier))
        frontier[pick], frontier[-1] = frontier[-1], frontier[pick]
        cell = frontier.pop()
        links = [direction for direction, target in maze.adjacent(cell) if inside[maze.index(target)]]
        maze.carve(cell, rng.choice(links))
        take(cell)


def _kruskal(maze: Maze, rng: random.Random) -> None:
    parent = list(range(maze.size))

    def root(spot: int) -> int:
        while parent[spot] != spot:
            parent[spot] = parent[parent[spot]]
            spot = parent[spot]
        return spot

    walls = []
    for cell in maze.cells():
        for direction in (EAST, SOUTH):
            if maze.step(cell, direction) is not None:
                walls.append((cell, direction))
    rng.shuffle(walls)
    for cell, direction in walls:
        target = maze.step(cell, direction)
        first, second = root(maze.index(cell)), root(maze.index(target))
        if first != second:
            parent[first] = second
            maze.carve(cell, direction)


def _wilson(maze: Maze, rng: random.Random) -> None:
    in_tree = bytearray(maze.size)
    order = list(maze.cells())
    rng.shuffle(order)
    in_tree[maze.index(order[0])] = 1
    for origin in order[1:]:
        if in_tree[maze.index(origin)]:
            continue
        exit_of: dict[Cell, int] = {}
        cell = origin
        while not in_tree[maze.index(cell)]:
            direction, target = rng.choice(maze.adjacent(cell))
            exit_of[cell] = direction
            cell = target
        cell = origin
        while not in_tree[maze.index(cell)]:
            in_tree[maze.index(cell)] = 1
            cell = maze.carve(cell, exit_of[cell])


def _division(maze: Maze, rng: random.Random) -> None:
    maze.open_everything()
    rooms = [(0, 0, maze.height, maze.width)]
    while rooms:
        top, left, tall, wide = rooms.pop()
        if tall < 2 and wide < 2:
            continue
        if tall > wide:
            across = True
        elif wide > tall:
            across = False
        else:
            across = rng.random() < 0.5
        if across:
            split = top + rng.randrange(tall - 1)
            gap = left + rng.randrange(wide)
            for col in range(left, left + wide):
                if col != gap:
                    maze.close((split, col), SOUTH)
            rooms.append((top, left, split - top + 1, wide))
            rooms.append((split + 1, left, top + tall - split - 1, wide))
        else:
            split = left + rng.randrange(wide - 1)
            gap = top + rng.randrange(tall)
            for row in range(top, top + tall):
                if row != gap:
                    maze.close((row, split), EAST)
            rooms.append((top, left, tall, split - left + 1))
            rooms.append((top, split + 1, tall, left + wide - split - 1))


ALGORITHMS: dict[str, Callable[[Maze, random.Random], None]] = {
    "backtracker": _backtracker,
    "prim": _prim,
    "kruskal": _kruskal,
    "wilson": _wilson,
    "division": _division,
}


def carve(width: int, height: int, algorithm: str = "backtracker", rng: random.Random | None = None) -> Maze:
    if algorithm not in ALGORITHMS:
        raise MazeError(f"unknown algorithm {algorithm!r}; choose from {', '.join(ALGORITHMS)}")
    maze = Maze(width, height)
    ALGORITHMS[algorithm](maze, rng or random.Random())
    return maze


def dead_ends(maze: Maze) -> list[Cell]:
    return [cell for cell in maze.cells() if maze.is_passable(cell) and maze.degree(cell) == 1]


def braid(maze: Maze, share: float, rng: random.Random | None = None) -> int:
    if not 0 <= share <= 1:
        raise MazeError(f"braid share must be between 0 and 1, got {share}")
    rng = rng or random.Random()
    candidates = dead_ends(maze)
    rng.shuffle(candidates)
    target = round(share * len(candidates))
    opened = 0
    for cell in candidates:
        if opened >= target:
            break
        if maze.degree(cell) != 1:
            continue
        options = [
            (direction, neighbour)
            for direction, neighbour in maze.adjacent(cell)
            if not maze.is_open(cell, direction) and maze.is_passable(neighbour)
        ]
        if not options:
            continue
        preferred = [option for option in options if maze.degree(option[1]) == 1] or options
        direction, _ = rng.choice(preferred)
        maze.carve(cell, direction)
        opened += 1
    return opened


def distances(maze: Maze, origin: Cell) -> dict[Cell, int]:
    found = {origin: 0}
    queue = deque([origin])
    while queue:
        cell = queue.popleft()
        for target in maze.exits(cell):
            if target not in found:
                found[target] = found[cell] + 1
                queue.append(target)
    return found


def farthest(maze: Maze, origin: Cell) -> tuple[Cell, int]:
    found = distances(maze, origin)
    best = max(found.items(), key=lambda item: (item[1], -maze.index(item[0])))
    return best


def longest_path_ends(maze: Maze) -> tuple[Cell, Cell, int]:
    passable = [cell for cell in maze.cells() if maze.is_passable(cell)]
    if not passable:
        raise MazeError("the maze has no open cells")
    first, _ = farthest(maze, passable[0])
    second, length = farthest(maze, first)
    if maze.index(second) < maze.index(first):
        first, second = second, first
    return first, second, length


def place_ends(maze: Maze, mode: str = "far") -> tuple[Cell, Cell]:
    if mode not in ENDS_HELP:
        raise MazeError(f"unknown ends mode {mode!r}; choose from {', '.join(ENDS_HELP)}")
    if maze.size < 2:
        raise MazeError("a maze needs at least two cells to hold a start and a goal")
    maze.clear_role(Role.START)
    maze.clear_role(Role.GOAL)
    if mode == "corners":
        start, goal = (0, 0), (maze.height - 1, maze.width - 1)
        for cell in (start, goal):
            if not maze.is_passable(cell):
                raise MazeError(f"corner {cell} is blocked")
    else:
        start, goal, length = longest_path_ends(maze)
        if length == 0:
            raise MazeError("no two cells are connected, so there is nowhere to put a start and a goal")
    maze.set_role(start, Role.START)
    maze.set_role(goal, Role.GOAL)
    return start, goal


def scatter(maze: Maze, role: Role, count: int, rng: random.Random | None = None) -> list[Cell]:
    if count < 0:
        raise MazeError(f"cannot place a negative number of {role.label}s")
    if count == 0:
        return []
    free = maze.find(Role.FLOOR)
    if count > len(free):
        raise MazeError(f"cannot place {count} {role.label}s: only {len(free)} free cells left")
    chosen = sorted((rng or random.Random()).sample(free, count))
    for cell in chosen:
        maze.set_role(cell, role)
    return chosen


@dataclass
class Blueprint:
    width: int
    height: int
    algorithm: str = "backtracker"
    seed: int | None = None
    braid: float = 0.0
    ends: str = "far"
    traps: int = 0
    gems: int = 0

    def describe(self) -> str:
        parts = [f"{self.algorithm} {self.width}x{self.height}", f"seed {self.seed}"]
        if self.braid:
            parts.append(f"braid {self.braid:g}")
        if self.ends != "far":
            parts.append(f"ends {self.ends}")
        if self.traps:
            parts.append(f"traps {self.traps}")
        if self.gems:
            parts.append(f"gems {self.gems}")
        return ", ".join(parts)


def build(blueprint: Blueprint) -> Maze:
    if blueprint.seed is None:
        blueprint.seed = random.SystemRandom().randint(1, MAX_SEED)
    rng = random.Random(blueprint.seed)
    maze = carve(blueprint.width, blueprint.height, blueprint.algorithm, rng)
    if blueprint.braid:
        braid(maze, blueprint.braid, rng)
    place_ends(maze, blueprint.ends)
    scatter(maze, Role.TRAP, blueprint.traps, rng)
    scatter(maze, Role.GEM, blueprint.gems, rng)
    return maze
