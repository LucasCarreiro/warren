from __future__ import annotations

from collections.abc import Iterable

from warren.formats import GLYPHS
from warren.grid import EAST, NORTH, SOUTH, WEST, Cell, Maze, Role, direction_between

BOX = {
    (False, False, False, False): " ",
    (True, False, False, False): "╵",
    (False, True, False, False): "╶",
    (False, False, True, False): "╷",
    (False, False, False, True): "╴",
    (True, False, True, False): "│",
    (False, True, False, True): "─",
    (True, True, False, False): "└",
    (False, True, True, False): "┌",
    (False, False, True, True): "┐",
    (True, False, False, True): "┘",
    (True, True, True, False): "├",
    (False, True, True, True): "┬",
    (True, False, True, True): "┤",
    (True, True, False, True): "┴",
    (True, True, True, True): "┼",
}
TRAIL = {
    frozenset({NORTH, SOUTH}): "│",
    frozenset({EAST, WEST}): "─",
    frozenset({NORTH, EAST}): "╰",
    frozenset({NORTH, WEST}): "╯",
    frozenset({SOUTH, EAST}): "╭",
    frozenset({SOUTH, WEST}): "╮",
    frozenset({NORTH}): "│",
    frozenset({SOUTH}): "│",
    frozenset({EAST}): "─",
    frozenset({WEST}): "─",
    frozenset({NORTH, EAST, SOUTH}): "├",
    frozenset({NORTH, WEST, SOUTH}): "┤",
    frozenset({EAST, SOUTH, WEST}): "┬",
    frozenset({EAST, NORTH, WEST}): "┴",
    frozenset({NORTH, EAST, SOUTH, WEST}): "┼",
    frozenset(): "•",
}
STYLES = {
    "path": "\x1b[1;33m",
    "start": "\x1b[1;32m",
    "goal": "\x1b[1;31m",
    "trap": "\x1b[35m",
    "gem": "\x1b[36m",
    "block": "\x1b[2m",
    "seen": "\x1b[2;34m",
    "node": "\x1b[1;34m",
}
RESET = "\x1b[0m"
ROLE_STYLES = {Role.START: "start", Role.GOAL: "goal", Role.TRAP: "trap", Role.GEM: "gem"}


class Canvas:
    def __init__(self, rows: int, cols: int) -> None:
        self.chars = [[" "] * cols for _ in range(rows)]
        self.styles: list[list[str | None]] = [[None] * cols for _ in range(rows)]

    def put(self, row: int, col: int, char: str, style: str | None = None) -> None:
        self.chars[row][col] = char
        self.styles[row][col] = style

    def text(self, color: bool) -> str:
        lines = []
        for chars, styles in zip(self.chars, self.styles):
            if not color:
                lines.append("".join(chars).rstrip())
                continue
            pieces = []
            current = None
            for char, style in zip(chars, styles):
                if style != current:
                    if current is not None:
                        pieces.append(RESET)
                    if style is not None:
                        pieces.append(STYLES[style])
                    current = style
                pieces.append(char)
            if current is not None:
                pieces.append(RESET)
            lines.append("".join(pieces).rstrip())
        return "\n".join(lines)


def horizontal_wall(maze: Maze, row: int, col: int) -> bool:
    if col < 0 or col >= maze.width:
        return False
    if row == 0 or row == maze.height:
        return True
    if not maze.is_passable((row, col)) and not maze.is_passable((row - 1, col)):
        return False
    return not maze.is_open((row, col), NORTH)


def vertical_wall(maze: Maze, row: int, col: int) -> bool:
    if row < 0 or row >= maze.height:
        return False
    if col == 0 or col == maze.width:
        return True
    if not maze.is_passable((row, col)) and not maze.is_passable((row, col - 1)):
        return False
    return not maze.is_open((row, col), WEST)


def _links(path: list[Cell]) -> dict[Cell, set[int]]:
    links: dict[Cell, set[int]] = {cell: set() for cell in path}
    for a, b in zip(path, path[1:]):
        links[a].add(direction_between(a, b))
        links[b].add(direction_between(b, a))
    return links


def render(
    maze: Maze,
    path: list[Cell] | None = None,
    explored: Iterable[Cell] | None = None,
    nodes: Iterable[Cell] | None = None,
    ascii: bool = False,
    color: bool = False,
) -> str:
    canvas = Canvas(2 * maze.height + 1, 4 * maze.width + 1)
    for row in range(maze.height + 1):
        for col in range(maze.width + 1):
            arms = (
                vertical_wall(maze, row - 1, col),
                horizontal_wall(maze, row, col),
                vertical_wall(maze, row, col),
                horizontal_wall(maze, row, col - 1),
            )
            if ascii:
                corner = "+" if any(arms) else " "
            else:
                corner = BOX[arms]
            canvas.put(2 * row, 4 * col, corner)
            if col < maze.width and horizontal_wall(maze, row, col):
                for offset in (1, 2, 3):
                    canvas.put(2 * row, 4 * col + offset, "-" if ascii else "─")
            if row < maze.height and vertical_wall(maze, row, col):
                canvas.put(2 * row + 1, 4 * col, "|" if ascii else "│")
    for cell in maze.cells():
        role = maze.role(cell)
        row, col = 2 * cell[0] + 1, 4 * cell[1] + 2
        if role is Role.BLOCK:
            fill = "#" if ascii else "▒"
            for offset in (-1, 0, 1):
                canvas.put(row, col + offset, fill, "block")
            east = maze.step(cell, EAST)
            south = maze.step(cell, SOUTH)
            east_blocked = east is not None and not maze.is_passable(east)
            south_blocked = south is not None and not maze.is_passable(south)
            if east_blocked:
                canvas.put(row, col + 2, fill, "block")
            if south_blocked:
                for offset in (-1, 0, 1):
                    canvas.put(row + 1, col + offset, fill, "block")
            if east_blocked and south_blocked and not maze.is_passable((cell[0] + 1, cell[1] + 1)):
                canvas.put(row + 1, col + 2, fill, "block")
        elif role is not Role.FLOOR:
            canvas.put(row, col, GLYPHS[role], ROLE_STYLES[role])
    if explored is not None:
        for cell in explored:
            if maze.role(cell) is Role.FLOOR:
                canvas.put(2 * cell[0] + 1, 4 * cell[1] + 2, "." if ascii else "·", "seen")
    if nodes is not None:
        for cell in nodes:
            if maze.role(cell) is Role.FLOOR:
                canvas.put(2 * cell[0] + 1, 4 * cell[1] + 2, "o" if ascii else "●", "node")
    if path:
        for cell, sides in _links(path).items():
            row, col = 2 * cell[0] + 1, 4 * cell[1] + 2
            if maze.role(cell) is Role.FLOOR:
                canvas.put(row, col, "*" if ascii else TRAIL[frozenset(sides)], "path")
            if ascii:
                continue
            if WEST in sides:
                canvas.put(row, col - 1, "─", "path")
            if EAST in sides:
                for offset in (1, 2, 3):
                    canvas.put(row, col + offset, "─", "path")
            if SOUTH in sides:
                canvas.put(row + 1, col, "│", "path")
    return canvas.text(color)
