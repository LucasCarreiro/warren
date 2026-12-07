from __future__ import annotations

import argparse
import os
import re
import sys
import tempfile
import webbrowser
from collections.abc import Sequence
from pathlib import Path
from typing import TextIO

from warren import __version__
from warren.analysis import Report, analyze
from warren.formats import FORMATS, format_for_path, load, load_sample, pretty_json, render, sample_names, save
from warren.generate import ALGORITHM_HELP as CARVE_HELP
from warren.generate import ENDS_HELP, MAX_SEED, Blueprint, build
from warren.graph import KIND_PLURALS, build_graph, to_dot
from warren.graph import to_json as graph_json
from warren.grid import MAX_SIDE, Cell, Maze, MazeError, Role
from warren.render_svg import THEMES, render_svg, wrap_html
from warren.render_text import render as draw
from warren.solve import ALGORITHM_HELP as SOLVE_HELP
from warren.solve import MAX_TOUR_GEMS, Costs, NoRoute, Search, Tour, best_routes, collect, solve

SIZE_PATTERN = re.compile(r"^\s*(\d+)\s*(?:[xX×*]\s*(\d+))?\s*$")
MAZE_HELP = "maze file (text, .wrn binary or .json), '-' for standard input, or @name for a built-in maze"


def plural(count: int, word: str, many: str | None = None) -> str:
    return f"{count} {word if count == 1 else (many or word + 's')}"


def _size(text: str) -> tuple[int, int]:
    match = SIZE_PATTERN.match(text)
    if not match:
        raise argparse.ArgumentTypeError(f"{text!r} is not a size; write it as WIDTHxHEIGHT, like 20x10")
    width = int(match.group(1))
    height = int(match.group(2) or match.group(1))
    for value in (width, height):
        if not 1 <= value <= MAX_SIDE:
            raise argparse.ArgumentTypeError(f"each side must be between 1 and {MAX_SIDE}, got {value}")
    return width, height


