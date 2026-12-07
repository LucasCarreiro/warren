from __future__ import annotations

import heapq
import itertools
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field

from warren.graph import build_graph
from warren.grid import DIRECTIONS, Cell, Maze, MazeError, Role, endpoints, manhattan

ALGORITHM_HELP = {
    "astar": "A* with a Manhattan-distance estimate: cheapest route, few cells examined",
    "dijkstra": "uniform-cost search: cheapest route, grows evenly in every direction",
    "bfs": "breadth-first search: fewest steps, ignores trap penalties",
    "dfs": "depth-first search: dives down one corridor at a time, route is not the best",
    "greedy": "best-first by distance to the goal only: fast but not always the best",
    "wall": "keeps one hand on the wall: no memory needed, gets lost in loops",
    "deadend": "fills every dead end until only useful corridors remain, then picks the cheapest",
    "junction": "cheapest route on the junction graph, where corridors become single edges",
}
OPTIMAL = frozenset({"astar", "dijkstra", "deadend", "junction"})
HANDS = ("right", "left")
MAX_TOUR_GEMS = 12


class NoRoute(MazeError):
    pass


@dataclass(frozen=True)
class Costs:
    trap_penalty: int = 5
    avoid_traps: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.trap_penalty, int) or isinstance(self.trap_penalty, bool) or self.trap_penalty < 0:
            raise MazeError(f"trap penalty must be a whole number of at least 0, got {self.trap_penalty!r}")

    def enter(self, role: Role) -> int | None:
        if role is Role.BLOCK:
            return None
        if role is Role.TRAP:
            return None if self.avoid_traps else 1 + self.trap_penalty
        return 1


@dataclass
class Search:
    algorithm: str
    path: list[Cell] | None
    cost: int | None
    explored: list[Cell] = field(default_factory=list)
    walked: int | None = None

    @property
    def found(self) -> bool:
        return self.path is not None

    @property
    def steps(self) -> int | None:
        return None if self.path is None else len(self.path) - 1


def moves(maze: Maze, cell: Cell, costs: Costs) -> list[tuple[Cell, int]]:
    found = []
    for target in maze.exits(cell):
        price = costs.enter(maze.role(target))
        if price is not None:
            found.append((target, price))
    return found


def route_cost(maze: Maze, path: list[Cell], costs: Costs) -> int | None:
    total = 0
    for previous, cell in zip(path, path[1:]):
        if cell not in maze.exits(previous):
            return None
        price = costs.enter(maze.role(cell))
        if price is None:
            return None
        total += price
    return total


def _estimate(goals: list[Cell]) -> Callable[[Cell], int]:
    def guess(cell: Cell) -> int:
        return min(manhattan(cell, goal) for goal in goals)

    return guess


def _unwind(parents: dict[Cell, Cell | None], end: Cell) -> list[Cell]:
    path = [end]
    while parents[path[-1]] is not None:
        path.append(parents[path[-1]])
    path.reverse()
    return path


def _result(name: str, maze: Maze, costs: Costs, parents: dict, end: Cell | None, explored: list[Cell]) -> Search:
    if end is None:
        return Search(name, None, None, explored)
    path = _unwind(parents, end)
    return Search(name, path, route_cost(maze, path, costs), explored, len(path) - 1)


def _bfs(maze: Maze, costs: Costs, start: Cell, goals: list[Cell]) -> Search:
    targets = set(goals)
    parents: dict[Cell, Cell | None] = {start: None}
    queue = deque([start])
    explored = []
    while queue:
        cell = queue.popleft()
        explored.append(cell)
        if cell in targets:
            return _result("bfs", maze, costs, parents, cell, explored)
        for target, _ in moves(maze, cell, costs):
            if target not in parents:
                parents[target] = cell
                queue.append(target)
    return _result("bfs", maze, costs, parents, None, explored)


def _dfs(maze: Maze, costs: Costs, start: Cell, goals: list[Cell]) -> Search:
    targets = set(goals)
    parents: dict[Cell, Cell | None] = {}
    stack: list[tuple[Cell, Cell | None]] = [(start, None)]
    explored = []
    while stack:
        cell, parent = stack.pop()
        if cell in parents:
            continue
        parents[cell] = parent
        explored.append(cell)
        if cell in targets:
            return _result("dfs", maze, costs, parents, cell, explored)
        for target, _ in reversed(moves(maze, cell, costs)):
            if target not in parents:
                stack.append((target, cell))
    return _result("dfs", maze, costs, parents, None, explored)


