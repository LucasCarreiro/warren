from __future__ import annotations

from dataclasses import asdict, dataclass, field

from warren.generate import farthest
from warren.graph import build_graph
from warren.grid import Cell, Maze, MazeError, Role, components, direction_between, endpoints, reachable
from warren.solve import Costs, best_routes


@dataclass
class Report:
    width: int
    height: int
    cells: int
    blocked: int
    open_cells: int
    passages: int
    regions: int
    dead_ends: int
    corridors: int
    junctions: int
    crossroads: int
    loops: int
    perfect: bool
    graph_nodes: int
    graph_corridors: int
    start: Cell | None
    goals: list[Cell]
    traps: int
    gems: int
    unreachable: int | None = None
    route_steps: int | None = None
    route_cost: int | None = None
    route_count: int = 0
    decisions: int | None = None
    turns: int | None = None
    coverage: float | None = None
    longest: int = 0
    longest_exact: bool = True
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        data = asdict(self)
        data["start"] = list(self.start) if self.start else None
        data["goals"] = [list(goal) for goal in self.goals]
        return data


def count_turns(path: list[Cell]) -> int:
    headings = [direction_between(a, b) for a, b in zip(path, path[1:])]
    return sum(1 for a, b in zip(headings, headings[1:]) if a != b)


def count_decisions(maze: Maze, path: list[Cell]) -> int:
    total = 0
    for index, cell in enumerate(path[:-1]):
        choices = maze.degree(cell) - (0 if index == 0 else 1)
        if choices >= 2:
            total += 1
    return total


def longest_route(maze: Maze, region: list[Cell]) -> int:
    if not region:
        return 0
    far, _ = farthest(maze, region[0])
    _, length = farthest(maze, far)
    return length


def analyze(maze: Maze, costs: Costs | None = None) -> Report:
    costs = costs or Costs()
    passable = [cell for cell in maze.cells() if maze.is_passable(cell)]
    degrees = [maze.degree(cell) for cell in passable]
    groups = components(maze)
    passages = maze.passage_count()
    loops = passages - len(passable) + len(groups)
    graph = build_graph(maze)
    report = Report(
        width=maze.width,
        height=maze.height,
        cells=maze.size,
        blocked=maze.size - len(passable),
        open_cells=len(passable),
        passages=passages,
        regions=len(groups),
        dead_ends=degrees.count(1),
        corridors=degrees.count(2),
        junctions=degrees.count(3),
        crossroads=degrees.count(4),
        loops=loops,
        perfect=loops == 0 and len(groups) == 1,
        graph_nodes=len(graph.nodes),
        graph_corridors=len(graph.corridors),
        start=maze.start,
        goals=maze.goals,
        traps=maze.count(Role.TRAP),
        gems=maze.count(Role.GEM),
    )
    main = max(groups, key=len) if groups else []
    try:
        start, goals = endpoints(maze)
    except MazeError as error:
        report.errors.append(str(error))
        start = None
    if start is not None:
        region = reachable(maze, start)
        main = [cell for cell in passable if cell in region]
        report.unreachable = len(passable) - len(region)
        if report.unreachable:
            others = len(groups) - 1
            cells = f"{report.unreachable} open cell{'s' if report.unreachable != 1 else ''}"
            regions = f"{others} separate region{'s' if others != 1 else ''}"
            report.warnings.append(f"{cells} cannot be reached from the start ({regions})")
        lost_goals = [goal for goal in goals if goal not in region]
        if lost_goals and len(lost_goals) < len(goals):
            listed = ", ".join(str(goal) for goal in lost_goals)
            report.warnings.append(f"goal{'s' if len(lost_goals) != 1 else ''} {listed} cannot be reached")
        lost_gems = [gem for gem in maze.find(Role.GEM) if gem not in region]
        if lost_gems:
            listed = ", ".join(str(gem) for gem in lost_gems)
            report.errors.append(f"gem{'s' if len(lost_gems) != 1 else ''} {listed} cannot be reached from the start")
        routes = best_routes(maze, costs)
        if routes.cost is None:
            report.errors.append("no route leads from the start to a goal")
        else:
            path = routes.paths(1)[0]
            report.route_steps = len(path) - 1
            report.route_cost = routes.cost
            report.route_count = routes.count
            report.decisions = count_decisions(maze, path)
            report.turns = count_turns(path)
            report.coverage = len(path) / len(region)
    report.longest = longest_route(maze, main)
    report.longest_exact = loops == 0
    return report