def _count(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not a whole number") from None
    if value < 0:
        raise argparse.ArgumentTypeError(f"must not be negative, got {value}")
    return value


def _positive(text: str) -> int:
    value = _count(text)
    if value < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return value


def _seed(text: str) -> int:
    value = _count(text)
    if value > MAX_SEED:
        raise argparse.ArgumentTypeError(f"must be at most {MAX_SEED}")
    return value


def _share(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not a number") from None
    if not 0 <= value <= 1:
        raise argparse.ArgumentTypeError(f"must be between 0 and 1, got {text}")
    return value


def _width(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not a number") from None
    if value <= 0:
        raise argparse.ArgumentTypeError("must be above 0")
    return value


def _emit_json(data: object, out: TextIO) -> None:
    out.write(pretty_json(data))


def _listing(options: dict[str, str]) -> str:
    return "; ".join(f"{name}: {meaning}" for name, meaning in options.items())


def _use_color(choice: str, stream: TextIO) -> bool:
    if choice == "always":
        return True
    if choice == "never":
        return False
    if os.environ.get("NO_COLOR") or os.environ.get("TERM") == "dumb":
        return False
    return hasattr(stream, "isatty") and stream.isatty()


def _add_drawing(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--ascii", action="store_true", help="draw with plain ASCII characters only")
    parser.add_argument(
        "--color",
        choices=("auto", "always", "never"),
        default="auto",
        help="colour the drawing: auto (default) colours only a terminal and honours NO_COLOR",
    )


def _add_costs(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--trap-penalty",
        type=_count,
        default=5,
        metavar="N",
        help="extra cost of stepping onto a trap, on top of the 1 every step costs (default 5)",
    )
    parser.add_argument("--avoid-traps", action="store_true", help="treat traps as walls")


def _costs(args: argparse.Namespace) -> Costs:
    return Costs(trap_penalty=args.trap_penalty, avoid_traps=args.avoid_traps)


def _add_search(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "-a",
        "--algorithm",
        choices=list(SOLVE_HELP),
        default=None,
        help=f"search to run (default astar). {_listing(SOLVE_HELP)}",
    )
    parser.add_argument(
        "--collect",
        action="store_true",
        help=f"pick up every gem ($) on the way, in the cheapest order (up to {MAX_TOUR_GEMS} gems)",
    )
    _add_costs(parser)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="warren",
        description="Generate, draw, analyse and solve grid mazes from the command line.",
    )
    parser.add_argument("--version", action="version", version=f"warren {__version__}")
    commands = parser.add_subparsers(dest="command", metavar="COMMAND")
    commands.required = True

    make = commands.add_parser("generate", aliases=["new"], help="carve a new maze")
    make.add_argument(
        "-s", "--size", type=_size, default=(16, 8), metavar="WxH", help="width and height in cells (default 16x8)"
    )
    make.add_argument(
        "-a",
        "--algorithm",
        choices=list(CARVE_HELP),
        default="backtracker",
        help=f"how to carve the passages (default backtracker). {_listing(CARVE_HELP)}",
    )
    make.add_argument("--seed", type=_seed, help=f"seed from 0 to {MAX_SEED} for a repeatable maze (default: random)")
    make.add_argument(
        "--braid",
        type=_share,
        default=0.0,
        metavar="SHARE",
        help="share of dead ends to open up into loops, from 0 (a perfect maze) to 1 (no dead ends)",
    )
    make.add_argument(
        "--ends", choices=list(ENDS_HELP), default="far", help=f"where to put start and goal. {_listing(ENDS_HELP)}"
    )
    make.add_argument("--traps", type=_count, default=0, metavar="N", help="number of traps (!) to scatter")
    make.add_argument("--gems", type=_count, default=0, metavar="N", help="number of gems ($) to scatter")
    make.add_argument("-o", "--output", help="save to this file; the extension picks the format (.txt, .wrn, .json)")
    make.add_argument("-f", "--format", choices=FORMATS, help="file format, overriding the extension")
    make.set_defaults(handler=cmd_generate)

    show = commands.add_parser("show", help="draw a maze in the terminal")
    show.add_argument("maze", help=MAZE_HELP)
    show.add_argument("--nodes", action="store_true", help="mark the junction-graph nodes")
    _add_drawing(show)
    show.set_defaults(handler=cmd_show)

    run = commands.add_parser("solve", help="find a route from the start to a goal")
    run.add_argument("maze", help=MAZE_HELP)
    _add_search(run)
    run.add_argument(
        "--all",
        type=_positive,
        nargs="?",
        const=10,
        default=None,
        metavar="LIMIT",
        help="list every cheapest route instead, up to LIMIT of them (default 10)",
    )
    run.add_argument("--explored", action="store_true", help="shade the cells the search examined")
    run.add_argument("--no-draw", action="store_true", help="print the summary without the drawing")
    run.add_argument("--json", action="store_true", help="print the result as JSON")
    _add_drawing(run)
    run.set_defaults(handler=cmd_solve)

    race = commands.add_parser("compare", help="run every search on the same maze and compare them")
    race.add_argument("maze", help=MAZE_HELP)
    _add_costs(race)
    race.add_argument("--json", action="store_true", help="print the table as JSON")
    race.set_defaults(handler=cmd_compare)

    stats = commands.add_parser("stats", help="measure a maze: dead ends, loops, route length and more")
    stats.add_argument("maze", help=MAZE_HELP)
    _add_costs(stats)
    stats.add_argument("--json", action="store_true", help="print the numbers as JSON")
    stats.set_defaults(handler=cmd_stats)

    check = commands.add_parser("check", help="validate maze files; exit status 1 when one has a problem")
    check.add_argument("mazes", nargs="+", metavar="maze", help=MAZE_HELP)
    check.add_argument("--strict", action="store_true", help="treat warnings as problems too")
    check.set_defaults(handler=cmd_check)

    paint = commands.add_parser("render", help="draw a maze as SVG or as an HTML page")
    paint.add_argument("maze", help=MAZE_HELP)
    paint.add_argument("-o", "--output", help="write to this .svg or .html file (default: SVG on standard output)")
    paint.add_argument("--solve", action="store_true", help="draw the route as well")
    _add_search(paint)
    paint.add_argument("--explored", action="store_true", help="shade the cells the search examined (implies --solve)")
    paint.add_argument("--nodes", action="store_true", help="mark the junction-graph nodes")
    paint.add_argument("--cell", type=_positive, default=24, metavar="PX", help="cell size in pixels (default 24)")
    paint.add_argument(
        "--wall", type=_width, metavar="PX", help="wall thickness in pixels (default: a twelfth of the cell)"
    )
    paint.add_argument("--theme", choices=list(THEMES), default="light", help="colour theme (default light)")
    paint.add_argument("--title", help="title stored in the picture (default: the maze name)")
    paint.add_argument("--open", action="store_true", help="open the picture in the web browser")
    paint.set_defaults(handler=cmd_render)

    convert = commands.add_parser("convert", help="save a maze in another format")
    convert.add_argument("source", help=MAZE_HELP)
    convert.add_argument("target", help="file to write; the extension picks the format (.txt, .wrn, .json)")
    convert.add_argument("-f", "--format", choices=FORMATS, help="file format, overriding the extension")
    convert.set_defaults(handler=cmd_convert)

    graph = commands.add_parser("graph", help="turn the maze into a graph of junctions joined by corridors")
    graph.add_argument("maze", help=MAZE_HELP)
    graph.add_argument(
        "-f",
        "--format",
        choices=("text", "dot", "json"),
        default="text",
        help="text (default) draws the nodes on the maze; dot is for Graphviz; json lists nodes and corridors",
    )
    _add_drawing(graph)
    graph.set_defaults(handler=cmd_graph)

    gallery = commands.add_parser("samples", help="list the built-in mazes")
    gallery.set_defaults(handler=cmd_samples)
    return parser


def _maze_name(source: str) -> str:
    if source == "-":
        return "maze"
    if source.startswith("@"):
        return source[1:]
    return Path(source).stem or "maze"


def _cells(path: list[Cell]) -> list[list[int]]:
    return [list(cell) for cell in path]


def _on_route(maze: Maze, path: list[Cell], role: Role) -> int:
    return sum(1 for cell in path[1:] if maze.role(cell) is role)


def _passing(maze: Maze, path: list[Cell]) -> str:
    notes = []
    traps = _on_route(maze, path, Role.TRAP)
    gems = len({cell for cell in path if maze.role(cell) is Role.GEM})
    if traps:
        notes.append(f"{plural(traps, 'trap')} on the way")
    if gems:
        notes.append(f"{plural(gems, 'gem')} picked up")
    return f" ({', '.join(notes)})" if notes else ""


def _open_cells(maze: Maze) -> int:
    return sum(1 for cell in maze.cells() if maze.is_passable(cell))


def cmd_generate(args: argparse.Namespace, out: TextIO) -> int:
    width, height = args.size
    blueprint = Blueprint(
        width,
        height,
        algorithm=args.algorithm,
        seed=args.seed,
        braid=args.braid,
        ends=args.ends,
        traps=args.traps,
        gems=args.gems,
    )
    maze = build(blueprint)
    header = [f"warren {blueprint.describe()}"]
    if args.output:
        fmt = save(maze, args.output, args.format, header)
        print(
            f"saved {width}x{height} {args.algorithm} maze (seed {blueprint.seed}) to {args.output} as {fmt}", file=out
        )
        return 0
    data = render(maze, args.format or "text", header)
    if (args.format or "text") == "binary":
        target = getattr(out, "buffer", None)
        if target is None:
            raise MazeError("binary output needs a file: use -o maze.wrn")
        target.write(data)
        target.flush()
    else:
        out.write(data.decode("utf-8"))
    return 0


def _summary(maze: Maze, source: str) -> str:
    parts = [f"{_maze_name(source)}: {maze.width}x{maze.height}"]
    blocked = maze.count(Role.BLOCK)
    if blocked:
        parts.append(f"{plural(blocked, 'blocked cell')}")
    for role, word in ((Role.GOAL, "goal"), (Role.TRAP, "trap"), (Role.GEM, "gem")):
        amount = maze.count(role)
        if amount:
            parts.append(plural(amount, word))
    return ", ".join(parts)


def cmd_show(args: argparse.Namespace, out: TextIO) -> int:
    maze = load(args.maze)
    nodes = list(build_graph(maze).nodes) if args.nodes else None
    print(draw(maze, nodes=nodes, ascii=args.ascii, color=_use_color(args.color, out)), file=out)
    print(_summary(maze, args.maze), file=out)
    return 0


def _search(maze: Maze, args: argparse.Namespace) -> Search | Tour:
    if args.collect:
        if args.algorithm:
            raise MazeError("--collect plans its own route; leave out --algorithm")
        return collect(maze, _costs(args))
    return solve(maze, args.algorithm or "astar", _costs(args))


def _search_line(maze: Maze, result: Search) -> str:
    if not result.found:
        return f"{result.algorithm}: no route found ({len(result.explored)} of {_open_cells(maze)} cells examined)"
    line = (
        f"{result.algorithm}: {plural(result.steps, 'step')}, cost {result.cost}{_passing(maze, result.path)}, "
        f"{len(result.explored)} of {_open_cells(maze)} cells examined"
    )
    if result.algorithm == "wall":
        line += f", {plural(result.walked, 'step')} walked"
    return line


def _tour_line(maze: Maze, tour: Tour) -> str:
    order = " -> ".join(f"{cell[0]},{cell[1]}" for cell in tour.pickups) or "no gems"
    return (
        f"collect: {plural(tour.steps, 'step')}, cost {tour.cost}{_passing(maze, tour.path)}, "
        f"ends at goal {tour.goal[0]},{tour.goal[1]}\npickup order: {order}"
    )


def _best_line(cost: int | None, count: int) -> str:
    if cost is None:
        return "no route leads from the start to a goal"
    if count == 1:
        return f"cheapest possible: cost {cost}, and only one route costs that little"
    return f"cheapest possible: cost {cost}, {count} routes tie for it"


def cmd_solve(args: argparse.Namespace, out: TextIO) -> int:
    maze = load(args.maze)
    color = _use_color(args.color, out)
    if args.all is not None:
        if args.collect or args.algorithm:
            raise MazeError("--all lists the cheapest routes; leave out --collect and --algorithm")
        routes = best_routes(maze, _costs(args))
        paths = routes.paths(args.all)
        if args.json:
            _emit_json({"cost": routes.cost, "count": routes.count, "routes": [_cells(path) for path in paths]}, out)
            return 0 if paths else 1
        for number, path in enumerate(paths, start=1):
            print(f"route {number} of {routes.count}: {plural(len(path) - 1, 'step')}, cost {routes.cost}", file=out)
            if not args.no_draw:
                print(draw(maze, path=path, ascii=args.ascii, color=color), file=out)
        if routes.count > len(paths):
            print(f"... {routes.count - len(paths)} more not shown (raise the limit with --all N)", file=out)
        print(_best_line(routes.cost, routes.count), file=out)
        return 0 if paths else 1
    try:
        result = _search(maze, args)
    except NoRoute as error:
        if args.json:
            _emit_json({"mode": "collect", "found": False, "reason": str(error)}, out)
        else:
            print(f"collect: {error}", file=out)
        return 1
    if isinstance(result, Tour):
        if args.json:
            _emit_json(
                {
                    "mode": "collect",
                    "found": True,
                    "steps": result.steps,
                    "cost": result.cost,
                    "pickups": _cells(result.pickups),
                    "goal": list(result.goal),
                    "path": _cells(result.path),
                },
                out,
            )
            return 0
        if not args.no_draw:
            print(draw(maze, path=result.path, ascii=args.ascii, color=color), file=out)
        print(_tour_line(maze, result), file=out)
        return 0
    routes = best_routes(maze, _costs(args))
    if args.json:
        _emit_json(
            {
                "algorithm": result.algorithm,
                "found": result.found,
                "steps": result.steps,
                "cost": result.cost,
                "examined": len(result.explored),
                "walked": result.walked,
                "best_cost": routes.cost,
                "best_routes": routes.count,
                "path": _cells(result.path) if result.path else None,
            },
            out,
        )
        return 0 if result.found else 1
    if not args.no_draw:
        explored = result.explored if args.explored else None
        print(draw(maze, path=result.path, explored=explored, ascii=args.ascii, color=color), file=out)
    print(_search_line(maze, result), file=out)
    print(_best_line(routes.cost, routes.count), file=out)
    return 0 if result.found else 1


def compare_rows(maze: Maze, costs: Costs) -> list[dict]:
    best = best_routes(maze, costs).cost
    rows = []
    for name in SOLVE_HELP:
        result = solve(maze, name, costs)
        rows.append(
            {
                "algorithm": name,
                "found": result.found,
                "steps": result.steps,
                "cost": result.cost,
                "examined": len(result.explored),
                "walked": result.walked,
                "cheapest": result.found and result.cost == best,
            }
        )
    return rows


def _table(header: list[str], rows: list[list[str]], right: set[int]) -> list[str]:
    widths = [max(len(row[index]) for row in [header, *rows]) for index in range(len(header))]
    lines = []
    for row in [header, *rows]:
        cells = [
            value.rjust(widths[index]) if index in right else value.ljust(widths[index])
            for index, value in enumerate(row)
        ]
        lines.append("  ".join(cells).rstrip())
    return lines


def cmd_compare(args: argparse.Namespace, out: TextIO) -> int:
    maze = load(args.maze)
    costs = _costs(args)
    rows = compare_rows(maze, costs)
    if args.json:
        _emit_json(rows, out)
        return 0
    total = _open_cells(maze)
    table = []
    for row in rows:
        if row["found"]:
            table.append(
                [
                    row["algorithm"],
                    str(row["steps"]),
                    str(row["cost"]),
                    str(row["examined"]),
                    f"{row['examined'] / total:.0%}",
                    "yes" if row["cheapest"] else "no",
                ]
            )
        else:
            table.append(
                [
                    row["algorithm"],
                    "lost" if row["algorithm"] == "wall" else "none",
                    "-",
                    str(row["examined"]),
                    f"{row['examined'] / total:.0%}",
                    "-",
                ]
            )
    for line in _table(["algorithm", "steps", "cost", "examined", "share", "cheapest"], table, {1, 2, 3, 4}):
        print(line, file=out)
    return 0


def _ratio(value: float | None) -> str:
    return "-" if value is None else f"{value:.0%}"


def report_lines(report: Report) -> list[str]:
    def cell(value: Cell | None) -> str:
        return "-" if value is None else f"{value[0]},{value[1]}"

    shape = "perfect (exactly one way between any two cells)" if report.perfect else plural(report.loops, "loop")
    lines = [
        ("size", f"{report.width}x{report.height} ({report.cells} cells, {report.blocked} blocked)"),
        ("passages", str(report.passages)),
        ("regions", str(report.regions)),
        ("dead ends", str(report.dead_ends)),
        ("corridor cells", str(report.corridors)),
        ("junctions", f"{report.junctions} three-way, {report.crossroads} four-way"),
        ("shape", shape),
        ("graph", f"{plural(report.graph_nodes, 'node')}, {plural(report.graph_corridors, 'corridor')}"),
        ("start", cell(report.start)),
        ("goals", ", ".join(cell(goal) for goal in report.goals) or "-"),
        ("traps / gems", f"{report.traps} / {report.gems}"),
    ]
    if report.route_steps is not None:
        lines += [
            ("cheapest route", f"{plural(report.route_steps, 'step')}, cost {report.route_cost}"),
            ("tied routes", str(report.route_count)),
            ("decisions", f"{report.decisions} (cells on the route with more than one way on)"),
            ("turns", str(report.turns)),
            ("route covers", f"{_ratio(report.coverage)} of the reachable cells"),
        ]
    if report.unreachable:
        lines.append(("unreachable", plural(report.unreachable, "cell")))
    lines.append(("longest path", f"{'' if report.longest_exact else 'at least '}{plural(report.longest, 'step')}"))
    width = max(len(name) for name, _ in lines)
    text = [f"{name.ljust(width)}  {value}" for name, value in lines]
    text += [f"error: {message}" for message in report.errors]
    text += [f"warning: {message}" for message in report.warnings]
    return text


def cmd_stats(args: argparse.Namespace, out: TextIO) -> int:
    maze = load(args.maze)
    report = analyze(maze, _costs(args))
    if args.json:
        _emit_json(report.to_dict(), out)
        return 0
    for line in report_lines(report):
        print(line, file=out)
    return 0


def cmd_check(args: argparse.Namespace, out: TextIO) -> int:
    failed = 0
    for source in args.mazes:
        try:
            maze = load(source)
        except MazeError as error:
            message = str(error)
            prefix = f"{Path(source)}: "
            if message.startswith(prefix):
                message = message[len(prefix) :]
            print(f"FAIL {source}: {message}", file=out)
            failed += 1
            continue
        report = analyze(maze)
        problems = report.errors + (report.warnings if args.strict else [])
        if problems:
            failed += 1
            print(f"FAIL {source}: {'; '.join(problems)}", file=out)
        else:
            note = f" ({'; '.join(report.warnings)})" if report.warnings else ""
            print(
                f"ok   {source}: {maze.width}x{maze.height}, cheapest route {report.route_steps} steps{note}", file=out
            )
    if len(args.mazes) > 1:
        print(f"{len(args.mazes) - failed} of {len(args.mazes)} mazes passed", file=out)
    return 1 if failed else 0


def cmd_render(args: argparse.Namespace, out: TextIO) -> int:
    maze = load(args.maze)
    title = args.title or _maze_name(args.maze)
    path = None
    explored = None
    caption = f"{maze.width}x{maze.height}"
    if args.solve or args.explored or args.collect or args.algorithm:
        result = _search(maze, args)
        path = result.path
        if isinstance(result, Search):
            explored = result.explored if args.explored else None
            caption = _search_line(maze, result)
        else:
            caption = _tour_line(maze, result).replace("\n", ", ")
    nodes = list(build_graph(maze).nodes) if args.nodes else None
    svg = render_svg(maze, path, explored, nodes, cell=args.cell, wall=args.wall, theme=args.theme, title=title)
    target = args.output
    if target is None and args.open:
        handle, target = tempfile.mkstemp(prefix="warren-", suffix=".html")
        os.close(handle)
    if target is None:
        out.write(svg)
        return 0
    as_html = Path(target).suffix.lower() in (".html", ".htm")
    content = wrap_html(svg, title, caption, args.theme) if as_html else svg
    try:
        Path(target).write_text(content, encoding="utf-8")
    except OSError as error:
        raise MazeError(f"cannot write {target}: {error.strerror or error}") from None
    print(f"wrote {target}", file=out)
    if args.open:
        webbrowser.open(Path(target).resolve().as_uri())
    return 0


def cmd_convert(args: argparse.Namespace, out: TextIO) -> int:
    maze = load(args.source)
    fmt = args.format or format_for_path(args.target)
    save(maze, args.target, fmt)
    size = Path(args.target).stat().st_size
    name = f"{_maze_name(args.source)} ({maze.width}x{maze.height})"
    print(f"converted {name} to {fmt}: {args.target}, {plural(size, 'byte')}", file=out)
    return 0


def cmd_graph(args: argparse.Namespace, out: TextIO) -> int:
    maze = load(args.maze)
    graph = build_graph(maze)
    if args.format == "dot":
        out.write(to_dot(graph, _maze_name(args.maze)))
        return 0
    if args.format == "json":
        _emit_json(graph_json(graph), out)
        return 0
    print(draw(maze, nodes=list(graph.nodes), ascii=args.ascii, color=_use_color(args.color, out)), file=out)
    kinds = ", ".join(
        f"{amount} {kind if amount == 1 else KIND_PLURALS[kind]}" for kind, amount in graph.kinds().items()
    )
    lengths = [corridor.length for corridor in graph.corridors]
    print(f"{plural(len(graph.nodes), 'node')} ({kinds})", file=out)
    if lengths:
        average = sum(lengths) / len(lengths)
        print(
            f"{plural(len(lengths), 'corridor')}, {average:.1f} steps long on average, longest {max(lengths)}",
            file=out,
        )
    else:
        print("no corridors", file=out)
    print(
        f"{len(graph.nodes)} nodes stand in for {_open_cells(maze)} open cells ({graph.compression(maze):.0%})",
        file=out,
    )
    return 0


def cmd_samples(args: argparse.Namespace, out: TextIO) -> int:
    rows = []
    for name in sample_names():
        maze = load_sample(name)
        report = analyze(maze)
        shape = "perfect" if report.perfect else plural(report.loops, "loop")
        extras = []
        if report.traps:
            extras.append(plural(report.traps, "trap"))
        if report.gems:
            extras.append(plural(report.gems, "gem"))
        if len(report.goals) > 1:
            extras.append(plural(len(report.goals), "goal"))
        if report.blocked:
            extras.append(f"{report.blocked} blocked")
        rows.append([f"@{name}", f"{maze.width}x{maze.height}", shape, ", ".join(extras) or "-"])
    for line in _table(["name", "size", "shape", "extras"], rows, set()):
        print(line, file=out)
    return 0


def main(argv: Sequence[str] | None = None, out: TextIO | None = None, err: TextIO | None = None) -> int:
    out = out or sys.stdout
    err = err or sys.stderr
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.handler(args, out)
    except MazeError as error:
        print(f"warren: error: {error}", file=err)
        return 2
    except BrokenPipeError:
        return 0
    except KeyboardInterrupt:
        print("interrupted", file=err)
        return 130


def run() -> None:
    sys.exit(main())
