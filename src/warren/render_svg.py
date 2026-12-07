from __future__ import annotations

from collections.abc import Iterable
from html import escape

from warren.grid import Cell, Maze, MazeError, Role, direction_between
from warren.render_text import horizontal_wall, vertical_wall

THEMES = {
    "light": {
        "background": "#ffffff",
        "page": "#f1f3f5",
        "text": "#495057",
        "wall": "#1f2933",
        "block": "#ced4da",
        "seen": "#d0ebff",
        "path": "#f76707",
        "start": "#2f9e44",
        "goal": "#e03131",
        "trap": "#ae3ec9",
        "gem": "#1971c2",
        "node": "#5c7cfa",
    },
    "dark": {
        "background": "#1a1b1e",
        "page": "#101113",
        "text": "#ced4da",
        "wall": "#e9ecef",
        "block": "#373a40",
        "seen": "#1c3a57",
        "path": "#ffa94d",
        "start": "#51cf66",
        "goal": "#ff6b6b",
        "trap": "#da77f2",
        "gem": "#4dabf7",
        "node": "#91a7ff",
    },
}
MIN_CELL = 4
MAX_CELL = 200


def _num(value: float) -> str:
    return f"{value:.2f}".rstrip("0").rstrip(".")


def _runs(flags: list[bool]) -> list[tuple[int, int]]:
    runs = []
    begin = None
    for index, flag in enumerate([*flags, False]):
        if flag and begin is None:
            begin = index
        elif not flag and begin is not None:
            runs.append((begin, index))
            begin = None
    return runs


def wall_path(maze: Maze, cell: int, margin: float) -> str:
    commands = []
    for row in range(maze.height + 1):
        flags = [horizontal_wall(maze, row, col) for col in range(maze.width)]
        y = margin + row * cell
        for begin, end in _runs(flags):
            commands.append(f"M{_num(margin + begin * cell)} {_num(y)}H{_num(margin + end * cell)}")
    for col in range(maze.width + 1):
        flags = [vertical_wall(maze, row, col) for row in range(maze.height)]
        x = margin + col * cell
        for begin, end in _runs(flags):
            commands.append(f"M{_num(x)} {_num(margin + begin * cell)}V{_num(margin + end * cell)}")
    return "".join(commands)


def corners(path: list[Cell]) -> list[Cell]:
    if len(path) <= 2:
        return list(path)
    kept = [path[0]]
    for before, here, after in zip(path, path[1:], path[2:]):
        if direction_between(before, here) != direction_between(here, after):
            kept.append(here)
    kept.append(path[-1])
    return kept