def _best_first(
    name: str,
    maze: Maze,
    costs: Costs,
    start: Cell,
    goals: list[Cell],
    rank: Callable[[int, int], tuple[int, int]],
    allowed: Callable[[Cell], bool] | None = None,
) -> Search:
    targets = set(goals)
    guess = _estimate(goals)
    tiebreak = itertools.count()
    spent = {start: 0}
    parents: dict[Cell, Cell | None] = {}
    heap = [(*rank(0, guess(start)), next(tiebreak), start, None, 0)]
    explored = []
    while heap:
        *_, cell, parent, cost = heapq.heappop(heap)
        if cell in parents:
            continue
        parents[cell] = parent
        explored.append(cell)
        if cell in targets:
            return _result(name, maze, costs, parents, cell, explored)
        for target, price in moves(maze, cell, costs):
            if target in parents or (allowed is not None and not allowed(target)):
                continue
            total = cost + price
            if total < spent.get(target, total + 1):
                spent[target] = total
                heapq.heappush(heap, (*rank(total, guess(target)), next(tiebreak), target, cell, total))
    return _result(name, maze, costs, parents, None, explored)


def _dijkstra(maze: Maze, costs: Costs, start: Cell, goals: list[Cell]) -> Search:
    return _best_first("dijkstra", maze, costs, start, goals, lambda spent, guess: (spent, 0))


def _astar(maze: Maze, costs: Costs, start: Cell, goals: list[Cell]) -> Search:
    return _best_first("astar", maze, costs, start, goals, lambda spent, guess: (spent + guess, guess))


def _greedy(maze: Maze, costs: Costs, start: Cell, goals: list[Cell]) -> Search:
    targets = set(goals)
    guess = _estimate(goals)
    tiebreak = itertools.count()
    parents: dict[Cell, Cell | None] = {}
    heap = [(guess(start), next(tiebreak), start, None)]
    explored = []
    while heap:
        _, _, cell, parent = heapq.heappop(heap)
        if cell in parents:
            continue
        parents[cell] = parent
        explored.append(cell)
        if cell in targets:
            return _result("greedy", maze, costs, parents, cell, explored)
        for target, _ in moves(maze, cell, costs):
            if target not in parents:
                heapq.heappush(heap, (guess(target), next(tiebreak), target, cell))
    return _result("greedy", maze, costs, parents, None, explored)


def erase_loops(walk: list[Cell]) -> list[Cell]:
    path: list[Cell] = []
    where: dict[Cell, int] = {}
    for cell in walk:
        if cell in where:
            cut = where[cell]
            for dropped in path[cut + 1 :]:
                del where[dropped]
            del path[cut + 1 :]
        else:
            where[cell] = len(path)
            path.append(cell)
    return path


def wall_follower(maze: Maze, costs: Costs | None = None, hand: str = "right") -> Search:
    if hand not in HANDS:
        raise MazeError(f"hand must be one of {', '.join(HANDS)}, got {hand!r}")
    costs = costs or Costs()
    start, goals = endpoints(maze)
    targets = set(goals)
    turns = (1, 0, 3, 2) if hand == "right" else (3, 0, 1, 2)
    heading = 0
    cell = start
    walk = [start]
    seen: set[tuple[Cell, int]] = set()
    lost = False
    while cell not in targets:
        state = (cell, heading)
        if state in seen:
            lost = True
            break
        seen.add(state)
        for turn in turns:
            option = (heading + turn) % 4
            direction = DIRECTIONS[option]
            if maze.is_open(cell, direction):
                target = maze.step(cell, direction)
                if costs.enter(maze.role(target)) is not None:
                    heading = option
                    cell = target
                    walk.append(cell)
                    break
        else:
            lost = True
            break
    explored = list(dict.fromkeys(walk))
    if lost:
        return Search("wall", None, None, explored, len(walk) - 1)
    path = erase_loops(walk)
    return Search("wall", path, route_cost(maze, path, costs), explored, len(walk) - 1)


def _wall(maze: Maze, costs: Costs, start: Cell, goals: list[Cell]) -> Search:
    return wall_follower(maze, costs, "right")