def render_svg(
    maze: Maze,
    path: list[Cell] | None = None,
    explored: Iterable[Cell] | None = None,
    nodes: Iterable[Cell] | None = None,
    *,
    cell: int = 24,
    wall: float | None = None,
    theme: str = "light",
    title: str = "maze",
) -> str:
    if theme not in THEMES:
        raise MazeError(f"unknown theme {theme!r}; choose from {', '.join(THEMES)}")
    if not MIN_CELL <= cell <= MAX_CELL:
        raise MazeError(f"cell size must be between {MIN_CELL} and {MAX_CELL} pixels, got {cell}")
    wall = max(1.0, cell / 12) if wall is None else wall
    if not 0 < wall <= cell / 2:
        raise MazeError(f"wall width must be above 0 and at most half the cell size, got {wall}")
    colors = THEMES[theme]
    margin = cell / 2
    width = maze.width * cell + 2 * margin
    height = maze.height * cell + 2 * margin

    def centre(spot: Cell) -> tuple[float, float]:
        return margin + spot[1] * cell + cell / 2, margin + spot[0] * cell + cell / 2

    def square(spot: Cell, fill: str) -> str:
        return (
            f'<rect x="{_num(margin + spot[1] * cell)}" y="{_num(margin + spot[0] * cell)}" '
            f'width="{cell}" height="{cell}" fill="{fill}"/>'
        )

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {_num(width)} {_num(height)}" '
        f'width="{_num(width)}" height="{_num(height)}" role="img">',
        f"<title>{escape(title)}</title>",
        f'<rect width="100%" height="100%" fill="{colors["background"]}"/>',
    ]
    blocks = [spot for spot in maze.cells() if maze.role(spot) is Role.BLOCK]
    if blocks:
        parts.append('<g class="blocks">' + "".join(square(spot, colors["block"]) for spot in blocks) + "</g>")
    if explored is not None:
        seen = [spot for spot in dict.fromkeys(explored) if maze.role(spot) is not Role.BLOCK]
        if seen:
            parts.append('<g class="explored">' + "".join(square(spot, colors["seen"]) for spot in seen) + "</g>")
    if path:
        points = " ".join(f"{_num(x)},{_num(y)}" for x, y in map(centre, corners(path)))
        parts.append(
            f'<polyline class="route" points="{points}" fill="none" stroke="{colors["path"]}" '
            f'stroke-width="{_num(cell * 0.3)}" stroke-linecap="round" stroke-linejoin="round" stroke-opacity="0.85"/>'
        )
    parts.append(
        f'<path class="walls" d="{wall_path(maze, cell, margin)}" stroke="{colors["wall"]}" '
        f'stroke-width="{_num(wall)}" stroke-linecap="square" fill="none"/>'
    )
    markers = []
    for spot in maze.cells():
        role = maze.role(spot)
        if role in (Role.FLOOR, Role.BLOCK):
            continue
        x, y = centre(spot)
        label = f"<title>{role.label} ({spot[0]}, {spot[1]})</title>"
        if role is Role.START:
            shape = f'<circle cx="{_num(x)}" cy="{_num(y)}" r="{_num(cell * 0.3)}" fill="{colors["start"]}"/>'
        elif role is Role.GOAL:
            side = cell * 0.56
            shape = (
                f'<rect x="{_num(x - side / 2)}" y="{_num(y - side / 2)}" width="{_num(side)}" '
                f'height="{_num(side)}" rx="{_num(cell * 0.08)}" fill="{colors["goal"]}"/>'
            )
        elif role is Role.TRAP:
            arm = cell * 0.25
            shape = (
                f'<path d="M{_num(x - arm)} {_num(y - arm)}L{_num(x + arm)} {_num(y + arm)}'
                f'M{_num(x + arm)} {_num(y - arm)}L{_num(x - arm)} {_num(y + arm)}" '
                f'stroke="{colors["trap"]}" stroke-width="{_num(cell * 0.12)}" stroke-linecap="round"/>'
            )
        else:
            reach = cell * 0.3
            shape = (
                f'<polygon points="{_num(x)},{_num(y - reach)} {_num(x + reach)},{_num(y)} '
                f'{_num(x)},{_num(y + reach)} {_num(x - reach)},{_num(y)}" fill="{colors["gem"]}"/>'
            )
        markers.append(f'<g class="{role.label}">{label}{shape}</g>')
    parts.extend(markers)
    if nodes is not None:
        dots = []
        for spot in nodes:
            if maze.role(spot) is Role.FLOOR:
                x, y = centre(spot)
                dots.append(f'<circle cx="{_num(x)}" cy="{_num(y)}" r="{_num(cell * 0.14)}" fill="{colors["node"]}"/>')
        if dots:
            parts.append('<g class="nodes">' + "".join(dots) + "</g>")
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


def wrap_html(svg: str, title: str, caption: str = "", theme: str = "light") -> str:
    colors = THEMES.get(theme, THEMES["light"])
    return (
        "<!DOCTYPE html>\n"
        '<html lang="en">\n'
        "<head>\n"
        '<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{escape(title)}</title>\n"
        "<style>\n"
        f"body {{ margin: 0; min-height: 100vh; display: grid; place-items: center; background: {colors['page']}; "
        f"color: {colors['text']}; font-family: system-ui, sans-serif; }}\n"
        "figure { margin: 24px; text-align: center; }\n"
        "svg { max-width: 94vw; max-height: 86vh; height: auto; }\n"
        "figcaption { margin-top: 12px; font-size: 14px; }\n"
        "</style>\n"
        "</head>\n"
        "<body>\n"
        f"<figure>\n{svg}<figcaption>{escape(caption)}</figcaption>\n</figure>\n"
        "</body>\n"
        "</html>\n"
    )