def _deadend(maze: Maze, costs: Costs, start: Cell, goals: list[Cell]) -> Search:
    keep = {start, *goals}
    usable = {cell for cell in maze.cells() if cell == start or costs.enter(maze.role(cell)) is not None}
    degree = {cell: sum(1 for target, _ in moves(maze, cell, costs) if target in usable) for cell in usable}
    queue = deque(cell for cell in maze.cells() if cell in usable and degree[cell] <= 1 and cell not in keep)
    filled: set[Cell] = set()
    order = []
    while queue:
        cell = queue.popleft()
        if cell in filled:
            continue
        filled.add(cell)
        order.append(cell)
        for target, _ in moves(maze, cell, costs):
            if target in filled or target not in usable:
                continue
            degree[target] -= 1
            if degree[target] <= 1 and target not in keep:
                queue.append(target)
    rest = _best_first(
        "deadend",
        maze,
        costs,
        start,
        goals,
        lambda spent, guess: (spent, 0),
        allowed=lambda cell: cell not in filled,
    )
    rest.explored = order + rest.explored
    return rest


def _junction(maze: Maze, costs: Costs, start: Cell, goals: list[Cell]) -> Search:
    graph = build_graph(maze)
    targets = set(goals)
    tiebreak = itertools.count()
    spent = {start: 0}
    arrived: dict[Cell, tuple[Cell, ...] | None] = {}
    heap: list = [(0, next(tiebreak), start, None)]
    explored = []
    while heap:
        cost, _, node, stretch = heapq.heappop(heap)
        if node in arrived:
            continue
        arrived[node] = stretch
        explored.append(node)
        if node in targets:
            path = [node]
            while arrived[path[-1]] is not None:
                path.extend(reversed(arrived[path[-1]][:-1]))
            path.reverse()
            return Search("junction", path, route_cost(maze, path, costs), explored, len(path) - 1)
        for corridor in graph.links[node]:
            cells = corridor.walk(node)
            if cells[-1] == node or cells[-1] in arrived:
                continue
            prices = [costs.enter(maze.role(cell)) for cell in cells[1:]]
            if None in prices:
                continue
            total = cost + sum(prices)
            if total < spent.get(cells[-1], total + 1):
                spent[cells[-1]] = total
                heapq.heappush(heap, (total, next(tiebreak), cells[-1], cells))
    return Search("junction", None, None, explored)


ALGORITHMS: dict[str, Callable[[Maze, Costs, Cell, list[Cell]], Search]] = {
    "astar": _astar,
    "dijkstra": _dijkstra,
    "bfs": _bfs,
    "dfs": _dfs,
    "greedy": _greedy,
    "wall": _wall,
    "deadend": _deadend,
    "junction": _junction,
}


def solve(maze: Maze, algorithm: str = "astar", costs: Costs | None = None) -> Search:
    if algorithm not in ALGORITHMS:
        raise MazeError(f"unknown algorithm {algorithm!r}; choose from {', '.join(ALGORITHMS)}")
    start, goals = endpoints(maze)
    return ALGORITHMS[algorithm](maze, costs or Costs(), start, goals)


@dataclass
class Routes:
    start: Cell
    cost: int | None
    count: int
    goals: list[Cell]
    predecessors: dict[Cell, list[Cell]]

    def paths(self, limit: int = 10) -> list[list[Cell]]:
        found: list[list[Cell]] = []
        for goal in self.goals:
            trail = [goal]
            stack = [iter(self.predecessors[goal])]
            while stack and len(found) < limit:
                step = next(stack[-1], None)
                if step is None:
                    stack.pop()
                    trail.pop()
                    continue
                trail.append(step)
                if step == self.start:
                    found.append(list(reversed(trail)))
                    trail.pop()
                    continue
                stack.append(iter(self.predecessors[step]))
        return found


def best_routes(maze: Maze, costs: Costs | None = None) -> Routes:
    costs = costs or Costs()
    start, goals = endpoints(maze)
    targets = set(goals)
    spent = {start: 0}
    tally = {start: 1}
    predecessors: dict[Cell, list[Cell]] = {start: []}
    settled: set[Cell] = set()
    heap = [(0, start)]
    best = None
    while heap:
        cost, cell = heapq.heappop(heap)
        if cell in settled:
            continue
        if best is not None and cost > best:
            break
        settled.add(cell)
        if cell in targets:
            best = cost if best is None else best
            continue
        for target, price in moves(maze, cell, costs):
            if target in settled:
                continue
            total = cost + price
            known = spent.get(target)
            if known is None or total < known:
                spent[target] = total
                tally[target] = tally[cell]
                predecessors[target] = [cell]
                heapq.heappush(heap, (total, target))
            elif total == known:
                tally[target] += tally[cell]
                predecessors[target].append(cell)
    winners = [goal for goal in goals if goal in settled and spent[goal] == best]
    return Routes(start, best, sum(tally[goal] for goal in winners), winners, predecessors)


@dataclass
class Tour:
    path: list[Cell]
    cost: int
    pickups: list[Cell]
    goal: Cell

    @property
    def steps(self) -> int:
        return len(self.path) - 1


def _sweep(maze: Maze, costs: Costs, origin: Cell) -> tuple[dict[Cell, int], dict[Cell, Cell | None]]:
    spent = {origin: 0}
    parents: dict[Cell, Cell | None] = {origin: None}
    settled: set[Cell] = set()
    heap = [(0, origin)]
    while heap:
        cost, cell = heapq.heappop(heap)
        if cell in settled:
            continue
        settled.add(cell)
        for target, price in moves(maze, cell, costs):
            total = cost + price
            if target not in settled and total < spent.get(target, total + 1):
                spent[target] = total
                parents[target] = cell
                heapq.heappush(heap, (total, target))
    return spent, parents


def collect(maze: Maze, costs: Costs | None = None) -> Tour:
    costs = costs or Costs()
    start, goals = endpoints(maze)
    gems = maze.find(Role.GEM)
    if len(gems) > MAX_TOUR_GEMS:
        raise MazeError(f"collecting works with up to {MAX_TOUR_GEMS} gems, this maze has {len(gems)}")
    sweeps = {origin: _sweep(maze, costs, origin) for origin in [start, *gems]}
    from_start = sweeps[start][0]
    missing = [gem for gem in gems if gem not in from_start]
    if missing:
        listed = ", ".join(str(gem) for gem in missing)
        raise NoRoute(f"cannot reach every gem from the start: {listed} cannot be reached")
    if not any(goal in from_start for goal in goals):
        raise NoRoute("no goal can be reached from the start")
    size = len(gems)
    full = (1 << size) - 1
    infinity = float("inf")

    def to_goal(origin: Cell) -> tuple[float, Cell | None]:
        reach = sweeps[origin][0]
        options = [(reach[goal], index, goal) for index, goal in enumerate(goals) if goal in reach]
        if not options:
            return infinity, None
        cost, _, goal = min(options)
        return cost, goal

    if size == 0:
        stops: list[Cell] = []
    else:
        table = [[infinity] * size for _ in range(1 << size)]
        came = [[-1] * size for _ in range(1 << size)]
        for index, gem in enumerate(gems):
            table[1 << index][index] = from_start[gem]
        for mask in range(1, 1 << size):
            for last in range(size):
                here = table[mask][last]
                if here == infinity or not mask >> last & 1:
                    continue
                reach = sweeps[gems[last]][0]
                for following in range(size):
                    if mask >> following & 1:
                        continue
                    hop = reach.get(gems[following])
                    if hop is None:
                        continue
                    grown = mask | 1 << following
                    if here + hop < table[grown][following]:
                        table[grown][following] = here + hop
                        came[grown][following] = last
        options = []
        for last in range(size):
            finish, _ = to_goal(gems[last])
            options.append((table[full][last] + finish, last))
        total, last = min(options)
        if total == infinity:
            raise NoRoute("no goal can be reached after collecting every gem")
        stops = []
        mask = full
        while last != -1:
            stops.append(gems[last])
            previous = came[mask][last]
            mask &= ~(1 << last)
            last = previous
        stops.reverse()
    _, goal = to_goal(stops[-1] if stops else start)
    path = [start]
    origin = start
    for stop in [*stops, goal]:
        segment = _unwind(sweeps[origin][1], stop)
        path.extend(segment[1:])
        origin = stop
    pickups = [cell for cell in dict.fromkeys(path) if maze.role(cell) is Role.GEM]
    return Tour(path, route_cost(maze, path, costs), pickups, goal)
